# DocForge

Desktop GUI wrapper for [MarkItDown](https://github.com/microsoft/markitdown) and [Pandoc](https://pandoc.org/).
Convert documents between formats without touching the terminal.

[Русская документация](README.ru.md)

---

## Features

### Batch conversion

Every tab works with one file or many:

- **Browse** selects several files at once; **Folder** takes every supported file in a folder
- Files (or a whole folder) can be dropped onto the window
- The **▾** button next to the input field reopens one of the last 10 selections
- With one file selected you name the result exactly; with several you pick an output
  folder and names are derived from the sources
- Progress is shown as "3 of 12"; the convert button turns into **Cancel** while a batch
  runs (jobs already started finish, the rest are skipped)
- Jobs run in a small worker pool. PDF output is forced to one at a time — LaTeX and
  Chromium are heavy, and two MiKTeX processes installing packages can clash
- If some results already exist you are asked once for the whole batch: save alongside
  (`name-2`), overwrite, or cancel

### Windows integration (optional)

The **Integration** button (top-right corner) offers two shortcuts, both written under
`HKCU` — no administrator rights, and unchecking removes them again:

- **Explorer context menu** — right-click a supported file to open it in DocForge
- **SendTo shortcut** — right-click → Send to → DocForge. Better for several files at
  once: they arrive in a single window as one batch

Files handed over this way land on the tab that fits them (Pandoc when it can read the
format, otherwise MarkItDown).

### Removal

Close DocForge and use Windows **Installed apps** to uninstall it. The uninstaller
removes this copy's shell entries and verified private component files. Settings,
presets, recent selections, logs and private MiKTeX are kept by default; their
removal requires a separate choice. Other programs may use MiKTeX.

System Python/Pandoc/ffmpeg, shared WebView2, other copies and documents are kept.
Unknown, legacy or changed component files are preserved. A link/junction or busy
file can stop automatic cleanup; review `%TEMP%\DocForge-cleanup.json` and retry.
Cleanup is independent of the main EXE.

For portable copies, use **Integration → Prepare for removal** before deleting the
application folder. The app closes, then cleans its integration and verified
components; optional checkboxes control settings/logs and MiKTeX. Wait for the
latest `%TEMP%\DocForge-cleanup-*.json` report to show `complete` in the `phase`
field. Deleting the folder alone cannot unregister shell entries.
The equivalent CLI is `DocForge.exe --prepare-removal`, with optional
`--remove-data` and `--remove-miktex`. Silent uninstall keeps both by default;
`/REMOVEDATA` and `/REMOVEMIKTEX` explicitly select removal.

A SendTo shortcut owned by another copy is preserved. The CLI reports this conflict
with exit code 3 and `%TEMP%\DocForge-command.log`.

### MarkItDown tab

Converts any supported file to Markdown using Microsoft's MarkItDown library.

Supported input: Word, PDF, Excel, PowerPoint, HTML, images (with OCR), and more.

- Output path is suggested automatically (same directory, `.md` extension)
- **Extract images** (optional, on by default): MarkItDown embeds images as base64;
  this option decodes them into an `<output>_media` folder and rewrites links to
  relative paths, so the Markdown renders with images in any viewer
- Audio/video support via ffmpeg (optional, installed from the **Components** dialog)

### Pandoc tab

Full bidirectional conversion between document formats via Pandoc.

Options: table of contents (`--toc`), section numbering (`--number-sections`),
syntax-highlighting style for code.

**Presets** keep a named set of these settings. Three come with the app (print-ready PDF,
Word document with a table of contents, Markdown for an LLM); your own are saved with
**Save** and removed with **Delete** — the built-in ones are protected.

For PDF output you can pick the engine and the page margins (default `2cm`, editable):

- **xelatex** (LaTeX) — classic typesetting, great for formulas; handles Cyrillic
- **Chromium** — renders through a Chromium browser, so the PDF looks like a web page
  (full width, modern CSS); install it from the **Components** dialog

| Output format | Extension |
|---|---|
| Markdown | `.md` |
| HTML | `.html` |
| Word Document | `.docx` |
| EPUB | `.epub` |
| reStructuredText | `.rst` |
| Plain Text | `.txt` |
| LaTeX | `.tex` |
| ODT | `.odt` |
| RTF | `.rtf` |
| PDF | `.pdf` |

- Output file extension updates automatically when the format changes
- Input format is detected automatically from the file extension

### Images tab

Extracts embedded images from a file (Word, PowerPoint, PDF, EPUB, etc.) into a
folder of your choice, without producing any Markdown — just the images. PDF images
are extracted with PyMuPDF; other formats via MarkItDown.

### General

- Dual themes (Fluent Dark and Light) — switch anytime via the header theme button
- Russian and English interface — switch instantly from the header dropdown without restarting
- UTF-8 throughout — Cyrillic and other non-Latin text works out of the box
- Non-blocking async execution — UI stays fluid and responsive during conversions
- Browse dialogs show only supported file types by default
- **Components** and **Integration** buttons (top-right corner) — manage dependencies and
  Windows shortcuts at any time, not just on first launch
- The EXE includes the conversion core; optional components require individual
  actions in **Components**. Installation can be cancelled and retried

---

## Requirements

- Windows 10 or 11 (with Microsoft Edge WebView2 runtime, preinstalled on modern Windows)
- Python 3.14 or newer (if running from source; tick "Add Python to PATH")
- Internet for optional component downloads; the EXE includes Pandoc
- PDF output additionally needs MiKTeX or Playwright Chromium — the setup window can install them for you

---

## Installation and Usage

### 1. Prebuilt Binaries (recommended)

See [Releases](https://github.com/Lueur3/docforge/releases) for available builds.
The installer creates a Start menu shortcut. Desktop and SendTo shortcuts are optional.

### 2. Run from source (for development)

```bash
git clone https://github.com/Lueur3/docforge.git
cd docforge
python -m venv .venv
.venv\Scripts\activate
pip install -e .
python main.py
```

`pip install -e .` installs the libraries from `pyproject.toml` and the `docforge` command.
For source runs, prepare a Pandoc binary separately: install it on PATH, place it
in `bin/pandoc.exe`, or set `PYPANDOC_PANDOC`. Use a virtual environment.

**Components** checks real operations and shows versions, sources and locations.
Chromium, ffmpeg and a separate portable MiKTeX are installed individually into
`%APPDATA%/DocForge/components/` (or `DOCFORGE_DATA/components/` when configured).
Failure or cancellation does not publish an incomplete component. Existing folders
are preserved. Repair a damaged EXE core by reinstalling DocForge; the app does not run pip.

---

## Optional components

### ffmpeg — audio and video

Enables converting audio and video files in the MarkItDown tab
(e.g. extracting transcripts from `.mp3`, `.mp4`, `.wav`).

**Components** downloads the FFmpeg 9.1 build from
[GyanD](https://github.com/GyanD/codexffmpeg/releases/tag/9.1), licensed under GPLv3.
The archive is checked against SHA-256 before extraction; ffmpeg, ffprobe and
license files are stored in the private folder. An existing working ffmpeg on PATH
or from `imageio-ffmpeg` is detected without another installation.

### MiKTeX — PDF output

Optional: used for **PDF** with the **LaTeX** engine. **Install separate MiKTeX**
downloads the official console utility from a fixed CTAN mirror and checks
its SHA-256 published on the [MiKTeX download page](https://miktex.org/download) and creates a portable installation with packages from CTAN. Existing
MiKTeX installations, Windows PATH and automatic package settings are preserved.
The native MiKTeX utility may update shared maintenance and diagnostic timestamps
in the registry; those timestamps do not establish DocForge ownership.

During explicit installation, a PDF with Cyrillic, a formula, a table and syntax
highlighting prepares its required packages inside the new portable copy.
Only this installation step may fetch packages; the final operation check disables downloads. The download may exceed 500 MB.
Other documents may require additional packages; conversion never downloads them
automatically. For an existing MiKTeX, install missing packages explicitly in its
MiKTeX Console.

### Chromium — browser-style PDF

An alternative PDF engine that renders through a Chromium browser (via Playwright), so the
PDF looks like a web page — full width, modern CSS — rather than a LaTeX document. Pick it
in the Pandoc tab's **PDF — engine** dropdown. Installed from the **Components** dialog
using its individual button. The EXE includes Playwright and its driver; a compatible
Chromium is downloaded into the private DocForge folder, preserving other projects' shared Playwright caches.

---

## Usage

**MarkItDown tab**

1. Click **Browse** and select an input file
2. The output path is filled in automatically
3. Leave **Extract images** on to save embedded images next to the Markdown, or turn it
   off for text only (useful when the Markdown is meant for an LLM)
4. Click **Convert**

**Pandoc tab**

1. Click **Browse** and select an input file
2. Choose an output format from the dropdown
3. Optionally enable table of contents, section numbering, or a code-highlighting style
4. For PDF, choose the engine and margins (enabled only when the format is PDF)
5. The output path is updated automatically — adjust if needed
6. Click **Convert**

**Images tab**

1. Click **Browse** and select a file that contains images
2. Choose the destination folder
3. Click **Extract images**

The status line at the bottom shows the latest result; **Details** toggles an inline log console, and **Open file / Open folder** opens the result directly in Explorer.

---

## Logs

A detailed log is written to `%APPDATA%\DocForge\logs\docforge.log` (rotated, with a few
backups). It records each conversion — input file, format, target format, output path,
options, the tool used and its version — and full tracebacks for any error.

The log file path is shown in the status bar at the bottom of the window; click it to open
the folder. When reporting a problem, attach this file.

---

## Building Executable (.exe) and Installer

Use a clean Python 3.14.10 x64 environment on Windows. Place `pandoc.exe` and the
license files from the Pandoc 3.10 x64 archive in `bin`, or set `DOCFORGE_PANDOC`
to the full path of `pandoc.exe`. The [build workflow](.github/workflows/release.yml)
includes the archive checksum.

```powershell
python -m pip install -r requirements-build.txt
python -m pip install --no-build-isolation -e ".[build]" -c requirements-build.txt
python build_exe.py
```

PyInstaller creates `dist/DocForge/DocForge.exe`. Copy the whole `dist/DocForge`
directory for portable use. With Inno Setup 6 installed, the script also creates
`dist/DocForge-Setup-<version>.exe`. Pass `--require-installer` to require this step.
Set the version in `docforge/__init__.py` and rebuild the EXE before compiling
`installer.iss`, which reads the version from the executable.

---

## Project structure

```
main.py                    entry point (run: python main.py)
build_exe.py               build standalone .exe (PyInstaller onedir + Inno Setup)
docforge.spec              PyInstaller build specification
installer.iss              Inno Setup installer script
pyproject.toml             package metadata, dependencies, ruff config
tests/test_smoke.py        offline self-test of all conversion paths
docforge/
  app.py                   entry point: logging, WebView2 window, single instance
  api.py                   Python to web UI bridge (pywebview API)
  logging_setup.py         file logging (non-blocking on startup)
  proc.py                  shared subprocess flag (no console window)
  core/                    logic, no UI
    markitdown.py          file → Markdown
    pandoc.py              Pandoc formats/options + the conversion routine
    batch.py               job queue, worker pool, progress
    presets.py             named Pandoc setting sets
    paths.py               free output names, runtime/frozen path helpers
    errors.py              readable wording for file errors
    winintegration.py      Explorer verb + SendTo shortcut (HKCU / .exe)
    images.py              image extraction (MarkItDown + PyMuPDF)
    chromium.py            HTML → PDF via Playwright/Chromium
    latex.py               LaTeX engine discovery (MiKTeX)
    ffmpeg.py              ffmpeg discovery
    installer.py           dependency checks + install worker
    conflicts.py           path conflict detection & name reservation
    scanner.py             folder scanning & selection summaries
    file_filters.py        supported file extensions
  dist_ui/                 web UI (HTML5 / CSS / JS)
    index.html             application window layout
    styles.css             Fluent Dark theme styles
    app.js                 UI logic and pywebview.api bindings
  resources/app.ico        application icon
```

