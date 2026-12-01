import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import mock_open, patch

from src.service import ServiceClient


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "beanrunner_frozen_entrypoint", ROOT / "linux-package" / "entrypoint.py"
)
entrypoint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entrypoint)


class FrozenPackagingTests(unittest.TestCase):
    def test_service_command_for_source_and_frozen_runtime(self) -> None:
        client = ServiceClient(data_dir=ROOT / "build" / "service-test", port=12345)
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(Path, "mkdir"), patch.object(Path, "open", mock_open()), \
             patch("src.service.subprocess.Popen") as popen:
            for frozen, expected in (
                (False, ["-m", "src.server"]),
                (True, ["--_beanrunner-server"]),
            ):
                with self.subTest(frozen=frozen), patch.object(
                    sys, "frozen", frozen, create=True
                ):
                    client._start_service()
                    command = popen.call_args.args[0]
                    self.assertEqual(command[: 1 + len(expected)], [sys.executable, *expected])
                    self.assertEqual(command[-2:], ["--max-client-connections", "32"])

    def test_entrypoint_dispatches_cli(self) -> None:
        with patch.object(sys, "argv", ["bean", "ping"]), \
             patch.object(entrypoint.cli, "main", return_value=7) as cli, \
             patch.object(entrypoint.server, "main") as server:
            self.assertEqual(entrypoint.main(), 7)
            cli.assert_called_once_with()
            server.assert_not_called()

    def test_server_restores_original_library_path_for_jobs(self) -> None:
        for original in (None, "/original/libs"):
            env = {"LD_LIBRARY_PATH": "/bundled/libs"}
            if original is not None:
                env["LD_LIBRARY_PATH_ORIG"] = original
            with self.subTest(original=original), patch.dict(os.environ, env, clear=True), \
                 patch.object(sys, "argv", ["bean", "--_beanrunner-server", "--port", "42"]), \
                 patch.object(entrypoint.server, "main", return_value=3) as server:
                self.assertEqual(entrypoint.main(), 3)
                server.assert_called_once_with(["--port", "42"])
                self.assertEqual(os.environ.get("LD_LIBRARY_PATH"), original)
                self.assertNotIn("LD_LIBRARY_PATH_ORIG", os.environ)


if __name__ == "__main__":
    unittest.main()
