"""Output path helpers: picking a free name, comparing paths, runtime paths."""
import itertools
import os
import shutil
import sys
from pathlib import Path


def is_frozen() -> bool:
    """Return True if running inside a PyInstaller/Nuitka frozen executable."""
    return getattr(sys, "frozen", False)


def app_dir() -> Path:
    """Return root directory of the application.

    In frozen mode: directory containing the executable.
    In source mode: repository root containing main.py.
    """
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def user_data_dir() -> Path:
    """Return directory for user data, settings and caches."""
    override = os.getenv("DOCFORGE_DATA")
    if override:
        p = Path(override)
        p.mkdir(parents=True, exist_ok=True)
        return p

    app_data = os.getenv("APPDATA")
    if app_data:
        p = Path(app_data) / "DocForge"
    else:
        p = Path.home() / ".docforge"
    p.mkdir(parents=True, exist_ok=True)
    return p


def component_dir(name: str) -> Path:
    """Private component roots; existing contents do not establish ownership."""
    if name not in {"pandoc", "chromium", "ffmpeg", "miktex"}:
        raise ValueError(f"Unknown component: {name!r}")
    return user_data_dir() / "components" / name


def get_resource_path(relative_name: str) -> Path:
    """Find a resource file (icon, etc.) across source & frozen modes."""
    if hasattr(sys, "_MEIPASS"):
        p = Path(sys._MEIPASS) / "resources" / relative_name
        if p.is_file():
            return p

    candidates = [
        app_dir() / "_internal" / "resources" / relative_name,
        app_dir() / "_internal" / "docforge" / "resources" / relative_name,
        app_dir() / "resources" / relative_name,
        app_dir() / "docforge" / "resources" / relative_name,
        Path(__file__).resolve().parents[1] / "resources" / relative_name,
    ]
    for c in candidates:
        if c.is_file():
            return c
    return candidates[0]


def find_bundled_pandoc() -> Path | None:
    """Resolve one copy: explicit override, bundle, private root, then system."""
    env_p = os.environ.get("PYPANDOC_PANDOC")
    if env_p:
        return Path(env_p)

    pandoc_bin = "pandoc.exe" if sys.platform == "win32" else "pandoc"
    base = app_dir()
    candidates = [
        base / "bin" / pandoc_bin,
        base / pandoc_bin,
    ]
    if hasattr(sys, "_MEIPASS"):
        candidates.insert(0, Path(sys._MEIPASS) / "bin" / pandoc_bin)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    candidates = [component_dir("pandoc") / pandoc_bin]
    if sys.platform == "win32":
        local_app_data = os.getenv("LOCALAPPDATA", "")
        if local_app_data:
            candidates.append(Path(local_app_data) / "Pandoc" / "pandoc.exe")
        for variable, default in (("ProgramFiles", r"C:\Program Files"),
                                  ("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            candidates.append(Path(os.getenv(variable, default)) / "Pandoc" / "pandoc.exe")

    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue

    system_pandoc = shutil.which("pandoc")
    if system_pandoc:
        return Path(system_pandoc)

    return None


def init_runtime_environment() -> None:
    """Early initialization of runtime paths and environment."""
    find_bundled_pandoc()
    # Playwright retains its default shared cache; our resolver prefers a private
    # compatible revision without changing another project's browser environment.


def path_key(path: str | Path) -> str:
    """Canonical spelling for reservations, including Windows case and junctions."""
    return os.path.normcase(str(Path(path).resolve()))


def unique_path(path: str | Path, taken: set[str] | None = None) -> Path:
    """Return a path that doesn't exist yet: <name>-2, <name>-3 and so on.

    Works for both files and directories (a directory has an empty suffix).
    `taken` additionally excludes names already reserved elsewhere — a batch
    run uses it so two jobs can't claim the same free name.
    """
    reserved = {path_key(p) for p in taken or ()}

    def free(p: Path) -> bool:
        return not os.path.lexists(p) and path_key(p) not in reserved

    p = Path(path)
    if free(p):
        return p
    parent, stem, suffix = p.parent, p.stem, p.suffix
    for n in itertools.count(2):
        candidate = parent / f"{stem}-{n}{suffix}"
        if free(candidate):
            return candidate
    raise RuntimeError("unreachable")  # itertools.count is infinite


def same_file(a: str | Path, b: str | Path) -> bool:
    """True if both paths point at the same file.

    The comparison tolerates different spellings of one path (slashes, case,
    relative parts); samefile additionally catches hard links.
    """
    pa, pb = Path(a), Path(b)
    try:
        if pa.exists() and pb.exists():
            return pa.samefile(pb)
    except OSError:
        pass
    return path_key(pa) == path_key(pb)
