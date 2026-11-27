"""Loopback JSON-lines service used by the installed `bean` command."""

from __future__ import annotations

import argparse
import ipaddress
import json
import logging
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
)


logger = logging.getLogger(__name__)


class BeanRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        if not self.bean_server.is_peer_allowed(self.client_address[0]):
            self._record_rejection(
                {},
                PermissionError(f"IP no autorizada: {self.client_address[0]}"),
            )
            self._write_response({"ok": False, "error": "IP no autorizada."})
            return
        raw_request = self.rfile.readline(MAX_REQUEST_SIZE + 1)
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
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        runner: JobRunner | None,
        allowed_networks: Sequence[str] = (),
    ) -> None:
        self.runner = runner
        self.stopping = threading.Event()
        try:
            self.allowed_networks = tuple(
                ipaddress.ip_network(network, strict=False)
                for network in allowed_networks
            )
        except ValueError as error:
            raise ValueError(f"Red autorizada inválida: {error}") from error
        self.started_at = time.monotonic()
        super().__init__(address, BeanRequestHandler)

    @property
    def job_runner(self) -> JobRunner:
        if self.runner is None:
            raise RuntimeError("El servicio todavía no inicializó JobRunner.")
        return self.runner

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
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
            threading.Thread(target=self._stop, daemon=True).start()
            return {"ok": True, "message": "Servicio detenido."}
        raise ValueError(f"Operación desconocida: {operation}")

    @staticmethod
    def _required_string(request: dict[str, Any], key: str) -> str:
        value = request.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{key} debe ser texto no vacío.")
        return value

    def _stop(self) -> None:
        if not self.stopping.is_set():
            self.stopping.set()
            self.shutdown()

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
) -> None:
    if not is_local_host(host) and not allowed_networks:
        raise ValueError(
            "El acceso remoto está deshabilitado; inicia el servicio con "
            "--allow-network <CIDR> para autorizar explícitamente la LAN o VPN."
        )
    server = BeanServer((host, port), None, allowed_networks)
    runner: JobRunner | None = None
    try:
        event_log = EventLog(data_dir)
        runner = JobRunner(
            data_dir=data_dir,
            max_concurrency=max_concurrency,
            max_queue_size=max_queue_size,
        )
        server.runner = runner
        event_log.record("service_started", details={"host": host, "port": port})
        with server:
            server.serve_forever(poll_interval=0.1)
    finally:
        if runner is not None:
            runner.shutdown()
        server.server_close()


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
        )
    except (OSError, ValueError, RuntimeError) as error:
        logging.exception("No se pudo iniciar el servicio")
        print(f"BeanRunner: no se pudo iniciar el servicio: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
