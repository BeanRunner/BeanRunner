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

    def test_loading_older_metadata_without_execution_host(self) -> None:
        job = Job(command=["echo", "legacy"])
        metadata = job.to_dict()
        metadata.pop("execution_host")

        restored = Job.from_dict(metadata)

        self.assertIsNone(restored.execution_host)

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

    def test_recovery_cleans_orphan_temp_files_and_keeps_valid_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            job = Job(command=["echo", "ok"], request_id="req-tmp-1")
            job.transition_to(JobStatus.RUNNING)
            job.stdout = "salida integra\n"
            job.exit_code = 0
            job.transition_to(JobStatus.SUCCEEDED)
            store.save(job)

            job_dir = Path(temporary_directory) / "jobs" / job.id
            orphan_meta = job_dir / "metadata.json.ab12cd34.tmp"
            orphan_out = job_dir / "stdout.log.ef56gh78.tmp"
            orphan_meta.write_text("{parcial", encoding="utf-8")
            orphan_out.write_text("basura", encoding="utf-8")

            runner = JobRunner(data_dir=temporary_directory)
            try:
                restored = runner.get_job(job.id)
                self.assertIsNotNone(restored)
                self.assertEqual(restored.status, JobStatus.SUCCEEDED)
                self.assertEqual(restored.stdout, "salida integra\n")
                self.assertFalse(orphan_meta.exists())
                self.assertFalse(orphan_out.exists())
                self.assertEqual(len(runner.recovery_summary["removed_temp_files"]), 2)
                events = EventLog(temporary_directory).recent()
                self.assertTrue(
                    any(event["event"] == "storage_recovered" for event in events)
                )
            finally:
                runner.shutdown()

    def test_recovery_discards_uncommitted_job_dir_without_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            valid_job = Job(command=["echo", "alive"], request_id="req-valid-1")
            valid_job.transition_to(JobStatus.RUNNING)
            valid_job.exit_code = 0
            valid_job.transition_to(JobStatus.SUCCEEDED)
            store.save(valid_job)

            incomplete_dir = Path(temporary_directory) / "jobs" / "interrupted-write-job"
            incomplete_dir.mkdir()
            (incomplete_dir / "stdout.log").write_text("", encoding="utf-8")
            (incomplete_dir / "metadata.json.deadbeef.tmp").write_text(
                '{"id":"interrupted"', encoding="utf-8"
            )

            runner = JobRunner(data_dir=temporary_directory)
            try:
                self.assertFalse(incomplete_dir.exists())
                self.assertIsNotNone(runner.get_job(valid_job.id))
                self.assertEqual(
                    runner.recovery_summary["discarded_incomplete_jobs"],
                    ["interrupted-write-job"],
                )
            finally:
                runner.shutdown()

    def test_event_log_recovers_from_truncated_tail_after_crash(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            log = EventLog(temporary_directory)
            log.record("service_started", None, {"host": "127.0.0.1"})
            with log.path.open("ab") as stream:
                stream.write(b'{"timestamp":"2026-11-27T00:00:00+00:00","event":"cut')

            repaired = log.recover()
            self.assertTrue(repaired)
            events = log.recent()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["event"], "service_started")

    def test_recovery_distinguishes_terminal_interrupted_and_queued_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)

            succeeded = Job(command=["echo", "done"], request_id="req-done")
            succeeded.transition_to(JobStatus.RUNNING)
            succeeded.stdout = "done\n"
            succeeded.exit_code = 0
            succeeded.transition_to(JobStatus.SUCCEEDED)

            interrupted = Job(command=["sleep", "60"], request_id="req-running")
            interrupted.transition_to(JobStatus.RUNNING)
            interrupted.pid = 999999

            queued = Job(
                command=[sys.executable, "-c", "print('recovered-queued')"],
                request_id="req-queued",
            )

            store.save(succeeded)
            store.save(interrupted)
            store.save(queued)

            runner = JobRunner(data_dir=temporary_directory, max_concurrency=1)
            try:
                summary = runner.recovery_summary
                self.assertIn(succeeded.id, summary["terminal_preserved"])
                self.assertEqual(summary["interrupted_jobs"], [interrupted.id])
                self.assertEqual(summary["requeued_jobs"], [queued.id])

                restored_succeeded = runner.get_job(succeeded.id)
                restored_interrupted = runner.get_job(interrupted.id)
                restored_queued = runner.get_job(queued.id)

                self.assertEqual(restored_succeeded.status, JobStatus.SUCCEEDED)
                self.assertEqual(restored_succeeded.stdout, "done\n")
                self.assertEqual(restored_interrupted.status, JobStatus.FAILED)

                deadline = time.monotonic() + 5
                while not restored_queued.is_terminal and time.monotonic() < deadline:
                    time.sleep(0.01)
                runner.executor.wait_for_jobs([queued.id])
                self.assertEqual(restored_queued.status, JobStatus.SUCCEEDED)
                self.assertEqual(restored_queued.stdout, "recovered-queued\n")
            finally:
                runner.shutdown()

    def test_hard_crash_sigkill_restart_recovers_cleanly(self) -> None:
        import os
        import signal
        import subprocess

        with tempfile.TemporaryDirectory() as temporary_directory:
            crash_script = """
import sys, time
from src.Job_Runner import JobRunner
data_dir = sys.argv[1]
runner = JobRunner(data_dir=data_dir, max_concurrency=1, max_queue_size=5)
running = runner.submit_job([sys.executable, "-c", "import time; time.sleep(30)"], request_id="crash-running")
queued = runner.submit_job([sys.executable, "-c", "print('after-crash')"], request_id="crash-queued")
print(f"READY {running.id} {queued.id} {running.pid}", flush=True)
time.sleep(30)
"""
            running_id = ""
            queued_id = ""
            child_pid: int | None = None
            with subprocess.Popen(
                [sys.executable, "-c", crash_script, temporary_directory],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            ) as process:
                try:
                    assert process.stdout is not None
                    ready_line = process.stdout.readline().strip()
                    self.assertTrue(
                        ready_line.startswith("READY "),
                        f"Salida inesperada del proceso simulado: {ready_line!r}",
                    )
                    _, running_id, queued_id, raw_pid = ready_line.split()
                    child_pid = int(raw_pid)
                    if hasattr(signal, "SIGKILL"):
                        os.kill(process.pid, signal.SIGKILL)
                    else:
                        process.kill()
                    process.wait(timeout=5)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
                    if child_pid is not None:
                        try:
                            os.kill(
                                child_pid,
                                signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM,
                            )
                        except OSError:
                            pass

            recovered_runner = JobRunner(
                data_dir=temporary_directory,
                max_concurrency=1,
                max_queue_size=5,
            )
            try:
                running_job = recovered_runner.get_job(running_id)
                queued_job = recovered_runner.get_job(queued_id)
                self.assertIsNotNone(running_job)
                self.assertIsNotNone(queued_job)
                self.assertEqual(running_job.status, JobStatus.FAILED)
                self.assertNotEqual(running_job.status, JobStatus.RUNNING)

                deadline = time.monotonic() + 5
                while not queued_job.is_terminal and time.monotonic() < deadline:
                    time.sleep(0.01)
                recovered_runner.executor.wait_for_jobs([queued_id])
                self.assertEqual(queued_job.status, JobStatus.SUCCEEDED)
                self.assertEqual(queued_job.stdout, "after-crash\n")
            finally:
                recovered_runner.shutdown()

    def test_persists_and_queries_500_jobs_within_latency_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JobStore(temporary_directory)
            saved_ids: list[str] = []
            for index in range(500):
                job = Job(command=["echo", str(index)], request_id=f"bulk-{index}")
                job.transition_to(JobStatus.RUNNING)
                job.stdout = f"{index}\n"
                job.exit_code = 0
                job.transition_to(JobStatus.SUCCEEDED)
                store.save(job)
                saved_ids.append(job.id)

            runner = JobRunner(data_dir=temporary_directory)
            try:
                self.assertEqual(len(runner.list_jobs()), 500)
                start = time.perf_counter()
                sample = runner.get_job(saved_ids[250])
                elapsed = time.perf_counter() - start
                self.assertIsNotNone(sample)
                self.assertEqual(sample.stdout, "250\n")
                self.assertLess(elapsed, 1.0)
            finally:
                runner.shutdown()


if __name__ == "__main__":
    unittest.main()
