"""Explicit private installs. A download is not a successful capability check."""
import contextlib
import hashlib
import logging
import os
import shutil
import stat
import subprocess
import threading
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path, PureWindowsPath

from docforge.core import components, ffmpeg, pandoc
from docforge.core.batch import BatchRunner
from docforge.core.paths import component_dir, is_frozen
from docforge.i18n import tr
from docforge.proc import NO_WINDOW

log = logging.getLogger(__name__)

# Fixed release artifacts and publisher hashes; changing either requires review.
FFMPEG_URL = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"
FFMPEG_SHA256 = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
MIKTEX_URL = "https://ctan.math.illinois.edu/systems/win32/miktex/setup/windows-x64/miktexsetup-5.5.0+1763023-x64.zip"
MIKTEX_SHA256 = "0571e90f6d94353089b4f189fd82a532f9fe559a388c7e7f1102b14b3c1ae27d"
MIKTEX_REPOSITORY = "https://ctan.math.illinois.edu/systems/win32/miktex/tm/packages/"
SOURCES = {"chromium": "https://cdn.playwright.dev/", "ffmpeg": FFMPEG_URL,
           "miktex": MIKTEX_URL}


class InstallCancelled(Exception):
    pass


def _no_links(path: Path) -> None:
    for item in (path, *path.parents):
        if item.is_symlink() or item.is_junction():
            raise ValueError(tr("Component folders must not contain links or junctions."))


def _remove_work(path: Path) -> None:
    """Only a tree this worker created, never an existing component root."""
    _no_links(path)
    for item in path.rglob("*"):
        if item.is_symlink() or item.is_junction():
            raise ValueError(tr("Component folders must not contain links or junctions."))
    shutil.rmtree(path)


@contextlib.contextmanager
def _installation_lock():
    # The OS releases this lock after an abrupt exit too; a stale marker cannot
    # prevent retry, and two application copies cannot publish into one profile.
    import msvcrt
    parent = component_dir("chromium").parent
    _no_links(parent)
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / ".install.lock"
    _no_links(path)
    with path.open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError(tr("Another component installation is running.")) from error
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def install_options(details: dict) -> dict:
    options = {}
    for name, source in SOURCES.items():
        item = details.get(name, {})
        root = component_dir(name)
        reason = ""
        if item.get("status") == "ready":
            reason = "This component is already ready."
        elif name == "miktex" and details.get("pandoc", {}).get("status") != "ready":
            reason = "MiKTeX preparation needs Pandoc. Restore the conversion core first."
        elif os.path.lexists(root):
            reason = "The component folder already exists. Its files were preserved. Restore the component manually before retrying."
        options[name] = {"available": not reason and os.name == "nt", "reason": reason,
                         "source": source, "destination": str(root)}
    return options


class SetupWorker(threading.Thread):
    """One selected component, one transaction and an explicit terminal state."""

    def __init__(self, component: str) -> None:
        if component not in SOURCES:
            raise ValueError(tr("Unknown installable component."))
        super().__init__(daemon=False)
        self.component = component
        self._cancel = threading.Event()
        self._process_lock = threading.Lock()
        self._process = None
        self._state_lock = threading.Lock()
        self._state = {"status": "starting", "component": component, "message": "", "error": ""}

    def snapshot(self) -> dict:
        with self._state_lock:
            return dict(self._state)

    def _report(self, status: str, message: str, *, error: str = "") -> None:
        with self._state_lock:
            self._state.update(status=status, message=message, error=error)

    def cancel(self) -> None:
        self._cancel.set()
        with self._process_lock:
            process = self._process
        if process is not None:
            BatchRunner._stop_process(process)

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise InstallCancelled()

    def _download(self, url: str, target: Path, expected_hash: str) -> None:
        self._check_cancel()
        digest = hashlib.sha256()
        received = 0
        last_report = 0
        deadline = time.monotonic() + 900
        request = urllib.request.Request(url, headers={"User-Agent": "DocForge/2.0"})
        with urllib.request.urlopen(request, timeout=10) as response, target.open("xb") as stream:
            if not response.url.startswith("https://"):
                raise RuntimeError(tr("The download redirected to an insecure address."))
            total = int(response.headers.get("Content-Length", 0))
            while True:
                self._check_cancel()
                if time.monotonic() >= deadline:
                    raise TimeoutError(tr("Installation timed out. Retry the installation."))
                # read1 returns available bytes instead of waiting for a full
                # chunk while a slow server keeps the socket timeout alive.
                data = response.read1(256 * 1024)
                if not data:
                    break
                received += len(data)
                if received > 512 * 1024 * 1024:
                    raise RuntimeError(tr("The download exceeds the allowed size."))
                stream.write(data)
                digest.update(data)
                if time.monotonic() - last_report >= 0.5:
                    last_report = time.monotonic()
                    self._report("downloading", tr("Downloaded {received} MB of {total} MB").format(
                        received=received // 1048576, total=total // 1048576 if total else "?"))
            if total and received != total:
                raise RuntimeError(tr("The download was interrupted. Retry the installation."))
        if digest.hexdigest() != expected_hash:
            raise RuntimeError(tr("The downloaded file failed SHA-256 verification. Retry the installation."))

    def _extract(self, archive: Path, target: Path) -> None:
        with zipfile.ZipFile(archive) as source:
            entries = source.infolist()
            if len(entries) > 20000 or sum(item.file_size for item in entries) > 2 * 1024**3:
                raise ValueError(tr("The archive exceeds the allowed size."))
            for item in entries:
                self._check_cancel()
                windows = PureWindowsPath(item.filename)
                if (windows.root or windows.drive or ".." in windows.parts
                        or ":" in item.filename or "\\" in item.filename
                        or stat.S_ISLNK(item.external_attr >> 16)):
                    raise ValueError(tr("The archive contains an unsafe path."))
                source.extract(item, target)

    def _command(self, args: list[str], work: Path, *, environment: dict | None = None,
                 timeout: int = 900) -> None:
        self._check_cancel()
        output = work / ("command-" + uuid.uuid4().hex + ".log")
        with output.open("wb") as stream:
            process = subprocess.Popen(args, cwd=work, env=environment,
                                       stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                                       creationflags=NO_WINDOW)
            with self._process_lock:
                self._process = process
            deadline = time.monotonic() + timeout
            try:
                while process.poll() is None:
                    self._check_cancel()
                    if time.monotonic() >= deadline:
                        raise TimeoutError(tr("Installation timed out. Retry the installation."))
                    self._cancel.wait(0.2)
                self._check_cancel()
                if process.returncode:
                    stream.flush()
                    raise RuntimeError(output.read_text(encoding="utf-8", errors="replace")[-4000:]
                                       or f"Process exited with code {process.returncode}")
            finally:
                if process.poll() is None:
                    BatchRunner._stop_process(process)
                process.wait()
                with self._process_lock:
                    self._process = None

    def _install_chromium(self, work: Path, payload: Path) -> Path:
        from playwright._impl._driver import compute_driver_executable, get_driver_env
        driver, cli = compute_driver_executable()
        if not Path(driver).is_file() or not Path(cli).is_file():
            raise RuntimeError(tr("The bundled Playwright driver is missing. Reinstall DocForge."))
        environment = {**get_driver_env(), "PLAYWRIGHT_BROWSERS_PATH": str(payload),
                       "PLAYWRIGHT_SKIP_BROWSER_GC": "1", "PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT": "10000"}
        self._command([str(driver), str(cli), "install", "--no-shell", "chromium"], work,
                      environment=environment)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as driver_api:
            expected = Path(driver_api.chromium.executable_path)
        revision = next(parent for parent in expected.parents if parent.name.startswith("chromium-"))
        return payload / revision.name / expected.relative_to(revision)

    def _install_ffmpeg(self, work: Path, payload: Path) -> Path:
        archive = work / "ffmpeg.zip"
        self._download(FFMPEG_URL, archive, FFMPEG_SHA256)
        self._extract(archive, work / "ffmpeg")
        binary = next((work / "ffmpeg").glob("*/bin/ffmpeg.exe"))
        shutil.copy2(binary, payload / "ffmpeg.exe")
        shutil.copy2(binary.with_name("ffprobe.exe"), payload / "ffprobe.exe")
        for item in binary.parent.parent.iterdir():
            if item.is_file():
                shutil.copy2(item, payload / item.name)
        return payload / "ffmpeg.exe"

    def _install_miktex(self, work: Path, payload: Path) -> Path:
        archive = work / "miktexsetup.zip"
        self._download(MIKTEX_URL, archive, MIKTEX_SHA256)
        self._extract(archive, work / "setup")
        setup = work / "setup/miktexsetup_standalone.exe"
        args = [str(setup), "--verbose", "--shared=no", "--use-registry=no", "--modify-path=no",
                f"--portable={payload}", f"--local-package-repository={work / 'repository'}",
                f"--remote-package-repository={MIKTEX_REPOSITORY}", "--package-set=basic"]
        environment = {key: value for key, value in os.environ.items() if not key.startswith("MIKTEX_")}
        self._report("downloading", tr("Downloading MiKTeX packages..."))
        self._command([*args, "download"], work, environment=environment)
        self._report("installing", tr("Installing a separate portable MiKTeX..."))
        self._command([*args, "install"], work, environment=environment)
        binary = payload / "texmfs/install/miktex/bin/x64/xelatex.exe"
        _no_links(binary)
        startup = binary.parents[3] / "miktex/config/miktexstartup.ini"
        if not binary.is_file() or "Config=Portable" not in startup.read_text(encoding="utf-8"):
            raise RuntimeError(tr("MiKTeX did not create an isolated portable installation."))
        self._report("installing", tr("Installing the LaTeX packages required by DocForge..."))
        source, target = work / "prepare.md", work / "prepare.pdf"
        source.write_text(components.LATEX_PROBE, encoding="utf-8")
        options = pandoc.PandocOptions(writer="pdf", pdf_engine="latex", highlight="tango", margin="2cm")
        extra, _ = pandoc._build_args(str(target), options, lambda message: None,
                                    pdf_engine_path=str(binary))
        extra.remove("--pdf-engine-opt=--disable-installer")
        # This one explicit installation step may fetch this private template's
        # packages. Normal conversion and the final health check disable it.
        environment["MIKTEX_REPOSITORY"] = MIKTEX_REPOSITORY
        self._command([pandoc.get_pandoc_path(), str(source), "-o", str(target), *extra,
                       "--pdf-engine-opt=--enable-installer"], work, environment=environment)
        return binary

    def run(self) -> None:
        work = None
        created_root = None
        committed = False
        try:
            if os.name != "nt":
                raise RuntimeError("Automatic component installation currently requires Windows")
            with _installation_lock():
                self._check_cancel()
                root = component_dir(self.component).absolute()
                _no_links(root)
                probes = {"ffmpeg": components.probe_ffmpeg, "chromium": components.probe_chromium,
                          "miktex": components.probe_latex}
                if probes[self.component]()["status"] == "ready":
                    self._report("ready", tr("This component is already ready."))
                    return
                if os.path.lexists(root):
                    raise RuntimeError(tr("The component folder already exists. Its files were preserved. Restore the component manually before retrying."))
                work = root.parent / (".install-" + self.component + "-" + uuid.uuid4().hex)
                work.mkdir()
                # MiKTeX writes absolute fontconfig paths during setup. Prepare
                # it at its final location, keeping it unreceipted until checked.
                payload = root if self.component == "miktex" else work / "payload"
                payload.mkdir()
                if payload == root:
                    created_root = root
                self._report("downloading", tr("Downloading the selected component..."))
                install = {"chromium": self._install_chromium, "ffmpeg": self._install_ffmpeg,
                           "miktex": self._install_miktex}[self.component]
                entry = install(work, payload)
                self._check_cancel()
                self._report("checking", tr("Checking the installed component with a real operation..."))
                result = probes[self.component](entry)
                if result["status"] != "ready":
                    raise RuntimeError(result["detail"] or tr("The installed component failed its operation check."))
                self._check_cancel()
                relative_entry = entry.relative_to(payload)
                # Publish a checked payload; never overwrite/adopt an existing folder.
                if payload != root:
                    payload.rename(root)
                    created_root = root
                    result = probes[self.component](root / relative_entry)
                    if result["status"] != "ready":
                        raise RuntimeError(result["detail"] or tr("The installed component failed its operation check."))
                self._check_cancel()
                components.record_install(self.component, root / relative_entry,
                                          version=result["version"], source=SOURCES[self.component])
                committed = True
                if self.component == "ffmpeg":
                    ffmpeg.configure_pydub(str(root / relative_entry))
                self._report("ready", tr("Installation complete. The component is ready."))
        except InstallCancelled:
            self._report("cancelled", tr("Installation cancelled. You can retry."))
        except Exception as error:
            if self._cancel.is_set():
                self._report("cancelled", tr("Installation cancelled. You can retry."))
            else:
                log.exception("Ошибка установки %s", self.component)
                self._report("error", tr("Installation failed. You can retry."), error=str(error))
        finally:
            if created_root is not None and not committed:
                try:
                    _remove_work(created_root)
                except (OSError, ValueError):
                    log.exception("Не удалось удалить незавершённый компонент %s", created_root)
            if work is not None and work.exists():
                try:
                    _remove_work(work)
                except (OSError, ValueError):
                    log.exception("Не удалось удалить временный каталог установки %s", work)


def markitdown_installed() -> bool:
    return components.probe_markitdown()["status"] == "ready"


def pandoc_installed() -> bool:
    return components.probe_pandoc()["status"] == "ready"


def core_ready() -> bool:
    return markitdown_installed() and pandoc_installed() and components.probe_images()["status"] == "ready"
