"""Folder scanner and selection summary utilities."""
from pathlib import Path

from docforge.i18n import tr


def scan_folder(folder: str, exts: list[str], *, recursive: bool = False) -> list[str]:
    """Collect supported files from a folder (sorted, case-insensitive match)."""
    wanted = {f".{e.lower()}" for e in exts}
    root = Path(folder)
    it = root.rglob("*") if recursive else root.glob("*")
    return sorted(str(p) for p in it if p.is_file() and p.suffix.lower() in wanted)


def summarize(paths: list[str]) -> str:
    """Text for the input field: a full path for one file, a count for many."""
    if len(paths) == 1:
        return paths[0]
    names = ", ".join(Path(p).name for p in paths[:3])
    tail = ", ..." if len(paths) > 3 else ""
    return tr("{n} files: ").format(n=len(paths)) + f"{names}{tail}"
