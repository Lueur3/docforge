"""Runtime lookup must use the packaged Pandoc without a system installation."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docforge.core import paths


class TestBundledPandoc(unittest.TestCase):
    def test_pyinstaller_internal_binary_without_path(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            binary = root / "_internal" / "bin" / "pandoc.exe"
            binary.parent.mkdir(parents=True)
            binary.touch()
            with (
                patch.dict(os.environ, {}, clear=True),
                patch.object(paths.sys, "platform", "win32"),
                patch.object(paths.sys, "_MEIPASS", str(root / "_internal"), create=True),
                patch.object(paths, "app_dir", return_value=root),
                patch.object(paths.shutil, "which", return_value=None),
            ):
                self.assertEqual(paths.find_bundled_pandoc(), binary)
                self.assertNotIn("PYPANDOC_PANDOC", os.environ)

    def test_explicit_override_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "pandoc.exe"
            binary.touch()
            with patch.dict(os.environ, {"PYPANDOC_PANDOC": str(binary)}, clear=True):
                self.assertEqual(paths.find_bundled_pandoc(), binary)


if __name__ == "__main__":
    unittest.main()
