import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

from src.Job_Runner import JobRunner
from src.events import EventLog
from src.models import Job, JobStatus
from src.storage import JobStore, StorageError


class JobStoreTests(unittest.TestCase):
    def test_round_trip_persists_metadata_and_consolidated_output_log(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            job = Job(
                command=["echo", "persisted"],
                request_id="request-1",
                cwd=temporary_directory,
            )
            job.transition_to(JobStatus.RUNNING)
            job.stdout = "standard output\n"
            job.stderr = "standard error\n"
            job.metrics = {
                "duration_seconds": 1.25,
                "cpu_time_seconds": 0.75,
                "peak_memory_bytes": 2048,
            }
            job.unsupported_metrics = ["io_bytes"]
            job.exit_code = 0
            job.transition_to(JobStatus.SUCCEEDED)
            store.save(job)

            restored = store.load()[job.id]

            self.assertEqual(restored.to_dict(), job.to_dict())
            self.assertEqual(restored.stdout, job.stdout)
            self.assertEqual(restored.stderr, job.stderr)
            self.assertEqual(restored.metrics, job.metrics)
            self.assertEqual(restored.unsupported_metrics, job.unsupported_metrics)
            job_dir = Path(temporary_directory) / "jobs" / job.id
            self.assertTrue((job_dir / "metadata.json").is_file())
            self.assertFalse((job_dir / "stdout.log").exists())
            self.assertFalse((job_dir / "stderr.log").exists())

            output_records = [
                json.loads(line)
                for line in (Path(temporary_directory) / "outputs.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            self.assertEqual(
                output_records,
                [
                    {
                        "schema_version": 1,
                        "job_id": job.id,
                        "stdout": job.stdout,
                        "stderr": job.stderr,
                    }
                ],
            )

    def test_consolidated_output_log_preserves_each_job_and_stream(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            first = Job(command=["first"])
            first.stdout = "first stdout\n"
            first.stderr = "first stderr\n"
            second = Job(command=["second"])
            second.stdout = "second stdout\n"
            second.stderr = "second stderr\n"
            store.save(first)
            store.save(second)

            restored = store.load()

            self.assertEqual(restored[first.id].stdout, first.stdout)
            self.assertEqual(restored[first.id].stderr, first.stderr)
            self.assertEqual(restored[second.id].stdout, second.stdout)
            self.assertEqual(restored[second.id].stderr, second.stderr)
            self.assertFalse(
                list((Path(temporary_directory) / "jobs").glob("*/stdout.log"))
            )
            self.assertFalse(
                list((Path(temporary_directory) / "jobs").glob("*/stderr.log"))
            )

    def test_load_migrates_legacy_output_files_on_next_save(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            job = Job(command=["legacy"])
            job_dir = Path(temporary_directory) / "jobs" / job.id
            job_dir.mkdir(parents=True)
            metadata = {"schema_version": 1, **job.to_dict()}
            (job_dir / "metadata.json").write_text(
                json.dumps(metadata), encoding="utf-8"
            )
            (job_dir / "stdout.log").write_text("legacy stdout\n", encoding="utf-8")
            (job_dir / "stderr.log").write_text("legacy stderr\n", encoding="utf-8")

            restored = store.load()[job.id]
            store.save(restored)

            reloaded = store.load()[job.id]
            self.assertEqual(reloaded.stdout, "legacy stdout\n")
            self.assertEqual(reloaded.stderr, "legacy stderr\n")
            self.assertFalse((job_dir / "stdout.log").exists())
            self.assertFalse((job_dir / "stderr.log").exists())

    def test_corrupt_output_log_fails_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            store.output_log_path.write_text("{broken\n", encoding="utf-8")

            with self.assertRaisesRegex(StorageError, "Registro de salida inválido"):
                store.load()

    def test_restart_marks_unfinished_work_failed_with_reason(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            job = Job(command=["sleep", "10"], request_id="request-2")
            job.transition_to(JobStatus.RUNNING)
            store.save(job)

            runner = JobRunner(data_dir=temporary_directory)
            restored = runner.get_job(job.id)

            self.assertIsNotNone(restored)
            self.assertEqual(restored.status, JobStatus.FAILED)
            self.assertIn("reinició", restored.error_message)
            self.assertEqual(store.load()[job.id].status, JobStatus.FAILED)
            events = EventLog(temporary_directory).recent()
            self.assertEqual(events[-1]["event"], "job_interrupted")
            self.assertEqual(events[-1]["job_id"], job.id)
            runner.shutdown()

    def test_restart_resumes_queued_jobs_in_creation_order(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            first = Job(
                command=[
                    sys.executable,
                    "-c",
                    "import time; time.sleep(0.1); print('first')",
                ]
            )
            second = Job(
                command=[sys.executable, "-c", "print('second')"]
            )
            store.save(first)
            store.save(second)

            runner = JobRunner(
                data_dir=temporary_directory,
                max_concurrency=1,
            )
            try:
                restored_first = runner.get_job(first.id)
                restored_second = runner.get_job(second.id)
                self.assertIsNotNone(restored_first)
                self.assertIsNotNone(restored_second)

                deadline = time.monotonic() + 5
                while (
                    not restored_first.is_terminal
                    or not restored_second.is_terminal
                ) and time.monotonic() < deadline:
                    time.sleep(0.01)
                runner.executor.wait_for_jobs([first.id, second.id])

                self.assertEqual(restored_first.status, JobStatus.SUCCEEDED)
                self.assertEqual(restored_second.status, JobStatus.SUCCEEDED)
                self.assertEqual(restored_first.stdout, "first\n")
                self.assertEqual(restored_second.stdout, "second\n")
                requeued_events = [
                    event
                    for event in EventLog(temporary_directory).recent()
                    if event["event"] == "job_requeued"
                ]
                self.assertEqual(
                    [event["job_id"] for event in requeued_events],
                    [first.id, second.id],
                )
                started_events = [
                    event
                    for event in EventLog(temporary_directory).recent()
                    if event["event"] == "job_started"
                ]
                self.assertEqual(
                    [event["job_id"] for event in started_events],
                    [first.id, second.id],
                )
            finally:
                runner.shutdown()

    def test_metadata_is_persisted_through_queue_running_and_cancellation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            runner = JobRunner(
                max_concurrency=1,
                data_dir=temporary_directory,
                max_queue_size=1,
            )
            try:
                running = runner.submit_job(
                    [sys.executable, "-c", "import time; time.sleep(30)"]
                )
                queued = runner.submit_job(
                    [sys.executable, "-c", "print('queued')"]
                )
                running_metadata_path = (
                    Path(temporary_directory)
                    / "jobs"
                    / running.id
                    / "metadata.json"
                )
                queued_metadata_path = (
                    Path(temporary_directory)
                    / "jobs"
                    / queued.id
                    / "metadata.json"
                )

                running_metadata = json.loads(
                    running_metadata_path.read_text(encoding="utf-8")
                )
                queued_metadata = json.loads(
                    queued_metadata_path.read_text(encoding="utf-8")
                )
                self.assertEqual(running_metadata["status"], "RUNNING")
                self.assertFalse(running_metadata["cancel_requested"])
                self.assertEqual(queued_metadata["status"], "QUEUED")

                canceled, message = runner.cancel_job(running.id)
                self.assertTrue(canceled, message)
                runner.executor.wait_for_jobs([running.id])

                running_metadata = json.loads(
                    running_metadata_path.read_text(encoding="utf-8")
                )
                self.assertEqual(running_metadata["status"], "CANCELED")
                self.assertTrue(running_metadata["cancel_requested"])
                self.assertIsNotNone(running_metadata["finished_at"])

                canceled, message = runner.cancel_job(queued.id)
                self.assertTrue(canceled, message)
                queued_metadata = json.loads(
                    queued_metadata_path.read_text(encoding="utf-8")
                )
                self.assertEqual(queued_metadata["status"], "CANCELED")
                self.assertIsNotNone(queued_metadata["finished_at"])
            finally:
                runner.shutdown()

    def test_corrupt_metadata_fails_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            job_dir = Path(temporary_directory) / "jobs" / "corrupt"
            job_dir.mkdir()
            (job_dir / "metadata.json").write_text("{broken", encoding="utf-8")

            with self.assertRaisesRegex(RuntimeError, "No se pudieron cargar"):
                store.load()


if __name__ == "__main__":
    unittest.main()
