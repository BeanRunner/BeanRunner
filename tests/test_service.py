import os
import signal
import socket
import subprocess
import sys
import json
import socket
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from unittest.mock import patch

from src.Job_Runner import JobRunner
from src.events import EventLog
from src.server import BeanServer, _install_signal_handlers
from src.service import PROTOCOL_VERSION, ServiceClient, ServiceError
from src.storage import JobStore


class ServiceTests(unittest.TestCase):
    def test_disconnect_after_submit_does_not_interrupt_job_or_server(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(data_dir=temporary_directory)
            server = BeanServer(("127.0.0.1", 0), runner)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            request_id = "client-disconnect-test"
            request = {
                "version": "1.0",
                "operation": "submit",
                "request_id": request_id,
                "command": [
                    sys.executable,
                    "-c",
                    "import time; time.sleep(0.1); print('still-running')",
                ],
            }
            try:
                with socket.create_connection(server.server_address, timeout=2) as conn:
                    conn.sendall(
                        (json.dumps(request, separators=(",", ":")) + "\n").encode()
                    )

                deadline = time.monotonic() + 5
                job = None
                while time.monotonic() < deadline:
                    jobs = runner.list_jobs()
                    job = next(
                        (item for item in jobs if item.request_id == request_id),
                        None,
                    )
                    if job is not None and job.is_terminal:
                        break
                    time.sleep(0.01)

                self.assertIsNotNone(job)
                self.assertEqual(job.status.value, "SUCCEEDED")
                self.assertEqual(job.stdout, "still-running\n")
                self.assertTrue(
                    ServiceClient(
                        temporary_directory,
                        host="127.0.0.1",
                        port=server.server_address[1],
                    ).request("ping")["ok"]
                )
            finally:
                server.shutdown()
                server_thread.join(timeout=3)
                server.server_close()
                runner.shutdown()

    def test_json_lines_client_uses_persistent_runner(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(
                data_dir=temporary_directory,
                max_concurrency=1,
                max_queue_size=1,
            )
            server = BeanServer(("127.0.0.1", 0), runner)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            client = ServiceClient(
                temporary_directory,
                host="127.0.0.1",
                port=server.server_address[1],
            )
            try:
                submission = client.request(
                    "submit",
                    command=[
                        sys.executable,
                        "-c",
                        "import os; print(os.getcwd()); print('network-ready')",
                    ],
                    request_id="protocol-test",
                    cwd=temporary_directory,
                )
                job_id = submission["job"]["id"]

                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    job = client.request("status", job_id=job_id)["job"]
                    if job["status"] in {"SUCCEEDED", "FAILED", "CANCELED"}:
                        break
                    time.sleep(0.01)

                self.assertEqual(job["status"], "SUCCEEDED")
                output = client.request("output", job_id=job_id)
                self.assertEqual(
                    output["stdout"],
                    f"{temporary_directory}\nnetwork-ready\n",
                )
                metrics = client.request("metrics", job_id=job_id)
                self.assertEqual(metrics["job_id"], job_id)
                self.assertGreater(metrics["metrics"]["duration_seconds"], 0)
                self.assertIsInstance(metrics["unsupported_metrics"], list)
                self.assertEqual(client.request("jobs")["jobs"][0]["id"], job_id)
                with self.assertRaises(ServiceError):
                    client.request("cancel", job_id="missing-job")
                health = client.request("health")
                self.assertEqual(health["status"], "healthy")
                self.assertGreaterEqual(health["uptime_seconds"], 0)
                self.assertEqual(health["jobs"]["running"], 0)
                self.assertEqual(health["jobs"]["queued"], 0)
                self.assertGreaterEqual(health["recent_error_count"], 1)
                events = client.request("events")["events"]
                self.assertTrue(
                    any(
                        event["event"] == "job_finished"
                        and event["job_id"] == job_id
                        for event in events
                    )
                )
                self.assertTrue(
                    any(
                        event["event"] == "request_rejected"
                        and event["job_id"] == "missing-job"
                        for event in events
                    )
                )

                running = client.request(
                    "submit",
                    command=[
                        sys.executable,
                        "-c",
                        "import time; time.sleep(30)",
                    ],
                    request_id="queue-capacity-running",
                )
                queued = client.request(
                    "submit",
                    command=[
                        sys.executable,
                        "-c",
                        "import time; time.sleep(30)",
                    ],
                    request_id="queue-capacity-queued",
                )
                self.assertEqual(running["job"]["status"], "RUNNING")
                self.assertEqual(queued["job"]["status"], "QUEUED")
                with self.assertRaisesRegex(ServiceError, "Cola llena"):
                    client.request(
                        "submit",
                        command=[sys.executable, "-c", "print('rejected')"],
                        request_id="queue-capacity-rejected",
                    )
                self.assertEqual(len(client.request("jobs")["jobs"]), 3)

                self.assertTrue(client.request("stop")["ok"])
                server_thread.join(timeout=3)
                self.assertFalse(server_thread.is_alive())
            finally:
                if server_thread.is_alive():
                    server.shutdown()
                    server_thread.join(timeout=3)
                server.server_close()
                runner.shutdown()

    def test_loopback_vs_remote_host_detection(self) -> None:
        for local_host in ("127.0.0.1", "localhost", "::1"):
            client = ServiceClient(host=local_host)
            self.assertFalse(client.is_remote)
            self.assertEqual(client.host, "127.0.0.1")

        for remote_host in ("192.168.1.50", "10.8.0.2", "bean-server.local"):
            client = ServiceClient(host=remote_host)
            self.assertTrue(client.is_remote)

    def test_invalid_host_and_timeout_raise_value_error(self) -> None:
        for invalid_host in ("", "   ", "192.168.1.1 extra"):
            with self.assertRaises(ValueError):
                ServiceClient(host=invalid_host)
        for invalid_timeout in (0, -2.5, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                ServiceClient(host="192.168.1.50", timeout=invalid_timeout)

    def test_server_rejects_remote_host_without_explicit_opt_in(self) -> None:
        from src.server import serve

        with tempfile.TemporaryDirectory() as temporary_directory:
            with self.assertRaisesRegex(ValueError, "--allow-network"):
                serve(
                    Path(temporary_directory),
                    "0.0.0.0",
                    43827,
                    1,
                    10,
                )

    def test_remote_server_requires_and_enforces_explicit_network_allowlist(self) -> None:
        from src.server import BeanServer, serve

        with tempfile.TemporaryDirectory() as temporary_directory:
            with self.assertRaisesRegex(ValueError, "Red autorizada inválida"):
                BeanServer(("127.0.0.1", 0), None, ("not-a-network",))
            with self.assertRaisesRegex(ValueError, "--allow-network"):
                serve(
                    Path(temporary_directory),
                    "0.0.0.0",
                    43827,
                    1,
                    10,
                )

        server = BeanServer(
            ("127.0.0.1", 0),
            None,
            ("192.168.10.0/24", "10.8.0.4/32", "fd00::/8"),
        )
        try:
            self.assertTrue(server.is_peer_allowed("127.0.0.1"))
            self.assertTrue(server.is_peer_allowed("192.168.10.27"))
            self.assertTrue(server.is_peer_allowed("10.8.0.4"))
            self.assertTrue(server.is_peer_allowed("fd00::1234"))
            self.assertFalse(server.is_peer_allowed("192.168.11.27"))
            self.assertFalse(server.is_peer_allowed("198.51.100.8"))
            self.assertFalse(server.is_peer_allowed("not-an-ip"))
        finally:
            server.server_close()

    def test_remote_client_never_starts_local_daemon_on_connection_error(self) -> None:
        client = ServiceClient(host="192.0.2.10", port=43827, timeout=0.5)
        with patch.object(client, "_start_service") as start_mock, patch.object(
            client, "_exchange", side_effect=ConnectionRefusedError("refused")
        ):
            with self.assertRaisesRegex(ServiceError, "operación remota 'ping'"):
                client.request("ping")
            start_mock.assert_not_called()

    def test_server_rejects_incompatible_protocol_versions(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(data_dir=temporary_directory)
            server = BeanServer(("127.0.0.1", 0), runner)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            client = ServiceClient(
                temporary_directory,
                host="127.0.0.1",
                port=server.server_address[1],
            )
            try:
                with self.assertRaisesRegex(ServiceError, "Versión de protocolo"):
                    client._exchange({"version": "0.9", "operation": "ping"})
                events = runner.event_log.recent()
                self.assertEqual(events[-1]["event"], "request_rejected")
                self.assertIn("Versión de protocolo", events[-1]["details"]["error"])
            finally:
                server.shutdown()
                server_thread.join(timeout=3)
                server.server_close()
                runner.shutdown()

    def test_fragmented_request_and_sequential_requests_are_supported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(data_dir=temporary_directory)
            server = BeanServer(("127.0.0.1", 0), runner)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            client = ServiceClient(
                temporary_directory,
                host="127.0.0.1",
                port=server.server_address[1],
            )
            try:
                with socket.create_connection(server.server_address, timeout=2) as conn:
                    conn.sendall(b'{"version":"1.0",')
                    time.sleep(0.02)
                    conn.sendall(b'"operation":"ping"}\n')
                    with conn.makefile("rb") as stream:
                        fragmented_response = json.loads(stream.readline())
                self.assertTrue(fragmented_response["ok"])
                self.assertTrue(client.request("ping")["ok"])
                self.assertEqual(client.request("health")["status"], "healthy")
            finally:
                server.shutdown()
                server_thread.join(timeout=3)
                server.server_close()
                runner.shutdown()

    def test_truncated_response_without_newline_is_rejected(self) -> None:
        import socket

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]

            def send_truncated() -> None:
                conn, _ = listener.accept()
                with conn:
                    conn.recv(4096)
                    conn.sendall(b'{"ok":true')

            thread = threading.Thread(target=send_truncated, daemon=True)
            thread.start()
            client = ServiceClient(host="127.0.0.1", port=port, timeout=2.0)
            with self.assertRaisesRegex(ServiceError, "respuesta completa"):
                client._exchange({"version": "1.0", "operation": "ping"})
            thread.join(timeout=2)

    def test_remote_listener_requires_explicit_opt_in(self) -> None:
        from src.server import serve

        with tempfile.TemporaryDirectory() as temporary_directory:
            with self.assertRaisesRegex(ValueError, "--allow-network"):
                serve(
                    Path(temporary_directory),
                    "10.0.0.10",
                    43827,
                    1,
                    10,
                )
        secret = "beanrunner-test-token-" + ("x" * 32)
        with patch.dict(os.environ, {"BEANRUNNER_AUTH_TOKEN": ""}):
            client = ServiceClient(host="10.0.0.10", port=43827)
            self.assertTrue(client.is_remote)
            self.assertIsNone(client.auth_token)
        with patch.dict(os.environ, {"BEANRUNNER_AUTH_TOKEN": secret}):
            client = ServiceClient(
                host="10.0.0.10",
                port=43827,
            )
            self.assertEqual(client.auth_token, secret)

    def test_authenticated_service_rejects_missing_token(self) -> None:
        secret = "beanrunner-test-token-" + ("x" * 32)
        runner = JobRunner()
        server = BeanServer(("127.0.0.1", 0), runner, auth_token=secret)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        unauthenticated = ServiceClient(
            host="127.0.0.1",
            port=server.server_address[1],
        )
        authenticated = ServiceClient(
            host="127.0.0.1",
            port=server.server_address[1],
            auth_token=secret,
        )
        invalid_token_client = ServiceClient(
            host="127.0.0.1",
            port=server.server_address[1],
            auth_token="invalid-token-" + ("y" * 32),
        )
        try:
            with self.assertRaisesRegex(ServiceError, "Autenticación"):
                unauthenticated.request("jobs")
            with self.assertRaisesRegex(ServiceError, "Autenticación"):
                invalid_token_client.request("jobs")
            with self.assertRaisesRegex(ServiceError, "Autenticación"):
                unauthenticated._exchange(
                    {"operation": "ping", "auth_token": "no-ascii-ñ"}
                )
            self.assertTrue(authenticated.request("ping")["ok"])
            self.assertTrue(authenticated.request("stop")["ok"])
            server_thread.join(timeout=3)
            self.assertFalse(server_thread.is_alive())
        finally:
            if server_thread.is_alive():
                server.shutdown()
                server_thread.join(timeout=3)
            server.server_close()
            runner.shutdown()

    def test_concurrent_clients_submit_and_query_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(
                max_concurrency=3,
                data_dir=temporary_directory,
                max_queue_size=8,
            )
            server = BeanServer(
                ("127.0.0.1", 0),
                runner,
                max_client_connections=8,
            )
            server_thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )
            server_thread.start()
            port = server.server_address[1]
            start_together = threading.Barrier(6)

            def submit(index: int) -> str:
                client = ServiceClient(
                    temporary_directory,
                    host="127.0.0.1",
                    port=port,
                )
                start_together.wait(timeout=3)
                response = client.request(
                    "submit",
                    command=[
                        sys.executable,
                        "-c",
                        "import time; time.sleep(0.1)",
                    ],
                    request_id=f"parallel-client-{index}",
                )
                return response["job"]["id"]

            try:
                with ThreadPoolExecutor(max_workers=6) as pool:
                    job_ids = list(pool.map(submit, range(6)))

                self.assertEqual(len(set(job_ids)), 6)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    if all(
                        runner.get_status(job_id).value
                        in {"SUCCEEDED", "FAILED", "CANCELED"}
                        for job_id in job_ids
                    ):
                        break
                    time.sleep(0.01)

                self.assertEqual(
                    [runner.get_status(job_id).value for job_id in job_ids],
                    ["SUCCEEDED"] * 6,
                )
                self.assertEqual(runner.executor.active_count, 0)
                self.assertEqual(runner.executor.monitors, {})
                client = ServiceClient(
                    temporary_directory,
                    host="127.0.0.1",
                    port=port,
                )
                self.assertEqual(len(client.request("jobs")["jobs"]), 6)
                self.assertTrue(client.request("stop")["ok"])
                server_thread.join(timeout=3)
                self.assertFalse(server_thread.is_alive())
            finally:
                if server_thread.is_alive():
                    server.shutdown()
                    server_thread.join(timeout=3)
                server.server_close()
                runner.shutdown()

    def test_connection_limit_rejects_extra_client_without_hanging(self) -> None:
        runner = JobRunner()
        server = BeanServer(
            ("127.0.0.1", 0),
            runner,
            max_client_connections=1,
        )
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        idle_connection = socket.create_connection(server.server_address)
        try:
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if not server._client_slots.acquire(blocking=False):
                    break
                server._client_slots.release()
                time.sleep(0.01)
            else:
                self.fail("First connection did not occupy a client slot")

            client = ServiceClient(
                host="127.0.0.1",
                port=server.server_address[1],
            )
            with self.assertRaisesRegex(ServiceError, "límite de conexiones"):
                client._exchange({"version": PROTOCOL_VERSION, "operation": "ping"})
        finally:
            idle_connection.close()
            server.request_shutdown("test")
            server_thread.join(timeout=3)
            server.wait_for_shutdown()
            server.server_close()
            runner.shutdown()

    def test_signal_shutdown_waits_for_idle_connection_handlers(self) -> None:
        runner = JobRunner()
        server = BeanServer(("127.0.0.1", 0), runner)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        connection = socket.create_connection(server.server_address)
        previous_handlers = _install_signal_handlers(server)
        try:
            time.sleep(0.1)
            signal_handler = signal.getsignal(signal.SIGTERM)
            signal_handler(signal.SIGTERM, None)
            server_thread.join(timeout=3)
            server.wait_for_shutdown()

            self.assertFalse(server_thread.is_alive())
            self.assertEqual(server.shutdown_reason, "SIGTERM")
        finally:
            for signum, previous_handler in previous_handlers.items():
                signal.signal(signum, previous_handler)
            connection.close()
            if server_thread.is_alive():
                server.shutdown()
                server_thread.join(timeout=3)
            server.server_close()
            runner.shutdown()

    @unittest.skipUnless(os.name == "posix", "POSIX signal handling is required")
    def test_os_signals_cancel_jobs_and_release_service_resources(self) -> None:
        for signum in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=signal.Signals(signum).name):
                self._assert_service_shutdown(signum)

    def test_stop_operation_cancels_jobs_and_releases_service_resources(self) -> None:
        self._assert_service_shutdown(None)

    def _assert_service_shutdown(self, signum: int | None) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            with socket.socket() as port_socket:
                port_socket.bind(("127.0.0.1", 0))
                port = port_socket.getsockname()[1]

            repository_root = Path(__file__).resolve().parents[1]
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "src.server",
                    "--data-dir",
                    temporary_directory,
                    "--port",
                    str(port),
                    "--max-concurrency",
                    "1",
                    "--max-queue-size",
                    "2",
                ],
                cwd=repository_root,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                client = ServiceClient(temporary_directory, port=port)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        client._exchange({"version": PROTOCOL_VERSION, "operation": "ping"})
                        break
                    except (OSError, ServiceError):
                        if process.poll() is not None:
                            stdout, stderr = process.communicate()
                            self.fail(
                                f"Service exited during startup: {stdout}\n{stderr}"
                            )
                        time.sleep(0.05)
                else:
                    self.fail("Service did not become available")

                submission = client.request(
                    "submit",
                    command=[
                        sys.executable,
                        "-c",
                        "import time; time.sleep(30)",
                    ],
                    request_id="signal-shutdown-test",
                )
                job_id = submission["job"]["id"]
                job_pid = submission["job"]["pid"]
                self.assertEqual(submission["job"]["status"], "RUNNING")
                queued_submission = client.request(
                    "submit",
                    command=[
                        sys.executable,
                        "-c",
                        "import time; time.sleep(30)",
                    ],
                    request_id="signal-shutdown-queued-test",
                )
                queued_job_id = queued_submission["job"]["id"]
                self.assertEqual(queued_submission["job"]["status"], "QUEUED")

                if signum is None:
                    self.assertTrue(client.request("stop")["ok"])
                else:
                    os.kill(process.pid, signum)
                stdout, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, f"{stdout}\n{stderr}")

                jobs = JobStore(temporary_directory).load()
                job = jobs[job_id]
                queued_job = jobs[queued_job_id]
                self.assertEqual(job.status.value, "CANCELED")
                self.assertEqual(queued_job.status.value, "CANCELED")
                self.assertIsNotNone(job.finished_at)
                self.assertIsNotNone(queued_job.finished_at)
                self.assertIsNotNone(job.exit_code)
                self.assertIsNotNone(job_pid)
                if os.name == "posix":
                    with self.assertRaises(ProcessLookupError):
                        os.kill(job_pid, 0)

                with socket.socket() as released_port:
                    released_port.setsockopt(
                        socket.SOL_SOCKET,
                        socket.SO_REUSEADDR,
                        1,
                    )
                    released_port.bind(("127.0.0.1", port))

                events = EventLog(temporary_directory).recent()
                self.assertTrue(
                    any(event["event"] == "service_stopped" for event in events)
                )
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate(timeout=5)


if __name__ == "__main__":
    unittest.main()
