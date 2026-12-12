"""Deterministic runner/API lifecycle regressions; real subprocesses where relevant."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from docforge import settings
from docforge.api import Api
from docforge.core.batch import BatchRunner, Job


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"DOCFORGE_DATA": str(self.root / "profile")})
        self.env.start()
        settings._CACHE = None
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        self.runners = []
        self.api = Api()

    def tearDown(self):
        self.release.set()
        self.api.shutdown()
        for runner in self.runners:
            runner.cancel()
            runner.join(15)
            self.assertFalse(runner.is_alive())
        settings._CACHE = None
        self.env.stop()
        self.temp.cleanup()

    def runner(self, worker, count=3):
        runner = BatchRunner([Job(str(i), str(self.root / f"{i}.txt")) for i in range(count)], worker)
        self.runners.append(runner)
        return runner

    def source(self):
        p = self.root / "input.md"
        p.write_text("# LIFECYCLE\n", encoding="utf-8")
        return str(p)

    def test_internal_type_error_is_not_retried(self):
        calls = []
        def worker(job, *, on_proc):
            calls.append(job)
            raise TypeError("internal converter failure")
        runner = self.runner(worker, 1)
        result = []
        runner.completed.connect(lambda ok, failed: result.append((ok, failed)))
        runner.start()
        runner.join(5)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result, [(0, 1)])
        self.assertEqual(runner.cancelled_count, 0)

    def test_cancel_stops_pending_jobs_and_waits_for_uninterruptible_worker(self):
        entered, done, calls = threading.Event(), [], []
        def worker(job, *, on_proc):
            calls.append(job)
            entered.set()
            self.release.wait(10)
            Path(job.output_path).write_text("partial output")
        runner = self.runner(worker)
        runner.completed.connect(lambda ok, failed: done.append((ok, failed)))
        runner.start()
        self.assertTrue(entered.wait(5))
        runner.cancel()
        self.assertTrue(runner.is_alive())
        self.assertEqual(done, [])
        self.release.set()
        runner.join(10)
        self.assertEqual(len(calls), 1)
        self.assertEqual(done, [(0, 0)])
        self.assertEqual(runner.cancelled_count, 3)
        self.assertTrue((self.root / "0.txt").exists())

    def test_cancel_before_start_does_not_execute_any_job(self):
        calls = []
        runner = self.runner(lambda job, *, on_proc: calls.append(job))
        runner.cancel()
        runner.start()
        runner.join(5)
        self.assertEqual(calls, [])
        self.assertEqual(runner.cancelled_count, 3)

    def test_completed_jobs_remain_successful_when_later_jobs_cancel(self):
        entered = threading.Event()
        def worker(job, *, on_proc):
            if job.input_path == "1":
                entered.set()
                self.release.wait(10)
        runner = self.runner(worker)
        done = []
        runner.completed.connect(lambda ok, failed: done.append((ok, failed)))
        runner.start()
        self.assertTrue(entered.wait(5))
        runner.cancel()
        self.release.set()
        runner.join(10)
        self.assertEqual(done, [(1, 0)])
        self.assertEqual(runner.cancelled_count, 2)

    def test_process_registered_after_cancel_is_also_reaped(self):
        entered, process = threading.Event(), []
        def worker(job, *, on_proc):
            entered.set()
            self.release.wait(10)
            proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            process.append(proc)
            on_proc(proc)
            proc.wait()
        runner = self.runner(worker, 1)
        runner.start()
        self.assertTrue(entered.wait(5))
        runner.cancel()
        self.release.set()
        runner.join(15)
        self.assertFalse(runner.is_alive())
        self.assertIsNotNone(process[0].poll())
        self.assertEqual(runner.cancelled_count, 1)

    @unittest.skipUnless(os.name == "nt", "Windows process tree")
    def test_cancel_terminates_registered_process_tree(self):
        ready, pids = threading.Event(), self.root / "child.json"
        parent_code = (
            "import subprocess,sys,time,json; from pathlib import Path; "
            "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
            "Path(sys.argv[1]).write_text(json.dumps(child.pid)); time.sleep(60)"
        )
        processes = []
        def worker(job, *, on_proc):
            proc = subprocess.Popen([sys.executable, "-c", parent_code, str(pids)])
            processes.append(proc)
            on_proc(proc)
            ready.set()
            proc.wait()
        runner = self.runner(worker, 1)
        runner.start()
        self.assertTrue(ready.wait(5))
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        # The child writes once, so a valid JSON file is a deterministic ready signal.
        import time
        deadline = time.monotonic() + 5
        child = None
        while time.monotonic() < deadline and child is None:
            try:
                child = json.loads(pids.read_text())
            except (OSError, ValueError):
                time.sleep(0.02)
        self.assertIsNotNone(child)
        handle = kernel.OpenProcess(0x00100000, False, child)
        self.assertTrue(handle)
        try:
            runner.cancel()
            runner.join(15)
            self.assertFalse(runner.is_alive())
            self.assertIsNotNone(processes[0].poll())
            self.assertEqual(kernel.WaitForSingleObject(handle, 5000), 0)
        finally:
            kernel.CloseHandle(handle)

    def test_simultaneous_api_starts_accept_exactly_one_batch(self):
        source, entered = self.source(), threading.Event()
        barrier, responses = threading.Barrier(3), []
        def convert(*args, **kwargs):
            entered.set()
            self.release.wait(10)
        def start():
            barrier.wait(5)
            responses.append(self.api.start_pandoc([source], "html", str(self.root / "out.html"), {}))
        with patch("docforge.core.pandoc.convert", side_effect=convert) as converter:
            threads = [threading.Thread(target=start) for _ in range(2)]
            for thread in threads:
                thread.start()
            barrier.wait(5)
            for thread in threads:
                thread.join(5)
            self.assertTrue(entered.wait(5))
            self.assertCountEqual([r["status"] for r in responses], ["started", "busy"])
            busy = next(r for r in responses if r["status"] == "busy")
            self.assertEqual(busy["batch"]["tab"], "pandoc")
            self.api.cancel_batch()
            self.assertEqual(self.api.get_batch_state()["status"], "cancelling")
            self.release.set()
            self.api._runner.join(10)
            self.assertEqual(converter.call_count, 1)
            self.assertEqual(self.api.get_batch_state()["status"], "idle")

    def test_close_waits_and_blocks_new_batches(self):
        source, entered, destroyed = self.source(), threading.Event(), threading.Event()
        notifications = []
        class Window:
            def evaluate_js(self, code):
                notifications.append(code)
            def destroy(self):
                destroyed.set()
        self.api.set_window(Window())
        def convert(*args, **kwargs):
            entered.set()
            self.release.wait(10)
        with patch("docforge.core.pandoc.convert", side_effect=convert):
            self.api.start_pandoc([source], "html", str(self.root / "out.html"), {})
            self.assertTrue(entered.wait(5))
            self.assertFalse(self.api.on_closing())
            self.assertFalse(destroyed.is_set())
            blocked = self.api.start_images([source], str(self.root / "images"))
            self.assertEqual(blocked["status"], "error")
            self.release.set()
            self.assertTrue(destroyed.wait(10))
        self.assertTrue(self.api.on_closing())
        self.assertFalse(self.api._runner.is_alive())
        self.assertTrue(any('"cancelled": true' in code for code in notifications))

    def test_start_during_terminal_notification_waits_for_previous_runner(self):
        source = self.source()
        notified, second_entered = threading.Event(), threading.Event()
        api, release = self.api, self.release
        class Window:
            def evaluate_js(self, code):
                if 'onCompleted' in code and not notified.is_set():
                    notified.set()
                    release.wait(10)
        api.set_window(Window())
        responses = []
        def second_start():
            second_entered.set()
            responses.append(api.start_pandoc([source], "html", str(self.root / "second.html"), {}))
        with patch("docforge.core.pandoc.convert"):
            api.start_pandoc([source], "html", str(self.root / "first.html"), {})
            self.assertTrue(notified.wait(5))
            thread = threading.Thread(target=second_start)
            thread.start()
            self.assertTrue(second_entered.wait(5))
            self.assertEqual(responses, [])
            release.set()
            thread.join(10)
            self.assertEqual(responses[0]["status"], "started")
            api._runner.join(10)


if __name__ == "__main__":
    unittest.main()
