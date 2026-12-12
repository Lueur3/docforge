# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec file for DocForge (onedir mode)."""
import hashlib
import json
import os
import platform
import runpy
from importlib import metadata
from pathlib import Path

import playwright
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyInstaller.utils.win32 import versioninfo

ROOT = Path(SPECPATH).resolve()
version = runpy.run_path(str(ROOT / "docforge/__init__.py"))["__version__"]
major, minor, patch = map(int, version.split("."))
file_version = (major, minor, patch, 0)
version_resource = versioninfo.VSVersionInfo(
    ffi=versioninfo.FixedFileInfo(filevers=file_version, prodvers=file_version),
    kids=[
        versioninfo.StringFileInfo([versioninfo.StringTable("040904B0", [
            versioninfo.StringStruct("ProductName", "DocForge"),
            versioninfo.StringStruct("ProductVersion", version),
            versioninfo.StringStruct("FileVersion", version),
        ])]),
        versioninfo.VarFileInfo([versioninfo.VarStruct("Translation", [1033, 1200])]),
    ],
)
icon_file = ROOT / "docforge" / "resources" / "app.ico"
ui_dir = ROOT / "docforge" / "dist_ui"

datas = [
    (str(ROOT / "docforge/resources/cleanup.ps1"), "resources"),
    (str(icon_file), "resources"),
    (str(ui_dir), "docforge/dist_ui"),
]

# Missing resources must fail the build instead of producing an incomplete EXE.
datas += collect_data_files("magika")
datas += collect_data_files("markitdown")
if not any(Path(src).name == "model.onnx" for src, _ in datas):
    raise RuntimeError("Magika model.onnx not found in the build environment")

driver_dir = Path(playwright.__file__).parent / "driver"
if not (driver_dir / "node.exe").is_file() or not (driver_dir / "package" / "cli.js").is_file():
    raise RuntimeError("Playwright driver not found in the build environment")
datas.append((str(driver_dir), "playwright/driver"))

# Explicit input keeps the bundled binary independent from the builder's PATH.
bundled_pandoc = Path(os.environ.get("DOCFORGE_PANDOC", str(ROOT / "bin" / "pandoc.exe")))
if not bundled_pandoc.is_file() or bundled_pandoc.name.lower() != "pandoc.exe":
    raise RuntimeError("Provide bin/pandoc.exe or set DOCFORGE_PANDOC to a Pandoc binary")
binaries = [(str(bundled_pandoc), "bin")]
for name in ("COPYRIGHT.txt", "COPYING.rtf"):
    pandoc_license = bundled_pandoc.with_name(name)
    if not pandoc_license.is_file():
        raise RuntimeError(f"Missing Pandoc license file: {pandoc_license}")
    datas.append((str(pandoc_license), "licenses/pandoc"))

source_files = [ROOT / name for name in ("main.py", "pyproject.toml", "docforge.spec", "build_exe.py")]
source_files += [ROOT / name for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "build_licenses.py")]
source_files += list((ROOT / "licenses").glob("*.txt"))
source_files += [icon_file, ROOT / "docforge/resources/cleanup.ps1", ROOT / "installer.iss",
                 ROOT / "requirements-build.txt"]
source_files += list((ROOT / "docforge").rglob("*.py"))
source_files += [p for p in ui_dir.rglob("*") if p.is_file()]
hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
          for p in sorted(source_files)}
manifest = {
    "version": version,
    "python": platform.python_version(),
    "sources": hashes,
    "source_id": hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
    "pandoc_sha256": hashlib.sha256(bundled_pandoc.read_bytes()).hexdigest(),
    "packages": {d.metadata["Name"]: d.version for d in metadata.distributions()
                 if d.metadata["Name"].lower() != "docforge"},
}
manifest_path = Path(workpath) / "build-manifest.json"
manifest_path.parent.mkdir(parents=True, exist_ok=True)
manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
datas.append((str(manifest_path), "."))

hidden_imports = [
    "webview",
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "clr_loader",
    "pythonnet",
    "markitdown",
    "pypandoc",
    "fitz",
    "pymupdf",
    "pydub",
    "charset_normalizer",
    "mammoth",
    "openpyxl",
    "pdfminer",
    "bs4",
    "playwright",
    "playwright.sync_api",
    "playwright._impl._driver",
    "magika",
    "onnxruntime",
]

hidden_imports += collect_submodules("magika")

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "unittest",
        "pytest",
        "PyQt6",
        "PyQt6.QtCore",
        "PyQt6.QtGui",
        "PyQt6.QtWidgets",
        "PyQt6.QtNetwork",
        "PyQt5",
        "PyQt5.QtCore",
        "PyQt5.QtGui",
        "PyQt5.QtWidgets",
        "PySide2",
        "PySide6",
        "matplotlib",
        "scipy",
        "IPython",
        "zmq",
        "tornado",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DocForge",
    version=version_resource,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_file) if icon_file.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="DocForge",
)
