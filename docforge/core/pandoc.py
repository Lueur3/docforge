"""Pandoc format tables and the conversion routine itself."""
import contextlib
import logging
import os
import subprocess
import re
import tempfile
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from docforge.core import chromium, latex
from docforge.i18n import tr
from docforge.proc import NO_WINDOW

log = logging.getLogger(__name__)

# Pandoc code-highlight styles; "" means don't pass the flag (engine default),
# "--no-highlight" disables highlighting altogether.
HIGHLIGHT_STYLES = [
    ("Default", ""),
    ("pygments", "pygments"),
    ("tango", "tango"),
    ("kate", "kate"),
    ("monochrome", "monochrome"),
    ("breezedark", "breezedark"),
    ("espresso", "espresso"),
    ("zenburn", "zenburn"),
    ("haddock", "haddock"),
    ("No highlighting", "--no-highlight"),
]

# Output formats: (display name, pandoc writer, extension, needs --standalone).
# Pandoc always reads and writes UTF-8 — no encoding flags required.
FORMATS: list[tuple[str, str, str, bool]] = [
    ("Markdown",         "markdown", "md",   False),
    ("HTML",             "html",     "html", True),
    ("Word Document",    "docx",     "docx", False),
    ("EPUB",             "epub",     "epub", True),
    ("reStructuredText", "rst",      "rst",  False),
    ("Plain Text",       "plain",    "txt",  False),
    ("LaTeX",            "latex",    "tex",  True),
    ("ODT",              "odt",      "odt",  False),
    ("RTF",              "rtf",      "rtf",  True),
    ("PDF",              "pdf",      "pdf",  False),
]

# Writers whose images are pulled out into a folder next to the result
_MEDIA_WRITERS = ("markdown", "rst", "latex")


def supported_options(writer: str) -> dict[str, bool]:
    return {
        "toc": writer in {"markdown", "plain", "rtf", "html", "epub", "docx", "odt", "rst", "latex", "pdf"},
        "number_sections": writer in {"html", "epub", "docx", "rst", "latex", "pdf"},
        "highlight": writer in {"html", "epub", "docx", "latex", "pdf"},
    }


class PandocError(RuntimeError):
    """A conversion failed; the message is meant for the user."""


@dataclass(init=False)
class PandocOptions:
    """Everything the Pandoc tab can configure for one run."""
    writer: str = "markdown"
    standalone: bool = False
    toc: bool = False
    number_sections: bool = False
    highlight: str = ""
    pdf_engine: str = "chromium"
    margin: str = ""

    def __init__(
        self,
        writer: Optional[str] = None,
        standalone: Optional[bool] = None,
        toc: bool = False,
        number_sections: bool = False,
        highlight: str = "",
        pdf_engine: Optional[str] = None,
        margin: str = "",
        *,
        format: Optional[str] = None,
        engine: Optional[str] = None,
    ) -> None:
        raw_fmt = writer or format or "markdown"
        matched = next((f for f in FORMATS if f[2] == raw_fmt or f[1] == raw_fmt), None)
        if matched:
            self.writer = matched[1]
            self.standalone = matched[3] if standalone is None else standalone
        else:
            self.writer = raw_fmt
            self.standalone = False if standalone is None else standalone

        self.toc = toc
        self.number_sections = number_sections
        self.highlight = highlight
        self.pdf_engine = engine or pdf_engine or "chromium"
        if self.pdf_engine == "xelatex":
            self.pdf_engine = "latex"
        self.margin = margin
        if self.is_pdf:
            if self.pdf_engine not in {"chromium", "latex"}:
                raise ValueError(tr("Unknown PDF engine. Choose Chromium or LaTeX."))
            if margin and not re.fullmatch(r"(?:\d+(?:\.\d+)?|\.\d+)(?:cm|mm|in)", margin):
                raise ValueError(tr("Specify margins as a non-negative value with cm, mm or in."))
        if highlight not in {value for _, value in HIGHLIGHT_STYLES}:
            raise ValueError(tr("Unknown code highlight style."))

    @property
    def extract_media(self) -> bool:
        return self.writer in _MEDIA_WRITERS

    @property
    def is_pdf(self) -> bool:
        return self.writer == "pdf"

    @property
    def is_heavy(self) -> bool:
        """PDF engines (LaTeX/Chromium) must not run several at a time."""
        return self.is_pdf


def get_pandoc_path() -> str:
    """Find usable pandoc executable path."""
    from docforge.core.paths import find_bundled_pandoc
    bundled = find_bundled_pandoc()
    if bundled:
        return str(bundled)

    raise PandocError(tr("Pandoc is missing. Reinstall DocForge, or restore Pandoc in the project environment when running from source."))


def _run_pandoc(args: list[str],
                on_proc: Optional[Callable[[subprocess.Popen], None]] = None) -> None:
    """Run pandoc with Haskell RTS heap limits and process tracking."""
    pandoc_exe = get_pandoc_path()
    # Haskell RTS limit: caps heap at 4 GB to prevent exhausting system memory
    cmd = [pandoc_exe, "+RTS", "-M4G", "-RTS"] + args
    log.debug("Pandoc run: %s", cmd)

    env = os.environ.copy()
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        creationflags=NO_WINDOW,
    )
    if on_proc is not None:
        on_proc(proc)

    try:
        stdout, stderr = proc.communicate()
    except Exception:
        with contextlib.suppress(Exception):
            proc.kill()
        raise

    if proc.returncode != 0:
        err = stderr.decode("utf-8", errors="replace")
        if "out of memory" in err.lower():
            raise PandocError(tr(
                "Pandoc exceeded the memory limit (4 GB). For large HTML documents, please use the MarkItDown tab."
            ))
        raise RuntimeError(f'Pandoc died with exitcode "{proc.returncode}": {err}')


def _relativize_media_paths(output_path: str, media_dir: str) -> None:
    """Rewrite absolute image paths in the result as relative ones.

    Pandoc writes the --extract-media path verbatim, so the links break when
    the file is moved and fail to render in most viewers.
    """
    out = Path(output_path)
    try:
        text = out.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    rel = os.path.basename(media_dir)
    fwd = media_dir.replace("\\", "/")
    variants = {media_dir, fwd, urllib.parse.quote(fwd, safe=":/")}
    new_text = text
    for v in variants:
        new_text = new_text.replace(v, rel)
    if new_text != text:
        out.write_text(new_text, encoding="utf-8")


def _convert_via_chromium(input_path: str, output_path: str, opts: PandocOptions,
                          say: Callable[[str], None],
                          on_proc: Optional[Callable[[subprocess.Popen], None]] = None) -> None:
    """PDF via Chromium: pandoc makes a self-contained HTML, Chromium prints it."""
    if not chromium.available():
        log.warning("Pandoc: Chromium/Playwright не установлен")
        raise PandocError(tr(
            "the Chromium engine is not installed — install it from the Components dialog"
        ))

    tmp_html = None
    try:
        if Path(input_path).suffix.lower() in (".html", ".htm"):
            html_path = input_path
            say(tr("HTML is printed with its original layout; TOC, section numbering and code highlighting are not applied."))
        else:
            fd, tmp_html = tempfile.mkstemp(suffix=".html")
            os.close(fd)
            html_opts = PandocOptions(writer="html", standalone=True, toc=opts.toc,
                                     number_sections=opts.number_sections, highlight=opts.highlight)
            extra, _ = _build_args(tmp_html, html_opts, say)
            _run_pandoc(
                ["--to=html", input_path, f"--output={tmp_html}",
                 f"--resource-path={Path(input_path).resolve().parent}"] + extra,
                on_proc=on_proc,
            )
            html_path = tmp_html
        say(tr("▶ PDF engine: {engine}").format(engine="Chromium"))
        chromium.html_to_pdf(html_path, output_path, opts.margin, prepared=tmp_html is not None)
    finally:
        if tmp_html and os.path.exists(tmp_html):
            with contextlib.suppress(OSError):
                os.remove(tmp_html)


def _build_args(output_path: str, opts: PandocOptions,
                say: Callable[[str], None], *, pdf_engine_path: str | None = None) -> tuple[list[str], Optional[str]]:
    """Assemble pandoc arguments. Returns (extra_args, media_dir or None)."""
    extra = ["--standalone"] if opts.standalone else []

    if opts.is_pdf:
        engine = pdf_engine_path or latex.find_pdf_engine()
        if engine is None:
            log.warning("Pandoc: PDF-движок не найден")
            raise PandocError(tr(
                "PDF output needs a LaTeX engine — install MiKTeX (https://miktex.org), "
                "the app will find it automatically"
            ))
        log.info("Pandoc: PDF-движок=%s", engine)
        say(tr("▶ PDF engine: {engine}").format(engine=engine))
        extra.append(f"--pdf-engine={engine}")
        if Path(engine).with_name("initexmf.exe").is_file():
            # Keep existing MiKTeX configuration and require explicit package setup.
            extra.append("--pdf-engine-opt=--disable-installer")
        elif Path(engine).stem == "tectonic":
            extra.append("--pdf-engine-opt=--only-cached")
        if latex.is_unicode_engine(engine):
            # a system font that covers Cyrillic
            extra += ["-V", "mainfont=Segoe UI"]
        if opts.margin:
            extra += ["-V", f"geometry:margin={opts.margin}"]
    elif opts.writer == "html":
        # images from docx/odt/epub get embedded straight into the html
        extra.append("--embed-resources")

    media_dir: Optional[str] = None
    if opts.extract_media:
        # images are extracted into a folder next to the output file
        media_dir = str(Path(output_path).with_suffix("")) + "_media"
        extra.append(f"--extract-media={media_dir}")

    # user-selected options
    supported = supported_options(opts.writer)
    if any(getattr(opts, key) and not enabled for key, enabled in supported.items()):
        say(tr("Some document options are not supported by this output format and are ignored."))
    if opts.toc and supported["toc"]:
        extra.append("--toc")
        if "--standalone" not in extra:
            extra.append("--standalone")  # a TOC needs a full document
    if opts.number_sections and supported["number_sections"]:
        extra.append("--number-sections")
    if opts.highlight == "--no-highlight" and supported["highlight"]:
        extra.append("--no-highlight")
    elif opts.highlight and supported["highlight"]:
        extra.append(f"--highlight-style={opts.highlight}")

    return extra, media_dir


def convert(input_path: str, output_path: str, opts: PandocOptions,
            say: Callable[[str], None] = lambda _m: None,
            on_proc: Optional[Callable[[subprocess.Popen], None]] = None) -> None:
    """Convert one file with Pandoc. Raises on failure.

    `say` receives progress lines meant for the user-visible log.
    `on_proc` is notified of the running subprocess for cancellation.
    """
    in_ext = Path(input_path).suffix.lower()
    size = os.path.getsize(input_path) if os.path.isfile(input_path) else -1
    log.info(
        "Pandoc: вход=%s (формат=%s, размер=%d Б) → writer=%s, выход=%s, standalone=%s",
        input_path, in_ext, size, opts.writer, output_path, opts.standalone,
    )

    if in_ext in (".html", ".htm") and size > 30 * 1024 * 1024 and "markdown" in opts.writer:
        say(tr("ℹ Note: Large HTML file ({size} MB). If conversion is slow or memory-heavy, the MarkItDown tab is recommended.").format(size=size // (1024 * 1024)))
        log.warning("Pandoc: большой HTML файл (%d Б) при конвертации в Markdown", size)

    # Chromium takes a separate route: pandoc makes HTML, Chromium prints the PDF
    if opts.is_pdf and opts.pdf_engine == "chromium":
        _convert_via_chromium(input_path, output_path, opts, say, on_proc=on_proc)
        log.info("Pandoc/Chromium: готово → %s", output_path)
        return

    extra, media_dir = _build_args(output_path, opts, say)

    writer = opts.writer
    if writer == "markdown":
        # no pandoc {width=...} attributes and no raw-HTML <img> —
        # otherwise the images don't render in common viewers
        writer = "markdown-link_attributes-raw_html"

    args = [f"--to={writer}", input_path, f"--output={output_path}",
            f"--resource-path={Path(input_path).resolve().parent}"] + extra
    log.debug("Pandoc: args=%s", args)
    try:
        _run_pandoc(args, on_proc=on_proc)
    except Exception as e:
        msg = str(e)
        if opts.is_pdf and ("package" in msg.lower() or re.search(r"\.(?:sty|cls)['`] not found", msg)):
            raise PandocError(msg + "\n" + tr(
                "MiKTeX is missing required packages. Install them explicitly in MiKTeX Console, then retry. "
                "DocForge does not change automatic installation settings."
            )) from e
        raise

    if media_dir and os.path.isdir(media_dir):
        _relativize_media_paths(output_path, media_dir)
        say(tr("ℹ Images extracted to: {path}").format(path=media_dir))

    log.info("Pandoc: готово → %s", output_path)
