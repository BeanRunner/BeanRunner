"""Loopback JSON-lines service used by the installed `bean` command."""

from __future__ import annotations

import argparse
import ipaddress
import hmac
import json
import logging
import os
import signal
import socket
import socketserver
import threading
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .Job_Runner import JobRunner
from .events import EventLog
from .models import JobStatus
from .service import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    MAX_REQUEST_SIZE,
    PROTOCOL_VERSION,
    is_local_host,
    validate_auth_token,
)


DEFAULT_MAX_CLIENT_CONNECTIONS = 32
logger = logging.getLogger("BeanServer")


class BeanRequestHandler(socketserver.StreamRequestHandler):
    timeout = 1.0

    def handle(self) -> None:
        if not self.bean_server.is_peer_allowed(self.client_address[0]):
            self._record_rejection(
                {},
                PermissionError(f"IP no autorizada: {self.client_address[0]}"),
            )
            self._write_response({"ok": False, "error": "IP no autorizada."})
            return
        try:
            raw_request = self.rfile.readline(MAX_REQUEST_SIZE + 1)
        except socket.timeout:
            return
        if len(raw_request) > MAX_REQUEST_SIZE:
            self._record_rejection({}, ValueError("Solicitud demasiado grande."))
            self._write_response({"ok": False, "error": "Solicitud demasiado grande."})
            return
        request: dict[str, Any] = {}
        try:
            parsed_request = json.loads(raw_request.decode("utf-8"))
            if not isinstance(parsed_request, dict):
                raise ValueError("La solicitud debe ser un objeto JSON.")
            request = parsed_request
            response = self.bean_server.dispatch(request)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            self._record_rejection(request, error)
            response = {"ok": False, "error": f"Solicitud inválida: {error}"}
        except (OSError, RuntimeError) as error:
            self._record_rejection(request, error)
            response = {"ok": False, "error": str(error)}
        self._write_response(response)

    def _record_rejection(self, request: dict[str, Any], error: Exception) -> None:
        event_log = self.bean_server.job_runner.event_log
        if event_log is None:
            return
        job_id = request.get("job_id")
        event_log.record(
            "request_rejected",
            job_id if isinstance(job_id, str) else None,
            {
                "operation": request.get("operation"),
                "error": str(error),
            },
        )

    @property
    def bean_server(self) -> "BeanServer":
        if not isinstance(self.server, BeanServer):
            raise RuntimeError("El handler requiere una instancia BeanServer.")
        return self.server

    def _write_response(self, response: dict[str, Any]) -> None:
        encoded = (
            json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode("utf-8")
        try:
            self.wfile.write(encoded)
            self.wfile.flush()
        except OSError as error:
            logger.info(
                "Cliente %s se desconectó antes de recibir la respuesta: %s",
                self.client_address[0],
                error,
            )


class BeanServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = False
    block_on_close = True

    def __init__(
        self,
        address: tuple[str, int],
        runner: JobRunner | None,
        allowed_networks: Sequence[str] = (),
        *,
        auth_token: str | None = None,
        max_client_connections: int = DEFAULT_MAX_CLIENT_CONNECTIONS,
    ) -> None:
        if (
            not isinstance(max_client_connections, int)
            or isinstance(max_client_connections, bool)
            or max_client_connections < 1
        ):
            raise ValueError("max_client_connections debe ser al menos 1.")
        if auth_token is not None:
            auth_token = validate_auth_token(auth_token)

        self.runner = runner
        self.auth_token = auth_token
        self._client_slots = threading.BoundedSemaphore(max_client_connections)
        self.stopping = threading.Event()
        try:
            self.allowed_networks = tuple(
                ipaddress.ip_network(network, strict=False)
                for network in allowed_networks
            )
        except ValueError as error:
            raise ValueError(f"Red autorizada inválida: {error}") from error
        self.started_at = time.monotonic()
        self._shutdown_requested = threading.Event()
        self._serving = threading.Event()
        self._serve_finished = threading.Event()
        self._shutdown_lock = threading.Lock()
        self._shutdown_thread: threading.Thread | None = None
        self._shutdown_error: Exception | None = None
        self.shutdown_reason: str | None = None
        super().__init__(address, BeanRequestHandler)

    def process_request(self, request: socket.socket, client_address: Any) -> None:
        if not self._client_slots.acquire(blocking=False):
            try:
                self._discard_rejected_request(request)
                request.settimeout(1.0)
                response = {
                    "ok": False,
                    "error": "El servicio alcanzó el límite de conexiones concurrentes.",
                }
                request.sendall(
                    (json.dumps(response, separators=(",", ":")) + "\n").encode(
                        "utf-8"
                    )
                )
            except OSError:
                logger.debug("Cliente saturado desconectado: %s", client_address[0])
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._client_slots.release()
            raise

    @staticmethod
    def _discard_rejected_request(request: socket.socket) -> None:
        remaining = MAX_REQUEST_SIZE + 1
        request.settimeout(0.1)
        while remaining:
            try:
                data = request.recv(min(65536, remaining))
            except socket.timeout:
                return
            if not data or b"\n" in data:
                return
            remaining -= len(data)

    def process_request_thread(
        self,
        request: socket.socket,
        client_address: Any,
    ) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._client_slots.release()

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        with self._shutdown_lock:
            self._shutdown_thread = threading.Thread(
                target=self._shutdown_after_request,
                name="beanrunner-server-shutdown",
                daemon=True,
            )
            self._shutdown_thread.start()
        try:
            super().serve_forever(poll_interval=poll_interval)
        finally:
            self._serve_finished.set()
            self._shutdown_requested.set()

    def service_actions(self) -> None:
        self._serving.set()

    @property
    def job_runner(self) -> JobRunner:
        if self.runner is None:
            raise RuntimeError("El servicio todavía no inicializó JobRunner.")
        return self.runner

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        if self.auth_token is not None:
            supplied_token = request.get("auth_token")
            if (
                not isinstance(supplied_token, str)
                or not supplied_token.isascii()
                or not hmac.compare_digest(supplied_token, self.auth_token)
            ):
                raise ValueError("Autenticación requerida o token inválido.")
        runner = self.job_runner
        if request.get("version") != PROTOCOL_VERSION:
            raise ValueError(
                f"Versión de protocolo incompatible; se requiere {PROTOCOL_VERSION}."
            )
        operation = request.get("operation")
        if not isinstance(operation, str):
            raise ValueError("Falta el campo operation.")
        if operation == "ping":
            return {"ok": True}
        if operation == "health":
            jobs = runner.list_jobs()
            counts = Counter(job.status.value for job in jobs)
            events = runner.event_log.recent(500) if runner.event_log else []
            error_events = [
                event
                for event in events
                if event.get("event")
                in {
                    "job_failed",
                    "job_cancel_escalation_failed",
                    "request_rejected",
                }
            ]
            return {
                "ok": True,
                "status": "healthy",
                "uptime_seconds": round(time.monotonic() - self.started_at, 3),
                "jobs": {
                    "running": counts[JobStatus.RUNNING.value],
                    "queued": counts[JobStatus.QUEUED.value],
                    "total": len(jobs),
                },
                "recent_error_count": len(error_events),
            }
        if operation == "submit":
            command = request.get("command")
            if not isinstance(command, list) or not all(
                isinstance(argument, str) for argument in command
            ):
                raise ValueError("command debe ser una lista de argumentos de texto.")
            request_id = request.get("request_id")
            cwd = request.get("cwd")
            if not isinstance(request_id, str) or not request_id:
                raise ValueError("request_id debe ser texto no vacío.")
            if cwd is not None and not isinstance(cwd, str):
                raise ValueError("cwd debe ser texto.")
            job = runner.submit_job(command, request_id, cwd)
            return {"ok": True, "job": job.to_dict()}
        if operation == "jobs":
            status_name = request.get("status")
            if status_name is not None and not isinstance(status_name, str):
                raise ValueError("status debe ser texto.")
            try:
                status = JobStatus[status_name.upper()] if status_name else None
            except KeyError as error:
                valid = ", ".join(item.value for item in JobStatus)
                raise ValueError(f"Estado inválido; opciones: {valid}") from error
            jobs = runner.list_jobs(status)
            return {
                "ok": True,
                "jobs": [job.to_dict() for job in jobs],
                "table": runner.manager.format_table(jobs),
            }
        if operation == "status":
            job_id = self._required_string(request, "job_id")
            job = runner.get_job(job_id)
            if job is None:
                raise ValueError(f"No se encontró el trabajo {job_id}.")
            return {"ok": True, "job": job.to_dict()}
        if operation == "output":
            job_id = self._required_string(request, "job_id")
            job = runner.get_job(job_id)
            if job is None:
                raise ValueError(f"No se encontró el trabajo {job_id}.")
            return {"ok": True, "stdout": job.stdout, "stderr": job.stderr}
        if operation == "metrics":
            job_id = self._required_string(request, "job_id")
            job = runner.get_job(job_id)
            if job is None:
                raise ValueError(f"No se encontró el trabajo {job_id}.")
            return {
                "ok": True,
                "job_id": job.id,
                "metrics": job.metrics,
                "unsupported_metrics": job.unsupported_metrics,
            }
        if operation == "cancel":
            job_id = self._required_string(request, "job_id")
            success, message = runner.cancel_job(job_id)
            if not success:
                raise ValueError(message)
            return {"ok": True, "message": message}
        if operation == "events":
            limit_value = request.get("limit", 50)
            if not isinstance(limit_value, int) or isinstance(limit_value, bool):
                raise ValueError("limit debe ser un entero.")
            if limit_value > 500:
                raise ValueError("limit no puede exceder 500.")
            if runner.event_log is None:
                return {"ok": True, "events": []}
            return {"ok": True, "events": runner.event_log.recent(limit_value)}
        if operation == "stop":
            if runner.event_log is not None:
                runner.event_log.record("service_stop")
            self.request_shutdown("stop")
            return {"ok": True, "message": "Servicio detenido."}
        raise ValueError(f"Operación desconocida: {operation}")

    @staticmethod
    def _required_string(request: dict[str, Any], key: str) -> str:
        value = request.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{key} debe ser texto no vacío.")
        return value

    def request_shutdown(self, reason: str) -> None:
        with self._shutdown_lock:
            if self.stopping.is_set():
                return
            self.shutdown_reason = reason
            self.stopping.set()
            self._shutdown_requested.set()

    def _shutdown_after_request(self) -> None:
        self._shutdown_requested.wait()
        if self._serve_finished.is_set():
            return
        self._serving.wait()
        if self._serve_finished.is_set():
            return
        try:
            self.shutdown()
        except Exception as error:
            self._shutdown_error = error

    def wait_for_shutdown(self) -> None:
        with self._shutdown_lock:
            shutdown_thread = self._shutdown_thread
        if shutdown_thread is not None:
            shutdown_thread.join()
        if self._shutdown_error is not None:
            raise RuntimeError("No se pudo detener el servidor.") from (
                self._shutdown_error
            )

    def is_peer_allowed(self, address: str) -> bool:
        try:
            peer = ipaddress.ip_address(address)
        except ValueError:
            return False
        if peer.is_loopback:
            return True
        return any(peer in network for network in self.allowed_networks)


def serve(
    data_dir: Path,
    host: str,
    port: int,
    max_concurrency: int,
    max_queue_size: int,
    allowed_networks: Sequence[str] = (),
    max_client_connections: int = DEFAULT_MAX_CLIENT_CONNECTIONS,
) -> None:
    if not is_local_host(host) and not allowed_networks:
        raise ValueError(
            "El acceso remoto está deshabilitado; inicia el servicio con "
            "--allow-network <CIDR> para autorizar explícitamente la LAN o VPN."
        )
    auth_token = os.environ.get("BEANRUNNER_AUTH_TOKEN") or None
    server = BeanServer(
        (host, port),
        None,
        allowed_networks,
        auth_token=auth_token,
        max_client_connections=max_client_connections,
    )
    runner: JobRunner | None = None
    event_log: EventLog | None = None
    previous_handlers: dict[int, Any] = {}
    service_started = False
    try:
        previous_handlers = _install_signal_handlers(server)
        event_log = EventLog(data_dir)
        runner = JobRunner(
            data_dir=data_dir,
            max_concurrency=max_concurrency,
            max_queue_size=max_queue_size,
        )
        server.runner = runner
        event_log.record("service_started", details={"host": host, "port": port})
        service_started = True
        server.serve_forever(poll_interval=0.1)
        server.wait_for_shutdown()
    finally:
        try:
            try:
                server.server_close()
            finally:
                if runner is not None:
                    runner.shutdown()
            if event_log is not None and service_started:
                event_log.record(
                    "service_stopped",
                    details={"reason": server.shutdown_reason},
                )
        finally:
            for signum, previous_handler in previous_handlers.items():
                signal.signal(signum, previous_handler)


def _install_signal_handlers(server: BeanServer) -> dict[int, Any]:
    if threading.current_thread() is not threading.main_thread():
        return {}

    def handle_signal(signum: int, _frame: Any) -> None:
        server.request_shutdown(signal.Signals(signum).name)

    previous_handlers: dict[int, Any] = {}
    for signum in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[signum] = signal.signal(signum, handle_signal)
    return previous_handlers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Servicio local de BeanRunner")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--max-concurrency", type=int, default=3)
    parser.add_argument("--max-queue-size", type=int, default=100)
    parser.add_argument(
        "--allow-network",
        action="append",
        default=[],
        metavar="CIDR",
        help="autoriza una IP o red IPv4/IPv6; puede repetirse",
    )
    parser.add_argument(
        "--max-client-connections",
        type=int,
        default=DEFAULT_MAX_CLIENT_CONNECTIONS,
    )
    arguments = parser.parse_args(argv)
    log_path = arguments.data_dir / "daemon.log"
    arguments.data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        encoding="utf-8",
    )
    try:
        serve(
            arguments.data_dir,
            arguments.host,
            arguments.port,
            arguments.max_concurrency,
            arguments.max_queue_size,
            arguments.allow_network,
            arguments.max_client_connections,
        )
    except (OSError, ValueError, RuntimeError) as error:
        logging.exception("No se pudo iniciar el servicio")
        print(f"BeanRunner: no se pudo iniciar el servicio: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
