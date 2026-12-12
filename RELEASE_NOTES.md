# DocForge v2.0.0

DocForge 2.0 uses Microsoft Edge WebView2 for its desktop interface. The Windows
x64 build includes Python, Pandoc, MarkItDown and PyMuPDF.

## What's New in v2.0.0

- Switch between English and Russian or light and dark themes without restarting.
  Settings and presets from Qt are imported once. Existing JSON settings take precedence.
- Open **Components** to check available tools and install Chromium, ffmpeg or
  portable MiKTeX individually. PDF output defaults to Chromium. Select LaTeX
  explicitly to use it. WebView2 and the PDF browser are separate requirements.
- Choose how to handle existing results for the whole batch. Cancelling stops
  the queue. Partial output can remain.
- Uninstalling removes this copy's Windows integration and verified private
  components. Settings and private MiKTeX are kept unless you choose to remove them.

## Distribution

- Run `DocForge-Setup-2.0.0.exe` for the current Windows user.
- For portable use, extract all of `DocForge-Portable-2.0.0.zip` and run
  `DocForge.exe`. Use **Integration → Prepare for removal** before deleting the folder.

## Conversion limits

Pandoc can produce PDFs. Use MarkItDown to extract text from PDFs with a text
layer. Scans require separate OCR. Speech recognition sends audio to Google
with the language set to `en-US`. Only use recordings you can share with that service.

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
