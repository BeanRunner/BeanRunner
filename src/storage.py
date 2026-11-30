"""Atomic persistence for job metadata and captured process output."""

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from .models import Job


class StorageError(RuntimeError):
    """Raised when persisted BeanRunner state cannot safely be read or written."""


class JobStore:
    """Stores each job in its own directory using replace-based atomic updates."""

    def __init__(self, data_dir: str | os.PathLike[str]) -> None:
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.jobs_dir = self.data_dir / "jobs"
        self.output_log_path = self.data_dir / "outputs.jsonl"
        self._lock = threading.RLock()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.last_load_report: dict[str, Any] = {
            "loaded_jobs": 0,
            "removed_temp_files": [],
            "discarded_incomplete_jobs": [],
        }

    def load(self) -> dict[str, Job]:
        """Load all jobs, cleaning interrupted write artifacts and failing on corrupt metadata."""
        jobs: dict[str, Job] = {}
        removed_temp_files: list[str] = []
        discarded_incomplete_jobs: list[str] = []

        with self._lock:
            output_records = self._read_output_records()
            for entry in sorted(self.jobs_dir.iterdir()):
                if entry.is_file() and entry.name.endswith(".tmp"):
                    entry.unlink(missing_ok=True)
                    removed_temp_files.append(entry.name)
                    continue
                if not entry.is_dir():
                    continue

                removed_temp_files.extend(self._cleanup_dir_temp_files(entry))
                metadata_path = entry / "metadata.json"
                if not metadata_path.is_file():
                    if self._is_uncommitted_job_dir(entry):
                        shutil.rmtree(entry)
                        discarded_incomplete_jobs.append(entry.name)
                        continue
                    raise StorageError(
                        f"Falta metadata.json para el trabajo persistido {entry.name}."
                    )
                try:
                    data = json.loads(metadata_path.read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError("los metadatos deben ser un objeto JSON")
                    if data.get("schema_version") != 1:
                        raise ValueError("versión de metadatos no compatible")
                    job = Job.from_dict(data)
                    if job.id != entry.name:
                        raise ValueError("el ID no coincide con el directorio")
                    output = output_records.get(job.id)
                    if output is None:
                        # Compatibilidad con instalaciones que usaban dos archivos.
                        job.stdout = self._read_output(entry / "stdout.log")
                        job.stderr = self._read_output(entry / "stderr.log")
                    else:
                        job.stdout = output["stdout"]
                        job.stderr = output["stderr"]
                except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
                    raise StorageError(
                        f"No se pudieron cargar los metadatos de {metadata_path}: {error}"
                    ) from error
                jobs[job.id] = job

            self.last_load_report = {
                "loaded_jobs": len(jobs),
                "removed_temp_files": removed_temp_files,
                "discarded_incomplete_jobs": discarded_incomplete_jobs,
            }
        return jobs

    @staticmethod
    def _cleanup_dir_temp_files(job_dir: Path) -> list[str]:
        removed: list[str] = []
        for child in sorted(job_dir.iterdir()):
            if child.is_file() and child.name.endswith(".tmp"):
                child.unlink(missing_ok=True)
                removed.append(f"{job_dir.name}/{child.name}")
        return removed

    @staticmethod
    def _is_uncommitted_job_dir(job_dir: Path) -> bool:
        """Return True if a directory without metadata.json only holds empty initial artifacts."""
        for child in job_dir.iterdir():
            if child.is_dir():
                return False
            if child.name in {"stdout.log", "stderr.log"} and child.stat().st_size == 0:
                continue
            return False
        return True

    def save(self, job: Job) -> None:
        """Persist output and metadata with each file replaced atomically."""
        if not job.id or Path(job.id).name != job.id or job.id in {".", ".."}:
            raise StorageError(f"ID de trabajo no válido para almacenamiento: {job.id!r}")
        job_dir = self.jobs_dir / job.id
        try:
            with self._lock:
                job_dir.mkdir(parents=True, exist_ok=True)
                output_records = self._read_output_records()
                output_records[job.id] = {
                    "stdout": job.stdout,
                    "stderr": job.stderr,
                }
                self._write_output_records(output_records)
                metadata = {
                    "schema_version": 1,
                    **job.to_dict(),
                }
                serialized = json.dumps(
                    metadata,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
                self._atomic_write(job_dir / "metadata.json", serialized)
                (job_dir / "stdout.log").unlink(missing_ok=True)
                (job_dir / "stderr.log").unlink(missing_ok=True)
        except OSError as error:
            raise StorageError(
                f"No se pudo persistir el trabajo {job.id} en {job_dir}: {error}"
            ) from error

    def _read_output_records(self) -> dict[str, dict[str, str]]:
        try:
            lines = self.output_log_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeError) as error:
            raise StorageError(
                f"No se pudo leer el registro de salidas {self.output_log_path}: {error}"
            ) from error

        records: dict[str, dict[str, str]] = {}
        for line_number, line in enumerate(lines, start=1):
            try:
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError("el registro no es un objeto")
                if record.get("schema_version") != 1:
                    raise ValueError("versión de registro no compatible")
                job_id = record.get("job_id")
                stdout = record.get("stdout")
                stderr = record.get("stderr")
                if not isinstance(job_id, str) or not job_id:
                    raise ValueError("job_id debe ser texto no vacío")
                if not isinstance(stdout, str) or not isinstance(stderr, str):
                    raise ValueError("stdout y stderr deben ser texto")
                if job_id in records:
                    raise ValueError(f"job_id duplicado: {job_id}")
                records[job_id] = {"stdout": stdout, "stderr": stderr}
            except (json.JSONDecodeError, ValueError) as error:
                raise StorageError(
                    f"Registro de salida inválido en {self.output_log_path}, "
                    f"línea {line_number}: {error}"
                ) from error
        return records

    def _write_output_records(self, records: dict[str, dict[str, str]]) -> None:
        lines = []
        for job_id in sorted(records):
            lines.append(
                json.dumps(
                    {
                        "schema_version": 1,
                        "job_id": job_id,
                        "stdout": records[job_id]["stdout"],
                        "stderr": records[job_id]["stderr"],
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )
        content = "" if not lines else "\n".join(lines) + "\n"
        self._atomic_write(self.output_log_path, content.encode("utf-8"))

    @staticmethod
    def _read_output(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8") if path.exists() else ""
        except (OSError, UnicodeError) as error:
            raise StorageError(f"No se pudo leer la salida {path}: {error}") from error

    @staticmethod
    def _atomic_write(path: Path, content: bytes) -> None:
        temporary_path = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
        try:
            with temporary_path.open("wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            for attempt in range(5):
                try:
                    os.replace(temporary_path, path)
                    break
                except PermissionError:
                    if os.name != "nt" or attempt == 4:
                        raise
                    time.sleep(0.01 * (attempt + 1))
        finally:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
        if os.name == "posix":
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)