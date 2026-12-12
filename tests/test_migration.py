"""Compatibility with the QSettings layout and the first WebView2 profiles."""
import json
import os
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from docforge import __version__, settings
from docforge.api import Api


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ, APPDATA=tmp.name, DOCFORGE_DATA=""))
        self.enterContext(patch.object(settings, "_CACHE", None))
        self.path = Path(tmp.name) / "DocForge" / "settings.json"
        self.path.parent.mkdir()

    def test_api_version_matches_package(self):
        self.path.write_text("{}", encoding="utf-8")
        self.assertEqual(Api().get_initial_state()["version"], __version__)

    @unittest.skipUnless(sys.platform == "win32", "QSettings registry backend")
    def test_read_native_groups_once(self):
        import winreg

        root = r"Software\DocForge\DocForge"
        values = {
            "ui": {"language": "ru"},
            "markitdown": {"extract_images": "false"},
            "pandoc": {"highlight": 3, "numsec": "true", "margin": "19mm",
                       "presets": json.dumps({"Архив": {"format": "docx", "toc": True}})},
            "recent": {"pandoc": '[["old.md"]]'},
        }

        def open_key(parent, name):
            full = name if parent == winreg.HKEY_CURRENT_USER else parent + "\\" + name
            if full == root:
                return nullcontext(root)
            if full.startswith(root + "\\") and full.split("\\")[-1] in values:
                return nullcontext(full)
            raise FileNotFoundError(full)

        def query(key, name):
            try:
                value = values[key.split("\\")[-1]][name]
            except KeyError:
                raise FileNotFoundError(name) from None
            return value, winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ

        self.path.write_text('{"pandoc/margin":"1in","ui/theme":"light"}', encoding="utf-8")
        with patch.object(winreg, "OpenKey", open_key), patch.object(winreg, "QueryValueEx", query):
            self.assertEqual(settings.get_str("ui/language"), "ru")
            self.assertEqual(settings.get_str("pandoc/margin"), "1in")
            self.assertEqual(settings.get_str("pandoc/highlight"), "kate")
            self.assertTrue(settings.get_bool("pandoc/number_sections", False))
            self.assertFalse(settings.get_bool("markitdown/extract_images", True))
            self.assertEqual(settings.get_recent("pandoc"), [["old.md"]])
            self.assertTrue(settings.get_json("pandoc/presets", {})["Архив"]["toc"])
            settings._CACHE = None
            self.path.unlink()  # Explicit data removal must not revive the old profile.
            self.assertEqual(settings.get_json("pandoc/presets", {}), {})

    def test_isolated_profile_does_not_import_host_settings(self):
        with patch.dict(os.environ, DOCFORGE_DATA=str(self.path.parent)), \
                patch.object(settings, "_migrate_from_registry") as migrate:
            self.assertEqual(settings.get_str("ui/language"), "")
            migrate.assert_not_called()
