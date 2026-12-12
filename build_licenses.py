"""Collect redistribution notices for the installer and the portable directory."""
import shutil
import sys
from collections.abc import Iterator
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# These wheels omit their license texts. The upstream copies live in the repository.
EXTERNAL = {
    "cobble": "cobble-BSD-2-Clause.txt",
    "flatbuffers": "Apache-2.0.txt",
    "magika": "Apache-2.0.txt",
    "markitdown": "MarkItDown-MIT.txt",
    "proxy_tools": "proxy_tools-BSD.txt",
}


def license_files() -> Iterator[tuple[Path, Path]]:
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        yield ROOT / name, Path(name)
    licenses = Path("licenses")
    yield Path(sys.base_prefix) / "LICENSE.txt", licenses / "Python.txt"
    for name in sorted({*EXTERNAL.values(), "WebView2-LICENSE.txt", "WebView2-NOTICE.txt"}):
        yield ROOT / licenses / name, licenses / name

    for line in (ROOT / "requirements-build.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, _, version = line.partition("==")
        # PyMuPDF 2.2 includes both modules. These two distributions are empty.
        if name in {"pymupdf4llm", "pymupdf_layout"} and version == "2.2":
            continue
        dist = metadata.distribution(name)
        if name in EXTERNAL:
            if dist.version != version:
                raise RuntimeError(f"Check the bundled license for {name} {dist.version}")
            continue
        found = False
        for item in dist.files or ():
            if ".." in item.parts or item.is_absolute():
                continue
            if not any(token in str(item).lower() for token in (
                "license", "licence", "notice", "copying", "copyright", "authors",
            )):
                continue
            if item.suffix.lower() in {".py", ".pyc", ".pyd"}:
                continue
            found = True
            yield Path(item.locate()), licenses / name / item
        if not found:
            raise RuntimeError(f"No license files found for {name} {dist.version}")


def copy_licenses(output: Path) -> None:
    for source, relative in license_files():
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
