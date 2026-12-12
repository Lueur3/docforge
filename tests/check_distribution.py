"""Verify the installer and portable ZIP against the freshly built directory."""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from zipfile import ZipFile

import pefile

from check_webview2 import digest, verify_bundle

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))


def verify_licenses(root: Path) -> int:
    from build_licenses import license_files

    count = 0
    for source, relative in license_files():
        target = root / relative
        if not target.is_file() or not target.stat().st_size or digest(target) != digest(source):
            raise RuntimeError(f"Missing or changed notice: {relative}")
        count += 1
    for name in ("COPYRIGHT.txt", "COPYING.rtf"):
        path = root / "_internal/licenses/pandoc" / name
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"Missing or empty Pandoc license file: {name}")
    return count + 2


def verify_icons(root: Path, setup: Path) -> int:
    """Compare every ICO image with the packaged icon and both PE resources."""
    icon = (SOURCE / "docforge/resources/app.ico").read_bytes()
    if (root / "_internal/resources/app.ico").read_bytes() != icon:
        raise RuntimeError("Explorer icon differs from source")
    reserved, kind, count = struct.unpack_from("<HHH", icon)
    if (reserved, kind) != (0, 1) or not count:
        raise RuntimeError("Invalid source icon")
    frames = []
    for index in range(count):
        size, offset = struct.unpack_from("<II", icon, 6 + index * 16 + 8)
        if not size or offset + size > len(icon):
            raise RuntimeError("Invalid icon frame")
        frames.append(icon[offset:offset + size])
    for path in (root / "DocForge.exe", setup):
        with pefile.PE(str(path), fast_load=True) as pe:
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
            embedded = set()
            for group in pe.DIRECTORY_ENTRY_RESOURCE.entries:
                if group.id == pefile.RESOURCE_TYPE["RT_ICON"]:
                    for entry in group.directory.entries:
                        for language in entry.directory.entries:
                            data = language.data.struct
                            embedded.add(pe.get_data(data.OffsetToData, data.Size))
            if not embedded.issuperset(frames):
                raise RuntimeError(f"Missing or changed icon frame in {path.name}")
    return count


def verify_distribution(dist: Path) -> dict:
    root = dist / "DocForge"
    build = verify_bundle(root / "DocForge.exe", SOURCE)
    build["license_files"] = verify_licenses(root)
    version = build["version"]
    setup = dist / f"DocForge-Setup-{version}.exe"
    archive = dist / f"DocForge-Portable-{version}.zip"
    if not setup.is_file() or not setup.stat().st_size:
        raise RuntimeError(f"Missing or empty installer: {setup}")
    build["icon_frames"] = verify_icons(root, setup)

    files = {path.relative_to(root).as_posix(): path for path in root.rglob("*") if path.is_file()}
    count = len(files)
    with ZipFile(archive) as bundle:
        for item in bundle.infolist():
            if item.is_dir():
                continue
            name = item.filename.replace("\\", "/")
            source = files.pop(name, None)
            if source is None:
                raise RuntimeError(f"Unexpected or duplicate ZIP entry: {name}")
            with bundle.open(item) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest(source):
                    raise RuntimeError(f"ZIP content differs from build: {name}")
    if files:
        raise RuntimeError(f"Missing ZIP entry: {next(iter(files))}")
    return {**build, "files": count, "setup_sha256": digest(setup), "zip_sha256": digest(archive)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=Path("dist"))
    print(json.dumps(verify_distribution(parser.parse_args().dist), indent=2))
