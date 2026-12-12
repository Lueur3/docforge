"""Live capability checks and narrowly scoped component provenance.

Detection never adopts existing files. Only an explicit completed private install
may write a receipt; uninstall must additionally validate its entire removal tree.
"""
import hashlib
import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import uuid
import wave
from importlib import metadata
from pathlib import Path

from docforge.core import chromium, ffmpeg, latex, pandoc
from docforge.core.batch import BatchRunner
from docforge.core.paths import app_dir, component_dir, is_frozen, user_data_dir
from docforge.proc import NO_WINDOW

log = logging.getLogger(__name__)
RECEIPT = "docforge-install.json"
LATEX_PROBE = ("# DocForge\n\nКириллица\n\n$x^2 + 1$\n\n"
               "| Probe | Value |\n|---|---|\n| DocForge | 42 |\n\n"
               "```python\nprint(42)\n```\n")


def _hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _private_entry(name: str, path: Path) -> Path:
    root = component_dir(name).absolute()
    entry = path.absolute()
    if not entry.is_file() or not entry.is_relative_to(root):
        raise ValueError("Component entry must be a file inside its private root")
    # resolve() alone would hide junctions and let a receipt claim external files.
    for item in (entry, *entry.parents):
        if item.is_symlink() or item.is_junction():
            raise ValueError("Component paths cannot contain links or junctions")
    if entry.resolve() != entry or root.resolve() != root:
        raise ValueError("Component paths must be canonical")
    return root


def record_install(name: str, path: Path, *, version: str, source: str) -> dict:
    """Called after a successful private install, never by discovery."""
    root = _private_entry(name, path)
    if not version or not source.startswith("https://"):
        raise ValueError("A version and HTTPS source are required")
    files = {}
    for directory, folders, names in os.walk(root, followlinks=False):
        for name_part in folders + names:
            item = Path(directory) / name_part
            if item.is_symlink() or item.is_junction():
                raise ValueError("Component payload cannot contain links or junctions")
        for filename in names:
            item = Path(directory) / filename
            if item.name not in {RECEIPT, RECEIPT + ".tmp"}:
                files[str(item.relative_to(root))] = _hash(item)
    receipt = {"schema": 1, "files": files, "component": name, "owner": "DocForge",
               "install_id": uuid.uuid4().hex, "root": str(root),
               "application": str(app_dir().resolve()),
               "entry": str(path.absolute().relative_to(root)),
               "version": version, "source": source, "sha256": _hash(path)}
    temporary = root / (RECEIPT + ".tmp")
    temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(root / RECEIPT)
    return receipt


def ownership(name: str, path: Path) -> dict:
    """Return provenance, conservatively rejecting missing or stale receipts."""
    path = path.absolute()
    if name in {"pandoc", "chromium", "ffmpeg", "miktex"}:
        root = component_dir(name).absolute()
        if path.is_relative_to(root):
            try:
                _private_entry(name, path)
                marker = root / RECEIPT
                if marker.is_symlink() or marker.is_junction():
                    raise ValueError("Component receipt cannot be a link")
                receipt = json.loads(marker.read_text(encoding="utf-8"))
                if not isinstance(receipt, dict) or any((
                    receipt.get("schema") != 1, receipt.get("component") != name,
                    receipt.get("owner") != "DocForge", receipt.get("root") != str(root),
                    receipt.get("application") != str(app_dir().resolve()),
                    receipt.get("entry") != str(path.relative_to(root)),
                    receipt.get("sha256") != _hash(path),
                    not isinstance(receipt.get("version"), str), not receipt.get("version"),
                    not isinstance(receipt.get("source"), str),
                    not str(receipt.get("source", "")).startswith("https://"),
                    not isinstance(receipt.get("install_id"), str),
                    len(str(receipt.get("install_id", ""))) != 32,
                )):
                    raise ValueError("Invalid or stale component receipt")
                return {"ownership": "managed", "source": receipt["source"],
                        "receipt": str(root / RECEIPT), "install_id": receipt["install_id"],
                        "application": receipt["application"]}
            except (OSError, ValueError, TypeError):
                return {"ownership": "unknown", "source": "Unverified private directory"}
    bundle = Path(getattr(sys, "_MEIPASS", app_dir() / "_internal")).absolute()
    if is_frozen() and path.is_relative_to(bundle):
        return {"ownership": "bundled", "source": "Application bundle"}
    if (name == "pandoc" and os.getenv("PYPANDOC_PANDOC")) or name == "chromium":
        return {"ownership": "unknown", "source": "External path or shared browser cache"}
    if name in {"markitdown", "pymupdf"}:
        return {"ownership": "system", "source": "Existing installation / Python environment"}
    if path.is_relative_to(app_dir().absolute()):
        return {"ownership": "unknown", "source": "Legacy application directory"}
    return {"ownership": "system", "source": "Existing installation / Python environment"}


def _result(name: str, path: Path | None, status: str, *, version="", detail="") -> dict:
    origin = ownership(name, path) if path else {"ownership": "unknown", "source": ""}
    return {"id": name, "status": status, "path": str(path) if path else "",
            "version": version, "detail": detail, **origin}


def _run(args: list[str], *, data: bytes | None = None, cwd: Path | None = None,
         timeout=30) -> bytes:
    with subprocess.Popen(args, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          cwd=cwd, creationflags=NO_WINDOW) as process:
        try:
            stdout, stderr = process.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            BatchRunner._stop_process(process)
            process.communicate()
            raise
        if process.returncode:
            raise RuntimeError(stderr.decode("utf-8", errors="replace")[-4000:]
                               or f"Process exited with code {process.returncode}")
        return stdout


def _version(distribution: str) -> str:
    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        # Frozen metadata is not guaranteed to be collected for every package.
        manifest = Path(getattr(sys, "_MEIPASS", app_dir() / "_internal")) / "build-manifest.json"
        try:
            packages = json.loads(manifest.read_text(encoding="utf-8"))["packages"]
            return next(value for name, value in packages.items()
                        if name.lower().replace("_", "-") == distribution.lower().replace("_", "-"))
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            return ""


def probe_pandoc() -> dict:
    path = None
    version = ""
    try:
        path = Path(pandoc.get_pandoc_path())
        if not path.is_file():
            return _result("pandoc", path, "missing", detail="Pandoc binary not found")
        version = _run([str(path), "--version"]).decode().splitlines()[0]
        output = _run([str(path), "-f", "markdown", "-t", "html"], data=b"# DocForge probe\n")
        if b"<h1" not in output or b"DocForge probe" not in output:
            raise RuntimeError("Pandoc did not produce HTML")
        return _result("pandoc", path, "ready", version=version)
    except Exception as error:
        return _result("pandoc", path, "broken" if path else "missing", version=version, detail=str(error))


def probe_markitdown() -> dict:
    path = None
    try:
        import markitdown
        path = Path(markitdown.__file__)
        converter = markitdown.MarkItDown()  # Loads the model and its ONNX runtime.
        result = converter.convert_stream(io.BytesIO(b"<h1>DocForge probe</h1>"),
                                          stream_info=markitdown.StreamInfo(extension=".html", charset="utf-8"))
        if "DocForge probe" not in result.text_content:
            raise RuntimeError("MarkItDown did not convert HTML")
        return _result("markitdown", path, "ready", version=_version("markitdown"))
    except Exception as error:
        return _result("markitdown", path, "missing" if isinstance(error, ModuleNotFoundError)
                       and error.name == "markitdown" else "broken", detail=str(error))


def probe_images() -> dict:
    path = None
    try:
        import pymupdf
        path = Path(pymupdf.__file__)
        with pymupdf.open() as document:
            page = document.new_page()
            image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 2, 2))
            image.clear_with(128)
            page.insert_image(pymupdf.Rect(0, 0, 20, 20), pixmap=image)
            with pymupdf.open(stream=document.tobytes(), filetype="pdf") as reopened:
                xref = reopened[0].get_images()[0][0]
                if not reopened.extract_image(xref)["image"]:
                    raise RuntimeError("Cannot extract an embedded PDF image")
        return _result("pymupdf", path, "ready", version=_version("PyMuPDF"))
    except Exception as error:
        return _result("pymupdf", path, "missing" if isinstance(error, ModuleNotFoundError)
                       and error.name == "pymupdf" else "broken", detail=str(error))


def probe_ffmpeg(path: Path | None = None) -> dict:
    explicit = path is not None
    try:
        found = str(path) if path else ffmpeg.find_ffmpeg()
        if not found:
            return _result("ffmpeg", None, "missing")
        path = Path(found)
        version = _run([str(path), "-version"]).decode().splitlines()[0]
        wav = io.BytesIO()
        with wave.open(wav, "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            stream.writeframes(b"\0" * 1600)
        audio = _run([str(path), "-v", "error", "-f", "wav", "-i", "pipe:0",
                      "-f", "wav", "pipe:1"], data=wav.getvalue())
        if not audio.startswith(b"RIFF") or len(audio) <= 44:
            raise RuntimeError("ffmpeg did not decode audio")
        if not explicit:
            ffmpeg.configure_pydub(str(path))
        return _result("ffmpeg", path, "ready", version=version)
    except Exception as error:
        return _result("ffmpeg", path, "broken", detail=str(error))


def probe_chromium(path: Path | None = None) -> dict:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as driver:
            path = path or chromium.executable_path(driver.chromium)
            if not path.is_file():
                return _result("chromium", path, "missing", detail="Compatible Playwright browser revision not found")
            browser = chromium.launch(driver.chromium, executable=path)
            try:
                page = browser.new_page()
                page.set_content("<h1>DocForge probe</h1>")
                if not page.pdf().startswith(b"%PDF-"):
                    raise RuntimeError("Chromium did not print PDF")
                version = f"{browser.version} (Playwright {_version('playwright')})"
            finally:
                browser.close()
        return _result("chromium", path, "ready", version=version)
    except Exception as error:
        return _result("chromium", path, "broken", detail=str(error))


def probe_latex(path: Path | None = None) -> dict:
    version = ""
    try:
        found = str(path) if path else latex.find_pdf_engine()
        if not found:
            return _result("miktex", None, "missing")
        path = Path(found)
        version = _run([str(path), "--version"]).decode(errors="replace").splitlines()[0]
        # Exercise Pandoc's real template, including Unicode and highlighting.
        # A --version success alone would hide missing .sty/.cls resources.
        with tempfile.TemporaryDirectory(prefix="latex-check-", dir=user_data_dir()) as temporary:
            root = Path(temporary)
            target = root / "probe.pdf"
            options = pandoc.PandocOptions(writer="pdf", pdf_engine="latex", highlight="tango", margin="2cm")
            extra, _ = pandoc._build_args(str(target), options, lambda message: None,
                                         pdf_engine_path=str(path))
            args = [pandoc.get_pandoc_path(), "-f", "markdown", "-o", str(target), *extra]
            _run(args, data=LATEX_PROBE.encode(), cwd=root)
            if not target.is_file() or not target.read_bytes().startswith(b"%PDF-"):
                raise RuntimeError("LaTeX did not produce PDF")
        return _result("miktex", path, "ready", version=version)
    except Exception as error:
        return _result("miktex", path, "broken", version=version, detail=str(error))


def check_components() -> dict:
    details = {item["id"]: item for item in (
        probe_pandoc(), probe_markitdown(), probe_images(), probe_ffmpeg(),
        probe_chromium(), probe_latex(),
    )}
    ready = {name: value["status"] == "ready" for name, value in details.items()}
    return {"core": all(ready[name] for name in ("pandoc", "markitdown", "pymupdf")),
            "ffmpeg": ready["ffmpeg"], "chromium": ready["chromium"], "miktex": ready["miktex"],
            "details": details}


def pending_status() -> dict:
    return {"core": False, "ffmpeg": False, "chromium": False, "miktex": False, "checking": True,
            "details": {name: _result(name, None, "checking") for name in
                        ("pandoc", "markitdown", "pymupdf", "ffmpeg", "chromium", "miktex")}}
