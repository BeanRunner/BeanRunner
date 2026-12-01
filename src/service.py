"""TCP JSON-lines client for local and remote BeanRunner services."""

import ipaddress
import json
import math
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 43827
DEFAULT_CONNECT_TIMEOUT = 2.0
DEFAULT_READ_TIMEOUT = 10.0
MAX_REQUEST_SIZE = 1024 * 1024
MAX_RESPONSE_SIZE = 16 * 1024 * 1024
PROTOCOL_VERSION = "1.0"


def validate_auth_token(token: str) -> str:
    if len(token) < 32 or not token.isascii():
        raise ValueError("BEANRUNNER_AUTH_TOKEN debe tener al menos 32 caracteres ASCII.")
    return token


class ServiceError(RuntimeError):
    """Raised when the BeanRunner service cannot serve a request."""


def is_local_host(host: str) -> bool:
    """Return True when host points to the local loopback interface."""
    normalized = host.strip().lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def default_data_dir() -> Path:
    override = os.environ.get("BEANRUNNER_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = (
            Path(local_app_data)
            if local_app_data
            else Path.home() / "AppData" / "Local"
        )
        return base / "BeanRunner"
    state_home = os.environ.get("XDG_STATE_HOME")
    base = Path(state_home) if state_home else Path.home() / ".local" / "state"
    return base / "beanrunner"


class ServiceClient:
    """Sends one JSON-lines request per TCP connection to a local or remote daemon."""

    def __init__(
        self,
        data_dir: str | os.PathLike[str] | None = None,
        host: str | None = None,
        port: int | None = None,
        timeout: float | None = None,
        auth_token: str | None = None,
    ) -> None:
        self.data_dir = (
            Path(data_dir).expanduser().resolve()
            if data_dir
            else default_data_dir()
        )
        raw_host = host if host is not None else os.environ.get("BEANRUNNER_HOST", DEFAULT_HOST)
        cleaned_host = raw_host.strip()
        if not cleaned_host or any(character.isspace() for character in cleaned_host):
            raise ValueError("El host no puede estar vacío ni contener espacios.")
        self.is_remote = not is_local_host(cleaned_host)
        self.host = cleaned_host if self.is_remote else DEFAULT_HOST
        if auth_token == "":
            raise ValueError("auth_token no puede estar vacío.")
        token = auth_token or os.environ.get("BEANRUNNER_AUTH_TOKEN")
        if token == "":
            token = None
        self.auth_token = validate_auth_token(token) if token else None
        if port is None:
            try:
                port = int(os.environ.get("BEANRUNNER_PORT", DEFAULT_PORT))
            except ValueError as error:
                raise ValueError("BEANRUNNER_PORT debe ser un puerto válido.") from error
        if not 1 <= port <= 65535:
            raise ValueError("El puerto debe estar entre 1 y 65535.")
        self.port = port

        if timeout is None:
            raw_timeout = os.environ.get("BEANRUNNER_TIMEOUT")
            if raw_timeout is not None:
                try:
                    timeout = float(raw_timeout)
                except ValueError as error:
                    raise ValueError("BEANRUNNER_TIMEOUT debe ser un número válido.") from error
            else:
                timeout = DEFAULT_READ_TIMEOUT
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("El timeout debe ser un número finito mayor a 0 segundos.")
        self.timeout = float(timeout)
        self.connect_timeout = min(self.timeout, DEFAULT_CONNECT_TIMEOUT)

    def request(self, operation: str, **payload: Any) -> dict[str, Any]:
        request = {
            "version": PROTOCOL_VERSION,
            "operation": operation,
            **payload,
        }
        if operation == "submit":
            request.setdefault("request_id", str(uuid4()))

        if self.is_remote:
            try:
                return self._exchange(request)
            except OSError as error:
                raise ServiceError(
                    f"Error en operación remota '{operation}' hacia {self.host}:{self.port}: {error}. "
                    "Verifica que el servicio remoto esté activo, la dirección sea correcta y tu red esté autorizada."
                ) from error

        self._ensure_running()
        try:
            return self._exchange(request)
        except OSError:
            if operation != "submit":
                raise
            # A stable request ID makes the retry safe if the first response was lost.
            self._ensure_running()
            return self._exchange(request)

    def ping(self) -> dict[str, Any]:
        """Verify reachability of the target local or remote service."""
        return self.request("ping")

    def submit_job(
        self,
        command: list[str],
        *,
        request_id: str | None = None,
        cwd: str | None = None,
    ) -> dict[str, Any]:
        """Submit a command to the service and return the registered job metadata."""
        payload: dict[str, Any] = {
            "command": list(command),
            "cwd": cwd,
        }
        if request_id is not None:
            payload["request_id"] = request_id
        return self.request("submit", **payload)["job"]

    def list_jobs(self, status: str | None = None) -> list[dict[str, Any]]:
        """List registered jobs, optionally filtering by lifecycle status."""
        return self.request("jobs", status=status)["jobs"]

    def get_status(self, job_id: str) -> dict[str, Any]:
        """Fetch metadata and current lifecycle state for a job."""
        return self.request("status", job_id=job_id)["job"]

    def get_output(self, job_id: str) -> dict[str, str]:
        """Retrieve captured stdout and stderr separately for a job."""
        response = self.request("output", job_id=job_id)
        return {
            "stdout": str(response["stdout"]),
            "stderr": str(response["stderr"]),
        }

    def cancel_job(self, job_id: str) -> str:
        """Request cancellation of a queued or running job."""
        return str(self.request("cancel", job_id=job_id)["message"])

    def _ensure_running(self) -> None:
        if self.is_remote:
            return
        try:
            self._exchange({"version": PROTOCOL_VERSION, "operation": "ping"})
            return
        except ServiceError:
            raise
        except OSError:
            self._start_service()

        deadline = time.monotonic() + 8.0
        last_error: OSError | ServiceError | None = None
        while time.monotonic() < deadline:
            try:
                self._exchange({"version": PROTOCOL_VERSION, "operation": "ping"})
                return
            except OSError as error:
                last_error = error
                time.sleep(0.05)
            except ServiceError:
                raise
        raise ServiceError(
            "No se pudo iniciar o conectar con el servicio local. "
            f"Revisa {self.data_dir / 'daemon.log'}."
        ) from last_error

    def _start_service(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.data_dir / "daemon.log"
        command = [
            sys.executable,
            *(
                ["--_beanrunner-server"]
                if getattr(sys, "frozen", False)
                else ["-m", "src.server"]
            ),
            "--data-dir",
            str(self.data_dir),
            "--host",
            DEFAULT_HOST if self.host.lower() == "localhost" else self.host,
            "--port",
            str(self.port),
            "--max-concurrency",
            os.environ.get("BEANRUNNER_CONCURRENCY", "3"),
            "--max-queue-size",
            os.environ.get("BEANRUNNER_QUEUE_SIZE", "100"),
            "--max-client-connections",
            os.environ.get("BEANRUNNER_MAX_CLIENTS", "32"),
        ]
        try:
            with log_path.open("ab") as log_stream:
                options: dict[str, Any] = {
                    "stdin": subprocess.DEVNULL,
                    "stdout": log_stream,
                    "stderr": log_stream,
                    "close_fds": True,
                }
                if self.auth_token is not None:
                    child_environment = os.environ.copy()
                    child_environment["BEANRUNNER_AUTH_TOKEN"] = self.auth_token
                    options["env"] = child_environment
                if os.name == "nt":
                    options["creationflags"] = (
                        subprocess.DETACHED_PROCESS
                        | subprocess.CREATE_NEW_PROCESS_GROUP
                    )
                else:
                    options["start_new_session"] = True
                subprocess.Popen(command, **options)
        except OSError as error:
            raise ServiceError(f"No se pudo iniciar BeanRunner: {error}") from error

    def _exchange(self, request: dict[str, Any]) -> dict[str, Any]:
        if self.auth_token is not None:
            request = {**request, "auth_token": self.auth_token}
        encoded = (
            json.dumps(request, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode("utf-8")
        if len(encoded) > MAX_REQUEST_SIZE:
            raise ServiceError("La solicitud excede el tamaño máximo permitido.")
        with socket.create_connection(
            (self.host, self.port),
            timeout=self.connect_timeout,
        ) as connection:
            connection.settimeout(self.timeout)
            connection.sendall(encoded)
            with connection.makefile("rb") as stream:
                response_line = stream.readline(MAX_RESPONSE_SIZE + 1)
        if not response_line:
            raise ServiceError("El servicio cerró la conexión sin responder.")
        if len(response_line) > MAX_RESPONSE_SIZE:
            raise ServiceError("La respuesta del servicio excede el tamaño máximo permitido.")
        if not response_line.endswith(b"\n"):
            raise ServiceError(
                "La conexión se interrumpió antes de recibir una respuesta completa del servicio."
            )
        try:
            response = json.loads(response_line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ServiceError(f"Respuesta inválida del servicio: {error}") from error
        if not isinstance(response, dict) or not isinstance(response.get("ok"), bool):
            raise ServiceError(
                "El servicio devolvió una respuesta con formato inválido."
            )
        if not response["ok"]:
            raise ServiceError(str(response.get("error", "Error desconocido.")))
        return response