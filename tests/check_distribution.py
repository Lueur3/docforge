"""Verify the installer and portable ZIP against the freshly built directory."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from check_webview2 import digest, verify_bundle


def verify_distribution(dist: Path) -> dict:
    root = dist / "DocForge"
    build = verify_bundle(root / "DocForge.exe", Path(__file__).resolve().parents[1])
    version = build["version"]
    setup = dist / f"DocForge-Setup-{version}.exe"
    archive = dist / f"DocForge-Portable-{version}.zip"
    if not setup.is_file() or not setup.stat().st_size:
        raise RuntimeError(f"Missing or empty installer: {setup}")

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
