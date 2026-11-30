"""Integration tests for remote lifecycle operations (Issue #57)."""

import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from src import cli
from src.Job_Runner import JobRunner
from src.server import BeanServer
from src.service import ServiceClient, ServiceError


class RemoteOperationsTests(unittest.TestCase):
    def _make_remote_client(
        self,
        port: int,
        *,
        auth_token: str | None = None,
        timeout: float = 5.0,
    ) -> ServiceClient:
        # Connect to the test server port while exercising the remote client path.
        client = ServiceClient(
            host="127.0.0.1",
            port=port,
            timeout=timeout,
            auth_token=auth_token,
        )
        client.is_remote = True
        return client

    def _wait_terminal(
        self,
        client: ServiceClient,
        job_id: str,
        timeout: float = 5.0,
    ) -> dict:
        deadline = time.monotonic() + timeout
        job = client.get_status(job_id)
        while job["status"] not in {"SUCCEEDED", "FAILED", "CANCELED"} and time.monotonic() < deadline:
            time.sleep(0.02)
            job = client.get_status(job_id)
        return job

    def test_remote_client_full_lifecycle_submit_list_status_output_cancel(self) -> None:
        secret = "beanrunner-issue57-remote-token-" + ("a" * 16)
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(
                data_dir=temporary_directory,
                max_concurrency=2,
                max_queue_size=10,
            )
            server = BeanServer(("127.0.0.1", 0), runner, auth_token=secret)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            port = server.server_address[1]
            client = self._make_remote_client(port, auth_token=secret)
            try:
                # 1. Ping remoto autenticado
                self.assertTrue(client.ping()["ok"])

                # 2. Enviar trabajo con stdout y stderr separados
                submitted = client.submit_job(
                    [
                        sys.executable,
                        "-c",
                        "import sys; print('linea-stdout'); print('linea-stderr', file=sys.stderr)",
                    ],
                    request_id="remote-lifecycle-io",
                )
                io_job_id = submitted["id"]
                self.assertIsNone(submitted["cwd"])

                # 3. Consultar estado hasta terminar
                final_io = self._wait_terminal(client, io_job_id)
                self.assertEqual(final_io["status"], "SUCCEEDED")
                self.assertEqual(final_io["exit_code"], 0)

                # 4. Recuperar stdout y stderr separados
                output = client.get_output(io_job_id)
                self.assertEqual(output["stdout"], "linea-stdout\n")
                self.assertEqual(output["stderr"], "linea-stderr\n")

                # 5. Enviar trabajo largo para probar listado filtrado y cancelación remota
                long_job = client.submit_job(
                    [sys.executable, "-c", "import time; time.sleep(30)"],
                    request_id="remote-lifecycle-cancel",
                )
                long_job_id = long_job["id"]

                # 6. Listar historial completo y filtrado por estado
                all_jobs = client.list_jobs()
                self.assertEqual({job["id"] for job in all_jobs}, {io_job_id, long_job_id})
                succeeded_jobs = client.list_jobs(status="SUCCEEDED")
                self.assertEqual([job["id"] for job in succeeded_jobs], [io_job_id])
                running_jobs = client.list_jobs(status="RUNNING")
                self.assertEqual([job["id"] for job in running_jobs], [long_job_id])

                # 7. Cancelar remotamente el trabajo en ejecución
                cancel_message = client.cancel_job(long_job_id)
                self.assertTrue(cancel_message)
                final_long = self._wait_terminal(client, long_job_id)
                self.assertEqual(final_long["status"], "CANCELED")
                self.assertTrue(final_long["cancel_requested"])

                # 8. Consultar trabajo inexistente devuelve error claro
                with self.assertRaisesRegex(ServiceError, "No se encontró"):
                    client.get_status("job-inexistente")
            finally:
                server.request_shutdown("test_cleanup")
                server_thread.join(timeout=3)
                server.server_close()
                runner.shutdown()

    def test_remote_cli_full_lifecycle_commands(self) -> None:
        secret = "beanrunner-cli-issue57-token-" + ("b" * 16)
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(
                data_dir=temporary_directory,
                max_concurrency=2,
                max_queue_size=10,
            )
            server = BeanServer(("127.0.0.1", 0), runner, auth_token=secret)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            port = server.server_address[1]

            def remote_factory(**kwargs):
                return self._make_remote_client(
                    port,
                    auth_token=os.environ.get("BEANRUNNER_AUTH_TOKEN"),
                )

            def run_bean(args: list[str]) -> tuple[int, str, str]:
                out = io.StringIO()
                err = io.StringIO()
                code = cli.main(
                    args,
                    output_stream=out,
                    error_stream=err,
                    client_factory=remote_factory,
                )
                return code, out.getvalue(), err.getvalue()

            try:
                with patch.dict(os.environ, {"BEANRUNNER_AUTH_TOKEN": secret}):
                    # Enviar usando el comando explícito `submit`
                    code, out, err = run_bean(
                        [
                            "--host",
                            "10.0.0.5",
                            "--port",
                            str(port),
                            "--json",
                            "submit",
                            sys.executable,
                            "-c",
                            "import sys; sys.stdout.write('sin-salto'); sys.stderr.write('err-remoto')",
                        ]
                    )
                    self.assertEqual(code, 0, err)
                    job_id = json.loads(out)["id"]

                    # Esperar a que termine consultando `status`
                    deadline = time.monotonic() + 5
                    status_data = {}
                    while time.monotonic() < deadline:
                        code, out, err = run_bean(
                            ["--host", "10.0.0.5", "--port", str(port), "--json", "status", job_id]
                        )
                        self.assertEqual(code, 0, err)
                        status_data = json.loads(out)
                        if status_data["status"] in {"SUCCEEDED", "FAILED", "CANCELED"}:
                            break
                        time.sleep(0.02)
                    self.assertEqual(status_data["status"], "SUCCEEDED")

                    # Listar historial
                    code, out, err = run_bean(
                        ["--host", "10.0.0.5", "--port", str(port), "--json", "jobs", "SUCCEEDED"]
                    )
                    self.assertEqual(code, 0, err)
                    self.assertEqual([item["id"] for item in json.loads(out)], [job_id])

                    # Recuperar salida en formato humano (valida separación STDOUT/STDERR)
                    code, out, err = run_bean(
                        ["--host", "10.0.0.5", "--port", str(port), "output", job_id]
                    )
                    self.assertEqual(code, 0, err)
                    self.assertEqual(out, "STDOUT:\nsin-salto\nSTDERR:\nerr-remoto\n")

                    # Enviar trabajo largo y cancelarlo desde la CLI remota
                    code, out, err = run_bean(
                        [
                            "--host",
                            "10.0.0.5",
                            "--port",
                            str(port),
                            "--json",
                            "submit",
                            sys.executable,
                            "-c",
                            "import time; time.sleep(30)",
                        ]
                    )
                    self.assertEqual(code, 0, err)
                    long_id = json.loads(out)["id"]

                    code, out, err = run_bean(
                        ["--host", "10.0.0.5", "--port", str(port), "cancel", long_id]
                    )
                    self.assertEqual(code, 0, err)
                    self.assertNotEqual(out.strip(), "")
            finally:
                server.request_shutdown("test_cleanup")
                server_thread.join(timeout=3)
                server.server_close()
                runner.shutdown()

    def test_remote_output_transfers_large_fragmented_stdout_and_stderr(self) -> None:
        secret = "beanrunner-large-io-token-" + ("c" * 16)
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(data_dir=temporary_directory, max_concurrency=1)
            server = BeanServer(("127.0.0.1", 0), runner, auth_token=secret)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            port = server.server_address[1]
            client = self._make_remote_client(port, auth_token=secret)
            try:
                job = client.submit_job(
                    [
                        sys.executable,
                        "-c",
                        "import sys; print('O' * 120000); print('E' * 60000, file=sys.stderr)",
                    ],
                    request_id="remote-large-output",
                )
                final_job = self._wait_terminal(client, job["id"])
                self.assertEqual(final_job["status"], "SUCCEEDED", final_job)
                output = client.get_output(job["id"])
                self.assertEqual(len(output["stdout"]), 120001)
                self.assertEqual(len(output["stderr"]), 60001)
                self.assertTrue(output["stdout"].startswith("OOOOO"))
                self.assertTrue(output["stderr"].startswith("EEEEE"))
            finally:
                server.request_shutdown("test_cleanup")
                server_thread.join(timeout=3)
                server.server_close()
                runner.shutdown()

    def test_remote_cli_submit_without_program_returns_usage_error(self) -> None:
        class NoRequestClient:
            is_remote = True

            def request(self, *args, **kwargs):
                raise AssertionError("No debe enviarse ninguna solicitud de red")

        output = io.StringIO()
        errors = io.StringIO()
        code = cli.main(
            ["--host", "10.0.0.5", "submit"],
            output_stream=output,
            error_stream=errors,
            client_factory=lambda **kwargs: NoRequestClient(),
        )
        self.assertEqual(code, 2)
        self.assertIn("bean submit", errors.getvalue())


if __name__ == "__main__":
    unittest.main()