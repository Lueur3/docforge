"""Job queue for batch conversion: a worker pool plus progress reporting."""
import contextlib
import logging
import os
import subprocess
import threading
from concurrent.futures import CancelledError
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from docforge.core.errors import friendly_error
from docforge.i18n import tr

log = logging.getLogger(__name__)


class Signal:
    """Lightweight pure-Python signal replacement."""

    def __init__(self) -> None:
        self._slots: list[Callable[..., None]] = []

    def connect(self, slot: Callable[..., None]) -> None:
        if slot not in self._slots:
            self._slots.append(slot)

    def disconnect(self, slot: Callable[..., None]) -> None:
        if slot in self._slots:
            self._slots.remove(slot)

    def emit(self, *args) -> None:
        for slot in list(self._slots):
            try:
                slot(*args)
            except Exception as e:
                log.exception("Ошибка в обработчике сигнала: %s", e)


@dataclass(frozen=True)
class Job:
    """One conversion: source file → result path."""
    input_path: str
    output_path: str
    job_id: int = 0  # Original selection index, including gaps for skipped inputs.

    @property
    def name(self) -> str:
        return Path(self.input_path).name


def pool_size(job_count: int, *, heavy: bool) -> int:
    """How many jobs to run at once.

    heavy=True (PDF via LaTeX/Chromium) forces a single worker: those engines
    are resource-hungry, and two MiKTeX processes installing packages at the
    same time can clash. Everything else runs a small pool — pandoc spends its
    time in a subprocess, so threads there actually overlap.
    """
    if heavy:
        return 1
    return max(1, min(4, os.cpu_count() or 1, job_count))


class BatchRunner(threading.Thread):
    """Runs a list of jobs and reports progress."""

    def __init__(self, jobs: list[Job], fn: Callable[..., None],
                 max_workers: int = 1) -> None:
        super().__init__(daemon=True)
        self.progress = Signal()   # (done, total, current file name)
        self.job_started = Signal()  # (job)
        self.job_finished = Signal()  # (job, status, error, done, total)
        self.message = Signal()    # (message: str)
        self.completed = Signal()  # (ok: int, failed: int)

        self._jobs = jobs
        self._fn = fn
        self._max_workers = max(1, max_workers)
        self._cancel_requested = threading.Event()
        self.cancelled_count = 0
        self.finishing = threading.Event()
        self._active_procs: set[subprocess.Popen] = set()
        self._lock = threading.Lock()

    def register_process(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._active_procs.add(proc)
            cancelled = self.cancel_requested
        if cancelled:
            self._stop_process(proc)

    def unregister_process(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._active_procs.discard(proc)

    def cancel(self) -> None:
        """Stop the queue; interrupt registered processes and await in-process work."""
        self._cancel_requested.set()
        with self._lock:
            processes = list(self._active_procs)
        for proc in processes:
            self._stop_process(proc)

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_requested.is_set()

    @staticmethod
    def _stop_process(proc: subprocess.Popen) -> None:
        if proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                # Pandoc may own a LaTeX child. Kill only this registered tree.
                subprocess.run(
                    [str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                     "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=10,
                )
            if proc.poll() is None:
                proc.kill()
        except (OSError, subprocess.TimeoutExpired):
            log.exception("Не удалось завершить дерево процесса %s", proc.pid)
            with contextlib.suppress(OSError):
                proc.kill()

    def _guarded(self, job: Job) -> None:
        if self.cancel_requested:
            raise CancelledError()

        self.job_started.emit(job)
        if self.cancel_requested:
            raise CancelledError()

        processes: list[subprocess.Popen] = []

        def on_proc(proc: subprocess.Popen) -> None:
            processes.append(proc)
            self.register_process(proc)

        try:
            self._fn(job, on_proc=on_proc)
        finally:
            for proc in processes:
                self._stop_process(proc)
                proc.wait()
                self.unregister_process(proc)

        if self.cancel_requested:
            raise CancelledError()

    def run(self) -> None:
        total = len(self._jobs)
        ok = failed = 0
        log.info("Пакетная обработка: %d задач, воркеров: %d", total, self._max_workers)
        with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
            futures = {pool.submit(self._guarded, job): job for job in self._jobs}
            for done, future in enumerate(as_completed(futures), start=1):
                job = futures[future]
                status, error = "done", ""
                try:
                    future.result()
                    ok += 1
                    if total > 1:
                        self.message.emit(f"✓ {job.name}")
                except Exception as e:
                    if isinstance(e, CancelledError) or self.cancel_requested:
                        status = "cancelled"
                        self.cancelled_count += 1
                        self.message.emit(f"✗ {job.name}: {tr('cancelled by the user')}")
                    else:
                        status, error = "failed", friendly_error(e) or type(e).__name__
                        failed += 1
                        log.exception("Пакетная обработка: ошибка на %s", job.input_path)
                        self.message.emit(f"✗ {job.name}: {error}")
                self.job_finished.emit(job, status, error, done, total)
                self.progress.emit(done, total, job.name)
        log.info("Пакетная обработка: успешно %d, с ошибкой %d, отменено %d", ok, failed, self.cancelled_count)
        self.finishing.set()
        self.completed.emit(ok, failed)
