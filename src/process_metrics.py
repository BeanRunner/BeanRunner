"""Best-effort per-process resource measurements using operating-system APIs."""

import ctypes
import os
import sys
import threading
from pathlib import Path


_SAMPLE_INTERVAL_SECONDS = 0.02


class ProcessMetricsSampler:
    """Samples CPU time and peak resident memory while a process is active."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.metrics: dict[str, int | float] = {}
        self.unsupported: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sample_lock = threading.Lock()
        self._sampling_error: str | None = None
        if sys.platform.startswith("linux") or os.name == "nt":
            self._thread = threading.Thread(
                target=self._sample_until_stopped,
                name=f"beanrunner-metrics-{pid}",
                daemon=True,
            )
        else:
            self.unsupported.update({"cpu_time_seconds", "peak_memory_bytes"})

    def start(self) -> None:
        if self._thread is not None:
            self._thread.start()

    def finish(self) -> tuple[dict[str, int | float], list[str]]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._sample()
            for metric in ("cpu_time_seconds", "peak_memory_bytes"):
                if metric not in self.metrics and metric not in self.unsupported:
                    reason = (
                        f"sampling unavailable: {self._sampling_error}"
                        if self._sampling_error
                        else "no sample collected before process exit"
                    )
                    self.unsupported.add(f"{metric} ({reason})")
        return dict(self.metrics), sorted(self.unsupported)

    def _sample_until_stopped(self) -> None:
        while not self._stop.is_set():
            self._sample()
            self._stop.wait(_SAMPLE_INTERVAL_SECONDS)

    def _sample(self) -> None:
        try:
            if sys.platform.startswith("linux"):
                values = self._sample_linux()
            else:
                values = self._sample_windows()
        except (OSError, ValueError) as error:
            self._sampling_error = str(error)
            return
        with self._sample_lock:
            self.metrics.update(values)

    def _sample_linux(self) -> dict[str, int | float]:
        process_dir = f"/proc/{self.pid}"
        stat = Path(f"{process_dir}/stat").read_text(encoding="ascii")
        fields = stat[stat.rfind(")") + 2 :].split()
        clock_ticks = os.sysconf("SC_CLK_TCK")
        cpu_ticks = int(fields[11]) + int(fields[12])
        memory_status = Path(f"{process_dir}/status").read_text(encoding="ascii")
        peak_memory = None
        for line in memory_status.splitlines():
            if line.startswith("VmHWM:"):
                peak_memory = int(line.split()[1]) * 1024
                break
        values: dict[str, int | float] = {
            "cpu_time_seconds": cpu_ticks / clock_ticks,
        }
        if peak_memory is not None:
            values["peak_memory_bytes"] = peak_memory
        return values

    def _sample_windows(self) -> dict[str, int | float]:
        from ctypes import wintypes

        class FileTime(ctypes.Structure):
            _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        kernel32.GetProcessTimes.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(FileTime),
            ctypes.POINTER(FileTime),
            ctypes.POINTER(FileTime),
            ctypes.POINTER(FileTime),
        ]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(ProcessMemoryCounters),
            wintypes.DWORD,
        ]
        process_handle = kernel32.OpenProcess(0x0410, False, self.pid)
        if not process_handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            created = FileTime()
            exited = FileTime()
            kernel = FileTime()
            user = FileTime()
            if not kernel32.GetProcessTimes(
                process_handle,
                ctypes.byref(created),
                ctypes.byref(exited),
                ctypes.byref(kernel),
                ctypes.byref(user),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            counters = ProcessMemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            if not psapi.GetProcessMemoryInfo(
                process_handle,
                ctypes.byref(counters),
                counters.cb,
            ):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel32.CloseHandle(process_handle)

        def filetime_seconds(value: FileTime) -> float:
            ticks = (value.high << 32) | value.low
            return ticks / 10_000_000

        return {
            "cpu_time_seconds": filetime_seconds(kernel) + filetime_seconds(user),
            "peak_memory_bytes": counters.PeakWorkingSetSize,
        }
