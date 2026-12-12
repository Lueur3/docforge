# DocForge v2.1.0

DocForge 2.1 introduces the Origami interface for Windows 10 and 11 x64.
The installer and portable ZIP include Python, Pandoc, MarkItDown and PyMuPDF.
Microsoft Edge WebView2 Runtime is required.

[User and developer guide](https://github.com/Lueur3/docforge/blob/v2.1.0/README.md) · [Руководство на русском](https://github.com/Lueur3/docforge/blob/v2.1.0/README.ru.md)

## What's new

- A folded-paper icon, a small crane and a sidebar bring all five tools and
  settings pages into one window. Switch themes or languages without restarting.
- Select several documents, add more with **Files** or remove individual rows.
  Review the proposed file names before converting.
- Follow each document in **Queue**. Open a successful output by name even if
  another document failed. **Results** brings back the last batch until you
  start the next one or close DocForge.
- Check and install optional tools under **Components**. Apply Explorer changes
  under **Integration**. Removal options are separate and off by default.
- MarkItDown asks for confirmation before processing files that may contain
  audio. Speech recognition sends audio to Google using `en-US`. Only process
  recordings you can share with that service.

## Installation and updates

Close DocForge 2.0.0 and run `DocForge-Setup-2.1.0.exe` in the same folder to
keep your settings and presets. For portable use, extract the entire
`DocForge-Portable-2.1.0.zip` into an empty folder and run `DocForge.exe`.
Both packages use `%APPDATA%\DocForge` by default.

PDF output still requires a separate Chromium browser or a compatible LaTeX
installation. Scanned documents require external OCR. After cancelling a batch,
check the output folder for partially written files.

## License and source code

Copyright © 2026 Lueur3. DocForge is distributed under the GNU Affero General
Public License, version 3 only (`AGPL-3.0-only`), without warranty to the extent
permitted by law. Third-party components retain their own licenses.
See `LICENSE`, `THIRD_PARTY_NOTICES.md` and `licenses` in the Windows packages.
The source and license archive is named `DocForge-Source-and-Licenses-2.1.0.zip`.

---

# DocForge v2.0.0

DocForge 2.0 replaces the Qt interface with Microsoft Edge WebView2. Use Windows
10 or 11 x64 with WebView2 Runtime. Python, Pandoc, MarkItDown and PyMuPDF are included.

[User and developer guide](https://github.com/Lueur3/docforge/blob/v2.0.0/README.md) · [Руководство на русском](https://github.com/Lueur3/docforge/blob/v2.0.0/README.ru.md)

## What's New in v2.0.0

- Switch between English and Russian or light and dark themes without restarting.
  Settings and presets from Qt are imported once. Existing JSON settings take precedence.
- Open **Components** to check available tools and install Chromium, ffmpeg or
  portable MiKTeX individually. PDF output defaults to Chromium. Select LaTeX
  explicitly to use it. WebView2 and the PDF browser are separate requirements.
- Batch conversion protects input files and reserves separate names for conflicting
  outputs and media folders. Cancelling stops the queue. Partial output can remain.
- Uninstalling removes this copy's Windows integration and verified private
  components. Settings and private MiKTeX are kept unless you choose to remove them.

## Installation and updates

- Run `DocForge-Setup-2.0.0.exe` for the current Windows user. To update, close
  DocForge and install in the same folder.
- For portable use, extract all of `DocForge-Portable-2.0.0.zip` and run
  `DocForge.exe`. Use **Integration → Prepare for removal** before deleting the folder.
  Both packages use `%APPDATA%\DocForge` by default.

## Conversion limits

Pandoc can produce PDFs. Use MarkItDown to extract text from PDFs with a text
layer. Scans require separate OCR. Speech recognition sends audio to Google
with the language set to `en-US`. Only use recordings you can share with that service.

## License and source code

Copyright © 2026 Lueur3. DocForge 2.0.0 is licensed under the GNU Affero General
Public License, version 3 only (`AGPL-3.0-only`), without warranty to the extent
permitted by law. Third-party components retain their own licenses.

Download [DocForge-Source-and-Licenses-2.0.0.zip](https://github.com/Lueur3/docforge/releases/download/v2.0.0/DocForge-Source-and-Licenses-2.0.0.zip)
for the application source, build scripts, instructions, license texts and
upstream sources including PyMuPDF, MuPDF, Pandoc and FLAC. This supplement
leaves the original tag, installer and portable ZIP unchanged.

---

# DocForge v1.0.1

DocForge is a desktop graphical interface for Microsoft MarkItDown and Pandoc, providing document format conversion without command-line usage.

## Fixes and Improvements in v1.0.1

- **Immediate cancellation and process termination**: Cancelling conversion jobs now immediately terminates running child processes (including `pandoc.exe`), eliminating background stalls and thread hangs.
- **Pandoc memory guard**: Implemented a 4 GB Haskell RTS heap limit (`+RTS -M4G -RTS`) to prevent pathological input files (such as massive HTML documents with inline base64 images) from consuming excessive physical RAM and causing system thrashing.
- **Large file guidance**: Added a notice for HTML files exceeding 30 MB when targeting Markdown, recommending the MarkItDown tab for faster, memory-efficient processing.
- **System language detection**: The application now detects the Windows display language on first run (Russian on Russian Windows, English for all other system languages).
- **Explorer context menu synchronization**: Changing interface language now automatically updates registered context menu labels in the Windows Registry without requiring manual re-registration.

## Distribution

- **Installer**: `DocForge-Setup-1.0.1.exe` (per-user Inno Setup installer).
- **Portable**: `DocForge-Portable-v1.0.1.zip` (standalone directory archive).
