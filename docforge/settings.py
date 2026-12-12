"""Persistent UI settings (stored in APPDATA/DocForge/settings.json)."""
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

from docforge.core.paths import user_data_dir

log = logging.getLogger(__name__)

RECENT_LIMIT = 10
_CACHE: dict[str, Any] | None = None
_WRITE_LOCK = threading.RLock()


def _settings_file() -> Path:
    return user_data_dir() / "settings.json"


# QSettings stored groups as registry subkeys and the style as a combo-box index.
# Keep the old order independent of the current UI.
_QT_STYLES = ("", "pygments", "tango", "kate", "monochrome", "breezedark",
              "espresso", "zenburn", "haddock", "--no-highlight")
_QT_KEYS = {
    "ui": ("language",),
    "paths": ("last_dir",),
    "recent": ("markitdown", "pandoc", "images"),
    "markitdown": ("extract_images",),
    "pandoc": ("format", "toc", "numsec", "highlight", "engine", "margin", "presets"),
}


def _migrate_from_registry(data: dict[str, Any]) -> None:
    """Import missing Qt preferences once, without modifying an older installation."""
    import winreg

    # Keep only an empty receipt after explicit data removal, so that reinstalling
    # cannot bring back the deleted history and presets from the Qt registry.
    receipt = user_data_dir() / ".qt-imported"
    if receipt.exists():
        return
    legacy = {}
    for group, names in _QT_KEYS.items():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\DocForge\DocForge\{group}") as key:
                for name in names:
                    try:
                        value, kind = winreg.QueryValueEx(key, name)
                    except FileNotFoundError:
                        continue
                    if kind not in (winreg.REG_SZ, winreg.REG_DWORD):
                        continue
                    if name == "highlight" and isinstance(value, int):
                        if not 0 <= value < len(_QT_STYLES):
                            continue
                        value = _QT_STYLES[value]
                    if name == "numsec":
                        name = "number_sections"
                    legacy[f"{group}/{name}"] = value
        except FileNotFoundError:
            continue
        except OSError as error:
            log.warning("Ошибка чтения настроек Qt: %s", error)
            return
    if legacy:
        merged = legacy | data
        if merged != data:
            _save_settings(merged)
            data.update(merged)
        receipt.touch()
        log.info("Импорт настроек Qt завершён")


def _load_settings() -> dict[str, Any]:
    global _CACHE
    if _CACHE is not None:
        return _CACHE

    path = _settings_file()
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError("Settings root must be an object")
        except Exception as e:
            log.warning("Ошибка чтения %s: %s", path, e)
            _CACHE = {}
            return _CACHE
    if sys.platform == "win32" and not os.getenv("DOCFORGE_DATA"):
        _migrate_from_registry(data)

    _CACHE = data
    return _CACHE


def _save_settings(data: dict[str, Any]) -> None:
    path = _settings_file()
    try:
        tmp_path = path.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        for attempt in range(5):
            try:
                tmp_path.replace(path)
                break
            except PermissionError:
                # Windows readers/scanners may briefly hold the destination without delete sharing.
                if attempt == 4:
                    raise
                time.sleep(0.02 * (attempt + 1))
    except Exception as e:
        log.warning("Ошибка сохранения %s: %s", path, e)
        raise


def get_bool(key: str, default: bool) -> bool:
    val = _load_settings().get(key)
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        return val.lower() in ("1", "true", "yes", "on")
    return default


def get_str(key: str, default: str = "") -> str:
    val = _load_settings().get(key)
    if val is None:
        return default
    return str(val)


def put(key: str, value: Any) -> None:
    put_many({key: value})


def put_many(values: dict[str, Any]) -> None:
    """Save one UI snapshot without concurrent bridge calls sharing a temp file."""
    global _CACHE
    with _WRITE_LOCK:
        data = dict(_load_settings())
        data.update(values)
        _save_settings(data)
        _CACHE = data


def last_dir() -> str:
    return get_str("paths/last_dir", "")


def remember_dir(path: str) -> None:
    """Remember the folder of the chosen file for the next Browse dialog."""
    if path:
        put("paths/last_dir", str(Path(path).parent))


def get_json(key: str, default: Any) -> Any:
    """Read a JSON-encoded value or direct object; falls back to default on bad data."""
    val = _load_settings().get(key)
    if val is None:
        return default
    if isinstance(val, (dict, list)):
        return val
    if isinstance(val, str):
        if not val:
            return default
        try:
            return json.loads(val)
        except ValueError:
            log.warning("Настройки: повреждённое значение %s, используется значение по умолчанию", key)
            return default
    return default


def put_json(key: str, value: Any) -> None:
    put(key, value)


def get_recent(scope: str) -> list[list[str]]:
    """Recent selections for one tab: a list of file lists, newest first."""
    data = get_json(f"recent/{scope}", [])
    if not isinstance(data, list):
        return []
    return [entry for entry in data if isinstance(entry, list) and entry]


def push_recent(scope: str, paths: list[str]) -> None:
    """Record a selection, moving a repeat to the top and trimming the tail."""
    if not paths:
        return
    entries = [e for e in get_recent(scope) if e != paths]
    entries.insert(0, list(paths))
    put_json(f"recent/{scope}", entries[:RECENT_LIMIT])
