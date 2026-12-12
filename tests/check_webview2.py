"""Opt-in Windows EXE check on a private desktop; no system mouse/keyboard input.

Run with --exe <fresh DocForge.exe> --artifacts <scratch directory>.
CDP is enabled only in the child environment, never in normal application startup.
"""
import argparse
import ctypes as C
from ctypes import wintypes as W
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
import uuid

from playwright.sync_api import sync_playwright


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_bundle(exe: Path, source: Path) -> dict:
    from docforge import __version__

    internal = exe.parent / "_internal"
    manifest = json.loads((internal / "build-manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != __version__:
        raise RuntimeError("Bundle version differs from the Python package")
    for name, expected in manifest["sources"].items():
        if digest(source / name) != expected:
            raise RuntimeError(f"EXE is stale: {name} differs from the build manifest")
    if digest(internal / "bin" / "pandoc.exe") != manifest["pandoc_sha256"]:
        raise RuntimeError("Bundled Pandoc differs from the build manifest")
    for name in ("python314.dll", "playwright/driver/node.exe", "playwright/driver/package/cli.js"):
        if not (internal / name).is_file():
            raise RuntimeError(f"Missing bundled resource: {name}")
    if not list((internal / "magika" / "models").rglob("model.onnx")):
        raise RuntimeError("Missing Magika model")
    for name in ("index.html", "app.js", "styles.css", "logo.png", "crane.png"):
        if digest(internal / "docforge" / "dist_ui" / name) != digest(source / "docforge" / "dist_ui" / name):
            raise RuntimeError(f"Bundled UI differs from source: {name}")
    return {"source_id": manifest["source_id"], "python": manifest["python"],
            "version": manifest["version"], "exe_sha256": digest(exe)}


class Startup(C.Structure):
    _fields_ = [
        ("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR),
        *[(name, W.DWORD) for name in (
            "dwX", "dwY", "dwXSize", "dwYSize", "dwXCountChars", "dwYCountChars", "dwFillAttribute", "dwFlags",
        )],
        ("wShowWindow", W.WORD), ("cbReserved2", W.WORD), ("lpReserved2", C.POINTER(W.BYTE)),
        ("hStdInput", W.HANDLE), ("hStdOutput", W.HANDLE), ("hStdError", W.HANDLE),
    ]


class ProcessInfo(C.Structure):
    _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]


class JobAccounting(C.Structure):
    _fields_ = [
        *[(name, C.c_int64) for name in ("user_time", "kernel_time", "period_user", "period_kernel")],
        *[(name, W.DWORD) for name in ("faults", "total", "active", "terminated")],
    ]


class DesktopApp:
    """Keep test descendants in a Windows job so cleanup cannot target another copy."""

    def __init__(self, exe: Path, fixture: Path, run: Path, port: int | None,
                 latex_bin: Path | None = None, extra_environment: dict | None = None,
                 arguments: list[str] | None = None, close_timeout_ms: int = 10000):
        self.exe = exe
        self.close_timeout_ms = close_timeout_ms
        self.user = C.WinDLL("user32", use_last_error=True)
        self.kernel = C.WinDLL("kernel32", use_last_error=True)
        self.callback_type = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        signatures = [
            (self.user, "CreateDesktopW", [W.LPCWSTR, W.LPCWSTR, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p], W.HANDLE),
            (self.user, "CloseDesktop", [W.HANDLE], W.BOOL),
            (self.user, "OpenInputDesktop", [W.DWORD, W.BOOL, W.DWORD], W.HANDLE),
            (self.user, "GetUserObjectInformationW", [W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.POINTER(W.DWORD)], W.BOOL),
            (self.user, "EnumDesktopWindows", [W.HANDLE, self.callback_type, W.LPARAM], W.BOOL),
            (self.user, "GetWindowThreadProcessId", [W.HWND, C.POINTER(W.DWORD)], W.DWORD),
            (self.user, "GetWindowTextW", [W.HWND, W.LPWSTR, C.c_int], C.c_int),
            (self.user, "GetClassNameW", [W.HWND, W.LPWSTR, C.c_int], C.c_int),
            (self.user, "PostMessageW", [W.HWND, W.UINT, W.WPARAM, W.LPARAM], W.BOOL),
            (self.kernel, "CreateJobObjectW", [C.c_void_p, W.LPCWSTR], W.HANDLE),
            (self.kernel, "AssignProcessToJobObject", [W.HANDLE, W.HANDLE], W.BOOL),
            (self.kernel, "TerminateJobObject", [W.HANDLE, W.UINT], W.BOOL),
            (self.kernel, "QueryInformationJobObject", [W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.c_void_p], W.BOOL),
            (self.kernel, "TerminateProcess", [W.HANDLE, W.UINT], W.BOOL),
            (self.kernel, "CloseHandle", [W.HANDLE], W.BOOL),
            (self.kernel, "ResumeThread", [W.HANDLE], W.DWORD),
            (self.kernel, "WaitForSingleObject", [W.HANDLE, W.DWORD], W.DWORD),
            (self.kernel, "GetExitCodeProcess", [W.HANDLE, C.POINTER(W.DWORD)], W.BOOL),
            (self.kernel, "CreateProcessW", [W.LPCWSTR, W.LPWSTR, C.c_void_p, C.c_void_p, W.BOOL, W.DWORD,
                                           C.c_void_p, W.LPCWSTR, C.POINTER(Startup), C.POINTER(ProcessInfo)], W.BOOL),
        ]
        for library, name, args, result in signatures:
            method = getattr(library, name)
            method.argtypes, method.restype = args, result
        self.desktop = self.job = None
        self.process = ProcessInfo()
        self.closed_gracefully = False
        self.exit_code = None
        self.cleanup_complete = False
        self.remaining_converters = []
        self.close_failure_state = {}
        self.before = self.input_desktop()
        env = dict(os.environ)
        for name in ("PYTHONHOME", "PYTHONPATH", "PYPANDOC_PANDOC", "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"):
            env.pop(name, None)
        env.update(
            APPDATA=str(run / "roaming"), LOCALAPPDATA=str(run / "local"),
            DOCFORGE_DATA=str(run / "data"), WEBVIEW2_USER_DATA_FOLDER=str(run / "webview-profile"),
            PLAYWRIGHT_BROWSERS_PATH=str(run / "browsers"), TEMP=str(run / "temp"), TMP=str(run / "temp"),
            PATH=str(Path(os.environ["SystemRoot"]) / "System32"),
        )
        if latex_bin is not None:
            env.update(MIKTEX_USERCONFIG=str(run / "miktex/config"),
                       MIKTEX_USERDATA=str(run / "miktex/data"),
                       MIKTEX_USERINSTALL=str(latex_bin.parents[2]),
                       PATH=env["PATH"] + os.pathsep + str(latex_bin))
        if extra_environment:
            env.update(extra_environment)
        (run / "data").mkdir(exist_ok=True)
        (run / "temp").mkdir(exist_ok=True)
        settings = run / "data" / "settings.json"
        if not settings.exists():
            settings.write_text('{"ui/theme": "dark"}', encoding="utf-8")
        if port is not None:
            env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
                f"--remote-debugging-port={port} --remote-debugging-address=127.0.0.1"
            )
        self.environment = env
        self.run = run
        try:
            self.desktop = self.user.CreateDesktopW("DocForgeTest_" + uuid.uuid4().hex, None, None, 0, 0x01FF, None)
            self.job = self.kernel.CreateJobObjectW(None, None)
            if not self.desktop or not self.job:
                raise C.WinError(C.get_last_error())
            startup = Startup(cb=C.sizeof(Startup), lpDesktop=self.desktop_name(), dwFlags=1, wShowWindow=0)
            env_block = C.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in sorted(env.items())) + "\0\0")
            command = C.create_unicode_buffer(subprocess.list2cmdline(
                [str(exe), *(arguments if arguments is not None else [str(fixture)])]))
            if not self.kernel.CreateProcessW(str(exe), command, None, None, False, 0x08000404,
                                              C.cast(env_block, C.c_void_p), str(run), C.byref(startup), C.byref(self.process)):
                raise C.WinError(C.get_last_error())
            if not self.kernel.AssignProcessToJobObject(self.job, self.process.hProcess):
                raise C.WinError(C.get_last_error())
            if self.kernel.ResumeThread(self.process.hThread) == 0xFFFFFFFF:
                raise C.WinError(C.get_last_error())
        except BaseException:
            self.close()
            raise

    def _object_name(self, handle) -> str:
        buffer, needed = C.create_unicode_buffer(256), W.DWORD()
        if not self.user.GetUserObjectInformationW(handle, 2, buffer, C.sizeof(buffer), C.byref(needed)):
            raise C.WinError(C.get_last_error())
        return buffer.value

    def secondary_launch(self, paths: list[Path]) -> int:
        """Launch the same EXE on this private desktop with exactly the same profile."""
        startup = Startup(cb=C.sizeof(Startup), lpDesktop=self.desktop_name(), dwFlags=1, wShowWindow=0)
        block = C.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in sorted(self.environment.items())) + "\0\0")
        command = C.create_unicode_buffer(subprocess.list2cmdline([str(self.exe), *map(str, paths)]))
        process = ProcessInfo()
        if not self.kernel.CreateProcessW(str(self.exe), command, None, None, False, 0x08000404,
                                          C.cast(block, C.c_void_p), str(self.run), C.byref(startup), C.byref(process)):
            raise C.WinError(C.get_last_error())
        try:
            if not self.kernel.AssignProcessToJobObject(self.job, process.hProcess):
                raise C.WinError(C.get_last_error())
            self.kernel.ResumeThread(process.hThread)
            if self.kernel.WaitForSingleObject(process.hProcess, 15000) != 0:
                raise RuntimeError("Second launch did not exit after forwarding files")
            code = W.DWORD()
            self.kernel.GetExitCodeProcess(process.hProcess, C.byref(code))
            return code.value
        finally:
            if self.kernel.WaitForSingleObject(process.hProcess, 0) != 0:
                self.kernel.TerminateProcess(process.hProcess, 1)
            self.kernel.CloseHandle(process.hThread)
            self.kernel.CloseHandle(process.hProcess)

    def desktop_name(self) -> str:
        return self._object_name(self.desktop)

    def input_desktop(self) -> str:
        handle = self.user.OpenInputDesktop(0, False, 1)
        if not handle:
            raise C.WinError(C.get_last_error())
        try:
            return self._object_name(handle)
        finally:
            self.user.CloseDesktop(handle)

    def process_commands(self) -> list[dict]:
        buffer = C.create_string_buffer(8 + 256 * C.sizeof(C.c_size_t))
        if not self.kernel.QueryInformationJobObject(self.job, 3, buffer, C.sizeof(buffer), None):
            raise C.WinError(C.get_last_error())
        count = W.DWORD.from_buffer(buffer, 4).value
        if not count:
            return []
        pids = (C.c_size_t * count).from_buffer(buffer, 8)
        condition = " OR ".join(f"ProcessId = {pid}" for pid in pids)
        command = (
            "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); "
            f"Get-CimInstance Win32_Process -Filter '{condition}' | "
            "Select-Object Name,CommandLine | ConvertTo-Json -Compress"
        )
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        payload = subprocess.check_output(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
            creationflags=0x08000000, timeout=20,
        ).decode("utf-8-sig").strip()
        # Processes may exit between the job snapshot and the CIM query.
        data = json.loads(payload) if payload else []
        return data if isinstance(data, list) else [data] if data else []

    def close(self) -> None:
        failure = None
        try:
            if self.process.hProcess:
                windows = []
                @self.callback_type
                def close_own_window(hwnd, _):
                    pid = W.DWORD()
                    self.user.GetWindowThreadProcessId(hwnd, C.byref(pid))
                    if pid.value == self.process.pid:
                        title, class_name = C.create_unicode_buffer(512), C.create_unicode_buffer(256)
                        self.user.GetWindowTextW(hwnd, title, len(title))
                        self.user.GetClassNameW(hwnd, class_name, len(class_name))
                        windows.append({"title": title.value, "class": class_name.value})
                        if title.value == "DocForge":
                            # A user's Close targets the main form. DirectUI/WebView2
                            # helper windows must be torn down by their own framework.
                            self.user.PostMessageW(hwnd, 0x0010, 0, 0)
                    return True
                self.user.EnumDesktopWindows(self.desktop, close_own_window, 0)
                (self.run / ("close-windows-" + uuid.uuid4().hex[:8] + ".json")).write_text(json.dumps(windows, indent=2))
                self.closed_gracefully = self.kernel.WaitForSingleObject(self.process.hProcess, self.close_timeout_ms) == 0
                if not self.closed_gracefully:
                    self.close_failure_state["processes"] = self.process_commands()
                if self.closed_gracefully:
                    code = W.DWORD()
                    if not self.kernel.GetExitCodeProcess(self.process.hProcess, C.byref(code)):
                        raise C.WinError(C.get_last_error())
                    self.exit_code = code.value
                    self.remaining_converters = [row for row in self.process_commands()
                        if row["Name"].lower() in {"pandoc.exe", "pdflatex.exe", "xelatex.exe", "lualatex.exe",
                                                  "chrome.exe", "headless_shell.exe", "node.exe", "ffmpeg.exe",
                                                  "ffprobe.exe", "miktexsetup_standalone.exe", "mpm.exe", "initexmf.exe"}]
        except Exception as error:
            failure = error
        if self.job:
            self.kernel.TerminateJobObject(self.job, 1)
        if self.process.hProcess:
            if self.kernel.WaitForSingleObject(self.process.hProcess, 1000) != 0:
                self.kernel.TerminateProcess(self.process.hProcess, 1)
            self.kernel.WaitForSingleObject(self.process.hProcess, 5000)
            self.kernel.CloseHandle(self.process.hThread)
            self.kernel.CloseHandle(self.process.hProcess)
            self.process = ProcessInfo()
        if self.job:
            def empty_job():
                info = JobAccounting()
                if not self.kernel.QueryInformationJobObject(self.job, 1, C.byref(info), C.sizeof(info), None):
                    raise C.WinError(C.get_last_error())
                return info.active == 0
            self.cleanup_complete = bool(wait_until(empty_job, timeout=10))
            self.kernel.CloseHandle(self.job)
            self.job = None
        if self.desktop:
            self.user.CloseDesktop(self.desktop)
            self.desktop = None
        if failure is not None:
            raise failure


def wait_until(predicate, timeout: float = 45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.2)
    raise TimeoutError("Timed out waiting for test condition")


def cdp_ready(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=0.5) as response:
            return bool(json.load(response).get("webSocketDebuggerUrl"))
    except OSError:
        return False


def conversion_baseline(page, run: Path, fixture: Path) -> dict:
    """Observe actual completion events without replacing the Python API."""
    import pymupdf

    pdf = run / "картинка.pdf"
    with pymupdf.open() as document:
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20))
        pixmap.clear_with(128)
        document.new_page().insert_image(pymupdf.Rect(10, 10, 100, 100), stream=pixmap.tobytes("png"))
        document.save(pdf)
    page.evaluate("""() => {
        const original = window.docforge.onCompleted;
        window.docforge.onCompleted = data => {
            window.__checkCompleted = data;
            return original(data);
        };
    }""")
    cases = [
        ("pandoc", "a => window.pywebview.api.start_pandoc([a[0]], 'html', a[1], {}, 'ask')",
         fixture, run / "pandoc.html"),
        ("markitdown", "a => window.pywebview.api.start_markitdown([a[0]], a[1], false, 'ask')",
         fixture, run / "markitdown.md"),
        ("images", "a => window.pywebview.api.start_images([a[0]], a[1], 'ask')", pdf, run / "images"),
    ]
    results = {}
    for name, call, source, target in cases:
        try:
            page.evaluate("() => { window.__checkCompleted = null; }")
            response = page.evaluate(call, [str(source), str(target)])
            if response["status"] != "started":
                raise RuntimeError(f"Conversion did not start: {response}")
            page.wait_for_function("() => window.__checkCompleted !== null", timeout=30000)
            completed = page.evaluate("() => window.__checkCompleted")
            actual = Path(completed["result_path"])
            if name == "images":
                content_ok = actual.is_dir() and any(actual.glob("*.png"))
            else:
                content_ok = actual.is_file() and "Проверка WebView2" in actual.read_text(encoding="utf-8")
            results[name] = {"success": completed["ok"] == 1 and completed["failed"] == 0 and content_ok,
                             "completion": completed, "content_checked": content_ok}
        except Exception as error:
            results[name] = {"success": False, "error": str(error)}
    return results


def probe(port: int, run: Path, fixture: Path, expected_theme: str | None,
          batch_paths: bool = False, lifecycle: bool = False, app=None,
          pdf_options: bool = False, browser_cache: Path | None = None,
          latex_bin: Path | None = None, interface: bool = False, open_docx: bool = False) -> dict:
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        page = next(p for ctx in browser.contexts for p in ctx.pages if "index.html" in p.url)
        page.set_default_timeout(15000)
        errors = []
        page.on("console", lambda msg: errors.append({"type": msg.type, "text": msg.text}))
        page.on("pageerror", lambda error: errors.append({"type": "pageerror", "text": str(error)}))
        page.wait_for_function("() => !!window.pywebview?.api?.get_initial_state")
        try:
            page.wait_for_function("() => document.querySelector('#panFormatSelect').options.length > 5", timeout=45000)
        except Exception:
            page.screenshot(path=str(run / "initialization-error.png"))
            (run / "browser-errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
            raise
        state = page.evaluate("() => window.pywebview.api.get_initial_state()")
        if not Path(state["log_file"]).resolve().is_relative_to(run.resolve()):
            raise RuntimeError("Refusing settings changes: application data is not isolated")
        from docforge import __version__
        if state["version"] != __version__ or page.locator("#appVersion").inner_text() != f"v{__version__}":
            raise RuntimeError("API or displayed version differs from the Python package")
        page.wait_for_function("path => document.querySelector('#panInputs .source-info')?.title === path",
                               arg=str(fixture))
        page.locator('.nav-tab[data-tab="pandoc"]').click()
        page.locator("#pane-pandoc.active").wait_for()
        page.locator("#panSettingsToggle").click()
        page.wait_for_function("() => document.querySelector('#panSettingsCard').classList.contains('open')")
        first_session = expected_theme is None
        if expected_theme is not None:
            if state["settings"]["ui/theme"] != expected_theme:
                raise RuntimeError("Theme was not preserved across EXE restart")
            page.wait_for_function("t => document.documentElement.dataset.theme === t", arg=expected_theme)
        else:
            old_theme = state["settings"]["ui/theme"]
            expected_theme = "light" if old_theme == "dark" else "dark"
            page.locator(f'[data-set-theme="{expected_theme}"]').click()
            page.wait_for_function("t => document.documentElement.dataset.theme === t", arg=expected_theme)
            wait_until(lambda: json.loads((run / "data" / "settings.json").read_text(encoding="utf-8"))["ui/theme"] == expected_theme)
        page.screenshot(path=str(run / ("first.png" if first_session else "restart.png")))
        result = {"theme": expected_theme, "browser": browser.version, "log_file": state["log_file"], "components": state["components"]}
        if first_session:
            result["conversion_baseline"] = conversion_baseline(page, run, fixture)
            for name, check in result["conversion_baseline"].items():
                if not check["success"]:
                    raise RuntimeError(f"{name} conversion failed: {check}")
            if batch_paths:
                from webview2_batch_paths import check_batch_paths
                result["batch_paths"] = check_batch_paths(page, run)
            if pdf_options:
                from webview2_pdf_options import check_pdf_options
                result["pdf_options"] = check_pdf_options(page, run, app, browser_cache)
            if interface:
                from webview2_interface import check_interface
                result["interface"] = check_interface(page, run, app, restart=False, open_docx=open_docx)
            if lifecycle:
                from webview2_batch_lifecycle import check_lifecycle
                saved_language = page.locator("#langBtn").inner_text().lower()
                if saved_language != "en":
                    page.locator("#langBtn").click()
                    page.locator('[data-lang="en"]').click()
                    page.wait_for_function("() => document.documentElement.lang === 'en'")
                result["lifecycle"] = check_lifecycle(page, run, app)
                if saved_language != "en":
                    page.locator("#langBtn").click()
                    page.locator(f'[data-lang="{saved_language}"]').click()
                    page.wait_for_function("l => document.documentElement.lang === l", arg=saved_language)
        if not first_session and interface:
            from webview2_interface import check_interface
            result["interface_restart"] = check_interface(page, run, app, restart=True)
        if not first_session and pdf_options and latex_bin is not None:
            from webview2_pdf_options import check_latex_options
            result["latex_options"] = check_latex_options(page, run)
        if not first_session and interface:
            page.locator("#btnComponents").click()
            page.wait_for_function("() => document.querySelector('#btnCheckComponents').disabled")
            result["close_during_component_check"] = True
        return result


def snapshot_working_profile() -> dict:
    base = Path(os.environ["APPDATA"]) / "DocForge"
    files = [base / "settings.json", *base.glob("instance_*.port"), *(base / "logs").glob("*")]
    return {str(p): digest(p) for p in files if p.is_file()}


def snapshot_windows_integration() -> dict:
    import winreg
    from docforge.api import MENU_EXTS
    from docforge.core.winintegration import _SHELL_KEY, VERB
    result = {}
    for ext in MENU_EXTS:
        root = _SHELL_KEY.format(ext=ext, verb=VERB)
        for name in (root, root + r"\command"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, name) as key:
                    result[name] = [winreg.EnumValue(key, index) for index in range(winreg.QueryInfoKey(key)[1])]
            except FileNotFoundError:
                pass
    return result


def snapshot_miktex_config(latex_bin: Path | None) -> dict:
    if latex_bin is None:
        return {}
    roots = [Path(os.environ["APPDATA"]) / "MiKTeX",
             Path(os.environ["LOCALAPPDATA"]) / "MiKTeX", latex_bin.parents[2] / "miktex/config",
             Path(os.environ["LOCALAPPDATA"]) / "Programs/MiKTeX/miktex/config"]
    return {str(p): digest(p) for root in roots for p in root.rglob("*.ini") if p.is_file()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--batch-paths", action="store_true", help="Also run the B02 user flows")
    parser.add_argument("--lifecycle", action="store_true", help="Also run the B03 user flows and close during work")
    parser.add_argument("--pdf-options", action="store_true", help="Also run the B04 PDF/option user flows")
    parser.add_argument("--interface", action="store_true", help="Also run B05 native dialogs, file handoff and persistence")
    parser.add_argument("--open-docx", action="store_true", help="Explicit opt-in: open the generated DOCX in the system Word association")
    parser.add_argument("--browser-cache", type=Path, help="Approved test Chromium cache to restore after a missing-engine test")
    parser.add_argument("--latex-bin", type=Path, help="Existing MiKTeX bin for isolated LaTeX checks on the second launch")
    args = parser.parse_args()
    if args.pdf_options and (args.browser_cache is None or not args.browser_cache.is_dir()):
        parser.error("--pdf-options requires an existing --browser-cache")
    if args.latex_bin is not None and not (args.latex_bin / "xelatex.exe").is_file():
        parser.error("--latex-bin must contain an existing xelatex.exe")
    if sys.platform != "win32":
        parser.error("This check requires Windows and installed WebView2 Runtime")
    run = args.artifacts.resolve() / ("webview2-" + uuid.uuid4().hex[:8])
    run.mkdir(parents=True)
    fixture = run / "входной файл.md"
    fixture.write_text("# Проверка WebView2\n\nРеальный Python-мост.\n", encoding="utf-8")
    report = {"success": False, "run_dir": str(run), "sessions": []}
    working_before = snapshot_working_profile()
    integration_before = snapshot_windows_integration()
    miktex_before = snapshot_miktex_config(args.latex_bin)
    try:
        report["build"] = verify_bundle(args.exe.resolve(), Path(__file__).resolve().parents[1])
        theme = None
        for _ in range(2):
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            app = DesktopApp(args.exe.resolve(), fixture, run, port,
                             args.latex_bin if theme is not None else None)
            try:
                wait_until(lambda: cdp_ready(port))
                session = probe(port, run, fixture, theme, args.batch_paths, args.lifecycle, app,
                                args.pdf_options, args.browser_cache, args.latex_bin, args.interface, args.open_docx)
                theme = session["theme"]
            finally:
                app.close()
            session.update(graceful_close=app.closed_gracefully, desktop_unchanged=app.input_desktop() == app.before,
                           all_test_processes_exited=app.cleanup_complete, exit_code=app.exit_code)
            wait_until(lambda: not cdp_ready(port), timeout=10)
            session["cdp_closed"] = True
            session["remaining_converters_before_test_cleanup"] = app.remaining_converters
            if app.remaining_converters:
                raise RuntimeError("Application left converter processes after normal close")
            if "lifecycle" in session:
                log_text = (run / "data/logs/docforge.log").read_text(encoding="utf-8")
                if not any("отменено" in line and not line.endswith("отменено 0")
                           for line in log_text.splitlines()[-10:]):
                    raise RuntimeError("Close during work did not record batch cancellation")
            if not session["graceful_close"] or not session["desktop_unchanged"] or app.exit_code != 0:
                raise RuntimeError("Application close or desktop isolation check failed")
            report["sessions"].append(session)
        normal = run / "normal"
        normal.mkdir()
        app = DesktopApp(args.exe.resolve(), fixture, normal, None)
        try:
            log_file = normal / "data" / "logs" / "docforge.log"
            wait_until(lambda: log_file.exists() and "Окно инициализировано" in log_file.read_text(encoding="utf-8"))
            webviews = wait_until(lambda: [
                row for row in app.process_commands() if row["Name"].lower() == "msedgewebview2.exe"
            ])
            report["normal_launch"] = {
                "webview2_started": bool(webviews),
                "no_debugging_port_argument": bool(webviews) and all(
                    "--remote-debugging-port" not in (row["CommandLine"] or "") for row in webviews
                ),
            }
        finally:
            app.close()
        report["normal_launch"].update(graceful_close=app.closed_gracefully,
            all_test_processes_exited=app.cleanup_complete, desktop_unchanged=app.input_desktop() == app.before)
        if not all(report["normal_launch"].values()):
            raise RuntimeError("Normal startup check failed")
        report["normal_launch"]["exit_code"] = app.exit_code
        if app.exit_code != 0:
            raise RuntimeError("Normal startup returned a nonzero exit code")
        owner_file = args.exe.resolve().parent / ".docforge-owner.json"
        owner = json.loads(owner_file.read_text(encoding="utf-8-sig"))
        for folder in (run, normal):
            if str(folder / "data") not in owner["profiles"]:
                raise RuntimeError("Portable cleanup profile was not registered")
            log_text = (folder / "data/logs/docforge.log").read_text(encoding="utf-8")
            for message in ("Cannot register cleanup ownership", "ObjectDisposedException",
                            "Timed out waiting for the UI", "Could not finish pending UI requests"):
                if message in log_text:
                    raise RuntimeError(f"Startup or close failure in {folder}: {message}")
        report["portable_profiles_registered"] = True
        report["success"] = True
    except Exception:
        report["error"] = traceback.format_exc()
    finally:
        report["miktex_ini_unchanged"] = miktex_before == snapshot_miktex_config(args.latex_bin)
        report["miktex_ini_files_checked"] = len(miktex_before)
        report["working_profile_unchanged"] = working_before == snapshot_working_profile()
        report["windows_integration_unchanged"] = integration_before == snapshot_windows_integration()
        report["windows_integration_keys_checked"] = len(integration_before)
        report["success"] = report["success"] and report["working_profile_unchanged"] and report["miktex_ini_unchanged"] and report["windows_integration_unchanged"]
        (run / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
