# DocForge

[Русская документация](README.ru.md) · [Download for Windows](https://github.com/Lueur3/docforge/releases/latest) · [For developers](#for-developers)

DocForge converts documents with [MarkItDown](https://github.com/microsoft/markitdown) and [Pandoc](https://pandoc.org/), extracts images and processes batches of files.

## Installation and first conversion

Use Windows 10 or 11 x64 with Microsoft Edge WebView2 Runtime. If DocForge reports that WebView2 is unavailable, install or repair the runtime and restart DocForge. Python and Pandoc are included.

Choose one of the two downloads under **Assets** on the [Releases page](https://github.com/Lueur3/docforge/releases).

| Package | How to start |
|---|---|
| Installer `DocForge-Setup-<version>.exe` | Run the installer for the current user. It creates a Start menu shortcut. SendTo is selected by default and the desktop shortcut is optional. |
| Portable `DocForge-Portable-<version>.zip` | Extract the entire archive into a separate folder and run `DocForge.exe`. Keep the `_internal` folder next to it. |

For a first conversion, open **MarkItDown**, press `Ctrl+O`, select `report.docx` and click **Convert**. By default, DocForge writes `report.md` next to it. **Open file** uses the default application and **Open folder** opens Explorer. Change the language and theme in the window header.

PDF output requires a [separate engine](#components). Component downloads and speech recognition require internet access. **Before processing audio**, read [where recordings are sent](#ffmpeg-and-speech-recognition).

## Choosing a tab

### MarkItDown

Use this tab to convert DOCX, PPTX, XLSX, HTML and PDFs with a text layer to Markdown. Run OCR on scans or photographs in another application first. DocForge has no built-in OCR.

**Extract images into a folder next to the file** is enabled by default. When MarkItDown returns embedded images as base64, DocForge saves them in `report_media` and writes relative links. Move this folder with the Markdown file. Turning extraction off may leave image references in the text.

### Pandoc

1. Click **Browse** to choose an input file. For example, to create a Word document, select a `.md` file and choose `.docx` as the output format.
2. Expand **Settings**. Depending on the format, you can add a table of contents, number sections or highlight code. For PDF, choose a **PDF engine** and specify margins with units, such as the default `2cm`, `15mm` or `0.5in`.
3. Check the suggested path after selecting a format or preset and click **Convert**.

| Output | Extension | Output | Extension |
|---|---|---|---|
| Markdown | `.md` | Plain text | `.txt` |
| HTML | `.html` | LaTeX | `.tex` |
| Word | `.docx` | OpenDocument | `.odt` |
| EPUB | `.epub` | RTF | `.rtf` |
| reStructuredText | `.rst` | PDF | `.pdf` |

The file extension determines the input format. Use **MarkItDown** to read PDFs. Conversion may lose layout details. Markdown, reStructuredText and LaTeX output may include a companion `<name>_media` folder.

**Presets** store the output format and options. Three built-in presets cover print-ready PDF, Word with a table of contents and Markdown for a language model. Use **Save** and **Delete** for your own presets. Built-in presets are protected.

### Images

Select a document, choose a folder and click **Extract images**. For one file the suggested folder is `<name>_images`. For multiple files, select a parent folder for the individual image folders.

PyMuPDF extracts embedded raster images from PDFs. Whole pages and vector diagrams are not rendered as pictures. For other documents only images returned by MarkItDown as base64 are available.

## Batches and Windows Explorer

- Press `Ctrl+O` to select one or more files. **Folder** selects matching files directly inside the chosen folder, excluding subfolders. The recent files menu recalls up to ten recent selections for this tab.
- Drop files onto the window. Under **Integration**, enable the Explorer context menu or **Send to → DocForge** for the current user. Use Send to for a single batch of multiple files.
- When files arrive from outside the application, the first file determines the tab. Pandoc has priority, followed by MarkItDown. An active **Images** tab stays selected if it accepts that file. Send files for different tabs in separate batches.
- Select an output folder. Results inherit the source names. Resolve conflicts once per batch with **Save alongside** (`name-2`), **Overwrite** or **Cancel**. Jobs that would overwrite an input are skipped. Change the output path for those jobs.
- Files run in parallel, with one PDF at a time. **Cancel** stops queued jobs and interrupts tracked external processes. Work already in progress may take time to finish. Check for partial output on disk.

### New interface in this branch

When running this branch from source, use **Files** to add documents to a batch. The cross removes a document from the list and leaves it on disk. The clock opens recent files. Release 2.0.0 uses **Browse** and **▾** for file selection.

Once processing starts, each row shows the document's status and the output name after conflict resolution. A single file without measurable progress shows a waiting indicator. If some documents fail or are skipped, click a successful output name to open it. Check **Details** for errors. Select **Back** to return to the form. **Results** reopens the most recent list until you start another conversion or close the app.

**Components** and **Integration** open in the main window. Select your tool in the sidebar to return to the same files and options. You can switch sections during installation. Return to **Components** to cancel it.

Under **Integration**, select your Explorer shortcuts and click **Apply**. **Cancel** discards unsaved changes. In the packaged app, expand **Removal options** to choose what to clean up separately. When running from source, **Prepare for removal** removes only this copy’s Explorer shortcuts.

## Components

Open **Components** and expand an entry to see its version, source and location. Checks run sample operations. Install each optional component separately. You can cancel and retry an installation. Reinstall DocForge if the bundled conversion tools are damaged.

### Chromium for PDF

Chromium is the default PDF engine. WebView2 displays the application interface. Printing requires a separate Chromium browser. Playwright and its driver are bundled. For HTML input Chromium prints the original page without adding a table of contents, section numbering or code highlighting. If the selected engine is unavailable, install it or switch manually.

### MiKTeX for PDF

Select **LaTeX** for documents with formulas. XeLaTeX is preferred for Cyrillic. If no suitable engine is available, choose **Install separate MiKTeX**. DocForge downloads the utility from a CTAN mirror, checks its SHA-256 and creates a portable installation. The download may exceed 500 MB.

Installation fetches the packages needed to produce a sample PDF with Cyrillic, a formula, a table and highlighted code. Ordinary conversions disable automatic MiKTeX package downloads. Install any additional packages in the corresponding MiKTeX Console. Windows PATH and automatic installation preferences are preserved. MiKTeX may update shared maintenance and diagnostic timestamps in the registry.

### ffmpeg and speech recognition

The MarkItDown picker includes `.mp3`, `.m4a` and `.wav`. **For speech recognition the library sends audio to Google** with the language set to `en-US`. Only process recordings you can share with that service. The ffmpeg check verifies local decoding. It does not test service availability or transcription.

DocForge looks for ffmpeg in its private folder, on PATH and in `imageio-ffmpeg`. **Components** offers the [FFmpeg 9.1 build from GyanD](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) under GPLv3. After checking the archive SHA-256, DocForge stores `ffmpeg`, `ffprobe` and license files in its private folder.

## Data, updates and troubleshooting

Both packages default to `%APPDATA%\DocForge`. Settings, presets and history are in `settings.json`, logs in `logs\docforge.log` and optional components in `components`. The portable version also stores data in your Windows profile.

Close DocForge before updating. Run the new installer in the same folder or extract the new ZIP into an empty folder. When upgrading from Qt, missing preferences and presets are imported once from the registry. Existing JSON values take precedence.

If an operation fails, open **Details**. Click **docforge.log** at the bottom of the window to open the log folder. Include the version, formats and steps to reproduce in a bug report. Remove personal data, document names and full paths before sharing a log excerpt.

## Removal

- **Installed version.** Close DocForge and use Windows **Installed apps**. If removal stops, check `%TEMP%\DocForge-cleanup.json`, close any busy files and retry.
- **Portable version.** Select **Integration → Prepare for removal**. The app closes. Wait for the latest `%TEMP%\DocForge-cleanup-*.json` report to show `complete` in the `phase` field before deleting the application folder. Deleting the folder alone leaves shell entries behind.

Cleanup removes this copy’s Windows integration and verified private component files. Settings, history, presets, logs and private MiKTeX are kept by default. Select their removal separately. Other applications may use MiKTeX. Shared settings and logs are kept if another registered copy uses the same data folder. After explicit data removal, an empty `.qt-imported` marker prevents another import from Qt.

Documents, system tools, shared WebView2 and other copies’ shortcuts are preserved. Changed and unknown component files remain on disk. A changed main component executable preserves the entire component. Directory links and busy files can stop cleanup.

## License and source code

Copyright © 2026 Lueur3. DocForge is free software under the [GNU Affero General Public License, version 3 only](LICENSE) (`AGPL-3.0-only`). It comes without warranty to the extent permitted by law. [Third-party components](THIRD_PARTY_NOTICES.md) retain their own licenses.

For version 2.0.0, download `DocForge-Source-and-Licenses-2.0.0.zip` from the [release page](https://github.com/Lueur3/docforge/releases/tag/v2.0.0). It supplements the original installer and portable ZIP with source code, build instructions and license texts.

## For developers

### Running from source

Use PowerShell, Git, Python 3.14 x64 and WebView2. Extract [Pandoc 3.10 for Windows x64](https://github.com/jgm/pandoc/releases/tag/3.10) and place `pandoc.exe`, `COPYRIGHT.txt` and `COPYING.rtf` in the clone’s `bin` folder before running the second command block.

```powershell
git clone https://github.com/Lueur3/docforge.git
cd docforge
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

```powershell
$env:PYPANDOC_PANDOC = (Resolve-Path .\bin\pandoc.exe).Path
$env:DOCFORGE_DATA = Join-Path $PWD '.venv\docforge-data'
.\.venv\Scripts\python.exe main.py
```

For a different location, set `PYPANDOC_PANDOC` to the full executable path. The app also searches PATH. `DOCFORGE_DATA` separates settings, components and logs from the regular profile and disables Qt import. Explorer integration still affects the current Windows user.

### Tests

Run the unit tests and conversion checks from the repository root in the same PowerShell session. Run `test_smoke.py` separately from unittest because it exits the process.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_[!s]*.py'
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_shell_commands.py
.\.venv\Scripts\python.exe tests/test_smoke.py
```

Review the `[SKIP]` lines. Chromium and ffmpeg depend on the environment. LaTeX and registry writes require `DOCFORGE_TEST_LATEX=1` and `DOCFORGE_TEST_WINDOWS_INTEGRATION=1` respectively. To test the source app with WebView2 and temporary registry keys, run `tests/check_integration_webview2.py --artifacts <folder>` with the same Python. The `tests/sandbox_*.ps1` scripts install and remove applications. Use them only in a prepared disposable Windows environment.

## Building Executable (.exe) and Installer

Use a clean checkout, Python 3.14.10 x64, Inno Setup 6 and the Pandoc files described above. Compare the Pandoc ZIP SHA-256 with the [build workflow](.github/workflows/release.yml). Set the version in [docforge/__init__.py](docforge/__init__.py) and rebuild the EXE before compiling the installer, which reads its version from that file.

```powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
$env:DOCFORGE_PANDOC = (Resolve-Path .\bin\pandoc.exe).Path
& $python -m pip install -r requirements-build.txt
& $python -m pip install --no-build-isolation -e ".[build]" -c requirements-build.txt
& $python -m pip check
& $python build_exe.py --require-installer
$version = & $python -c "from docforge import __version__; print(__version__)"
Compress-Archive -Path "dist/DocForge/*" -DestinationPath "dist/DocForge-Portable-$version.zip"
& $python tests/check_distribution.py
```

Look in `dist` for the `DocForge` folder, installer and ZIP. Omit `--require-installer` to allow a folder-only build when Inno Setup is missing. Verification compares the manifest with the sources, compares the ZIP files with the build directory, checks for a nonempty installer and prints SHA-256 hashes. It does not run the installer. To check the EXE window and conversions, run the following command.

```powershell
& $python tests/check_webview2.py --exe dist/DocForge/DocForge.exe --artifacts .venv/checks
```

For a manual GitHub Actions build, run **Build & Release** on a branch. Pushing a matching `v<version>` tag triggers publication using the first section of [RELEASE_NOTES.md](RELEASE_NOTES.md). Existing published releases are preserved.

### Source map

- [app.py](docforge/app.py) and [api.py](docforge/api.py) create the window and connect Python to the [interface](docforge/dist_ui).
- [core](docforge/core) contains file filters, converters, queue management, conflict handling, component checks, installation and Windows integration.
- [settings.py](docforge/settings.py) manages profiles and Qt migration. [i18n.py](docforge/i18n.py) contains translations.
- [docforge.spec](docforge.spec) defines the bundle. [installer.iss](installer.iss) manages installation and invokes [cleanup.ps1](docforge/resources/cleanup.ps1) during removal.

For portable builds, `DocForge.exe --prepare-removal` accepts `--remove-data` and `--remove-miktex`. The silent uninstaller accepts `/REMOVEDATA` and `/REMOVEMIKTEX`. If a SendTo shortcut belongs to another copy, `DocForge.exe --install-sendto` returns code 3 and logs to `%TEMP%\DocForge-command.log`.
