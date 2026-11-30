#!/usr/bin/env python3
"""Run repeatable end-to-end checks for the current BeanRunner milestone."""

import json
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.Job_Runner import JobRunner
from src.models import JobStatus
from src.server import BeanServer
from src.service import ServiceClient


def _wait_for_status(
    client: ServiceClient,
    job_id: str,
    terminal: set[str],
    timeout_seconds: float = 5.0,
) -> dict[str, object]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        job = client.request("status", job_id=job_id)["job"]
        if job["status"] in terminal:
            return job
        time.sleep(0.01)
    raise AssertionError(f"El trabajo {job_id} no alcanzó un estado terminal.")


def verify_remote_lifecycle() -> None:
    with tempfile.TemporaryDirectory() as data_dir:
        runner = JobRunner(data_dir=data_dir, max_concurrency=1, max_queue_size=3)
        server = BeanServer(("127.0.0.1", 0), runner)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = ServiceClient(
            data_dir,
            host="127.0.0.1",
            port=server.server_address[1],
            timeout=3.0,
        )
        try:
            submitted = client.request(
                "submit",
                request_id="hito3-verify-output",
                command=[
                    sys.executable,
                    "-c",
                    (
                        "import sys,time; time.sleep(0.12); "
                        "print('verification stdout'); "
                        "print('verification stderr', file=sys.stderr)"
                    ),
                ],
            )
            job_id = submitted["job"]["id"]
            completed = _wait_for_status(client, job_id, {"SUCCEEDED", "FAILED"})
            if completed["status"] != "SUCCEEDED":
                raise AssertionError(f"El trabajo terminó como {completed['status']}.")
            jobs = client.request("jobs")["jobs"]
            if not any(job["id"] == job_id for job in jobs):
                raise AssertionError("El trabajo no aparece en el historial.")
            output = client.request("output", job_id=job_id)
            if output["stdout"] != "verification stdout\n":
                raise AssertionError(f"stdout inesperado: {output['stdout']!r}")
            if output["stderr"] != "verification stderr\n":
                raise AssertionError(f"stderr inesperado: {output['stderr']!r}")
            metrics = client.request("metrics", job_id=job_id)
            if metrics["metrics"].get("duration_seconds", 0) <= 0:
                raise AssertionError("No se conservó una duración positiva.")
            if not isinstance(metrics["unsupported_metrics"], list):
                raise AssertionError("La lista de métricas no soportadas no es válida.")
            health = client.request("health")
            if health["status"] != "healthy":
                raise AssertionError(f"Estado de salud inesperado: {health!r}")

            long_job = client.request(
                "submit",
                request_id="hito3-verify-cancel",
                command=[sys.executable, "-c", "import time; time.sleep(30)"],
            )["job"]
            canceled = client.request("cancel", job_id=long_job["id"])
            if not canceled["ok"]:
                raise AssertionError("El servicio no aceptó la cancelación.")
            final_job = _wait_for_status(
                client,
                long_job["id"],
                {"CANCELED", "FAILED", "SUCCEEDED"},
            )
            if final_job["status"] != JobStatus.CANCELED.value:
                raise AssertionError(
                    f"La cancelación terminó como {final_job['status']}."
                )
        finally:
            server.shutdown()
            thread.join(timeout=3)
            server.server_close()
            runner.shutdown()


def verify_persistence_after_restart() -> None:
    with tempfile.TemporaryDirectory() as data_dir:
        runner = JobRunner(data_dir=data_dir)
        job = runner.submit_job(
            [sys.executable, "-c", "print('persisted result')"]
        )
        runner.executor.wait_for_jobs([job.id], timeout=5.0)
        if job.status is not JobStatus.SUCCEEDED:
            raise AssertionError(f"El trabajo terminó como {job.status.value}.")
        runner.shutdown()

        restarted = JobRunner(data_dir=data_dir)
        try:
            restored = restarted.get_job(job.id)
            if restored is None:
                raise AssertionError("El trabajo no se recuperó tras reiniciar.")
            if restored.stdout != "persisted result\n":
                raise AssertionError(f"Salida recuperada inesperada: {restored.stdout!r}")
            if restored.metrics.get("duration_seconds", 0) <= 0:
                raise AssertionError("No se recuperaron las métricas del trabajo.")
        finally:
            restarted.shutdown()


def verify_network_allowlist() -> None:
    server = BeanServer(
        ("127.0.0.1", 0),
        None,
        ("192.168.10.0/24", "10.8.0.4/32", "fd00::/8"),
    )
    try:
        allowed = ("127.0.0.1", "192.168.10.42", "10.8.0.4", "fd00::12")
        rejected = ("192.168.11.42", "198.51.100.10")
        if not all(server.is_peer_allowed(address) for address in allowed):
            raise AssertionError("Se rechazó una dirección permitida.")
        if any(server.is_peer_allowed(address) for address in rejected):
            raise AssertionError("Se aceptó una dirección fuera de la allowlist.")
    finally:
        server.server_close()


def verify_disconnected_client() -> None:
    with tempfile.TemporaryDirectory() as data_dir:
        runner = JobRunner(data_dir=data_dir)
        server = BeanServer(("127.0.0.1", 0), runner)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        request = {
            "version": "1.0",
            "operation": "submit",
            "request_id": "hito3-disconnected-client",
            "command": [
                sys.executable,
                "-c",
                "import time; time.sleep(0.05); print('client disconnected')",
            ],
        }
        client = ServiceClient(
            data_dir,
            host="127.0.0.1",
            port=server.server_address[1],
            timeout=3.0,
        )
        try:
            with socket.create_connection(server.server_address, timeout=2) as conn:
                conn.sendall(
                    (json.dumps(request, separators=(",", ":")) + "\n").encode()
                )
            deadline = time.monotonic() + 5.0
            job = None
            while time.monotonic() < deadline:
                job = next(
                    (
                        item
                        for item in runner.list_jobs()
                        if item.request_id == request["request_id"]
                    ),
                    None,
                )
                if job is not None and job.is_terminal:
                    break
                time.sleep(0.01)
            if job is None:
                raise AssertionError("El servidor no aceptó el trabajo.")
            if job.status is not JobStatus.SUCCEEDED:
                raise AssertionError("La desconexión del cliente afectó el trabajo.")
            if job.stdout != "client disconnected\n":
                raise AssertionError("El trabajo no conservó su salida.")
            if not client.request("ping")["ok"]:
                raise AssertionError("El servicio dejó de responder al ping.")
        finally:
            server.shutdown()
            thread.join(timeout=3)
            server.server_close()
            runner.shutdown()


def main() -> int:
    checks = (
        ("ciclo TCP, salidas, métricas, cancelación y salud", verify_remote_lifecycle),
        ("persistencia tras reinicio", verify_persistence_after_restart),
        ("allowlist IPv4/IPv6", verify_network_allowlist),
        ("trabajo tras desconexión del cliente", verify_disconnected_client),
    )
    failures = 0
    for description, check in checks:
        try:
            check()
        except (AssertionError, OSError, RuntimeError, ValueError) as error:
            failures += 1
            print(f"[FAIL] {description}: {error}")
        else:
            print(f"[PASS] {description}")
    passed = len(checks) - failures
    print(f"Resultado: {passed}/{len(checks)} verificaciones aprobadas.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
