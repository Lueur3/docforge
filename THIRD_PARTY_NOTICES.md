# DocForge licenses and source code

Copyright © 2026 Lueur3. The original DocForge code, including version 2.0.0,
is available under the GNU Affero General Public License, version 3 only
(`AGPL-3.0-only`). See [LICENSE](LICENSE) for the terms and warranty disclaimer.
Third-party code and data remain subject to their own terms.

## Obtaining the source

Find the version matching your download on the
[DocForge releases page](https://github.com/Lueur3/docforge/releases).
The [2.0.0 release](https://github.com/Lueur3/docforge/releases/tag/v2.0.0)
provides `DocForge-Source-and-Licenses-2.0.0.zip` alongside the original Windows
packages. It contains the source tree from tag `v2.0.0`, including the build
scripts, dependency pins and instructions in both READMEs. The license grant
above covers that tree even though the original tag predates this notice.

The supplement includes upstream source archives for the following components.

| Component | Terms | Upstream source |
|---|---|---|
| PyMuPDF 2.2 and MuPDF 1.28.6, Artifex Software | GNU AGPL v3 | [PyMuPDF](https://pypi.org/project/pymupdf/2.2/#files) and [MuPDF with third-party sources](https://mupdf.com/downloads/archive/mupdf-1.28.6-source.tar.gz) |
| Pandoc 3.10, John MacFarlane and contributors | GPL v2 or later, with exceptions in COPYRIGHT | [Pandoc](https://github.com/jgm/pandoc/tree/3.10) |
| FLAC 1.3.2 command-line encoders distributed by SpeechRecognition | GPL v2, see LICENSE-FLAC.txt | [Xiph.Org](https://downloads.xiph.org/releases/flac/flac-1.3.2.tar.xz) |
| certifi 2026.11.20 | MPL 2.0 | [certifi](https://pypi.org/project/certifi/2026.11.20/#files) |

## Reading the notices

The Windows build collects notices from the pinned Python environment in
`licenses/`. This includes build tools. A notice in this directory does not
necessarily mean that the executable imports that package. See
`requirements-build.txt` in the source tree for exact pins.

- Python is distributed under the terms in `licenses/Python.txt`. PyInstaller
  includes a bootloader exception in its COPYING.txt.
- Microsoft MarkItDown uses the [MIT license](licenses/MarkItDown-MIT.txt).
  Google Magika and FlatBuffers use [Apache 2.0](licenses/Apache-2.0.txt).
- [Cobble](https://github.com/mwilliamson/python-cobble) identifies
  [BSD-2-Clause](licenses/cobble-BSD-2-Clause.txt) in its package description.
  The proxy_tools metadata says MIT, while its source refers to BSD. The
  [upstream license file](https://github.com/jtushman/proxy_tools/blob/master/LICENSE.txt)
  is reproduced in [proxy_tools-BSD.txt](licenses/proxy_tools-BSD.txt).
- The Microsoft [WebView2 SDK 1.0.3856.49](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49)
  provides the [license](licenses/WebView2-LICENSE.txt) and
  [third-party notices](licenses/WebView2-NOTICE.txt) for the included SDK files.
  The WebView2 Runtime is supplied separately.
- The Playwright driver contains Node.js and third-party notices. Look under
  `licenses/playwright/` for the driver license, NOTICE and ThirdPartyNotices.txt.
  PDFium notices are under `licenses/pypdfium2/`.
- The Windows packages include Pandoc's COPYRIGHT.txt and COPYING.rtf in
  `_internal/licenses/pandoc/`. The source supplement includes copies in
  `licenses/pandoc/`.

Chromium for PDF printing, the optional FFmpeg download and portable MiKTeX
are separate installations. Their respective licenses apply.
