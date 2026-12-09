"""Read-only installed MiKTeX resource check with isolated config/data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch


def snapshot(roots):
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
            for root in roots for path in root.rglob("*.ini") if path.is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--pandoc", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    root = args.artifacts.resolve()
    root.mkdir(parents=True, exist_ok=True)
    config_roots = [Path(os.environ["APPDATA"]) / "MiKTeX",
                    Path(os.environ["LOCALAPPDATA"]) / "MiKTeX", args.install]
    before = snapshot(config_roots)
    executable = args.install / "miktex/bin/x64/xelatex.exe"
    binary_before = hashlib.sha256(executable.read_bytes()).hexdigest()
    with patch.dict(os.environ, {
        "APPDATA": str(root / "roaming"), "LOCALAPPDATA": str(root / "local"),
        "DOCFORGE_DATA": str(root / "data"), "TEMP": str(root), "TMP": str(root),
        "MIKTEX_USERCONFIG": str(root / "miktex/config"), "MIKTEX_USERDATA": str(root / "miktex/data"),
        "MIKTEX_USERINSTALL": str(args.install), "PYPANDOC_PANDOC": str(args.pandoc),
        "PATH": str(Path(os.environ["SystemRoot"]) / "System32") + os.pathsep + str(executable.parent),
    }):
        from docforge.core.components import probe_latex
        status = probe_latex()
    result = {"component": status, "config_ini_unchanged": before == snapshot(config_roots),
              "ini_files_checked": len(before),
              "engine_unchanged": binary_before == hashlib.sha256(executable.read_bytes()).hexdigest()}
    (root / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["config_ini_unchanged"] and result["engine_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
