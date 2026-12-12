"""B06: provenance is explicit, health checks must exercise capabilities."""
import importlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from docforge.core import chromium, components, ffmpeg, installer, latex, paths


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.env = patch.dict(os.environ, {"DOCFORGE_DATA": str(self.root / "data")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def entry(self, name="ffmpeg"):
        binary = paths.component_dir(name) / (name + ".exe")
        binary.parent.mkdir(parents=True, exist_ok=True)
        binary.write_bytes(b"test component")
        return binary

    def receipt(self, name, entry):
        return components.record_install(name, entry, version="1.0", source="https://example.org/component.zip")

    def test_detection_does_not_adopt_existing_private_files(self):
        binary = self.entry()
        self.assertEqual(components.ownership("ffmpeg", binary)["ownership"], "unknown")
        self.assertFalse((binary.parent / components.RECEIPT).exists())

    def test_explicit_receipt_survives_reload(self):
        binary = self.entry()
        receipt = self.receipt("ffmpeg", binary)
        importlib.reload(components)
        info = components.ownership("ffmpeg", binary)
        self.assertEqual(info["ownership"], "managed")
        self.assertEqual(info["install_id"], receipt["install_id"])
        self.assertEqual(info["source"], receipt["source"])

    def test_changed_binary_invalidates_ownership(self):
        binary = self.entry()
        self.receipt("ffmpeg", binary)
        binary.write_bytes(b"replacement")
        self.assertEqual(components.ownership("ffmpeg", binary)["ownership"], "unknown")

    def test_another_app_copy_cannot_claim_private_install(self):
        binary = self.entry()
        self.receipt("ffmpeg", binary)
        with patch.object(components, "app_dir", return_value=self.root / "other-app"):
            self.assertEqual(components.ownership("ffmpeg", binary)["ownership"], "unknown")

    def test_initial_state_does_not_wait_for_probes(self):
        from docforge.api import Api
        api = Api()
        with patch.object(components, "check_components", side_effect=AssertionError("unexpected probe")):
            self.assertTrue(api.get_initial_state()["components"]["checking"])
        api.shutdown()

    def test_close_waits_for_frontend_to_receive_probe_result(self):
        from docforge.api import Api
        pending = threading.Event()
        destroyed = threading.Event()
        callbacks = []

        class Window:
            def evaluate_js(self, code, callback):
                callbacks.append(callback)
                pending.set()

            def destroy(self):
                destroyed.set()

        api = Api()
        api.set_window(Window())
        api.take_incoming_files()
        self.assertFalse(api.on_closing())
        self.assertTrue(pending.wait(2))
        self.assertFalse(destroyed.is_set())
        callbacks[0](None)
        self.assertTrue(destroyed.wait(2))

    def test_frozen_package_version_uses_normalized_distribution_name(self):
        manifest = self.root / "build-manifest.json"
        manifest.write_text(json.dumps({"packages": {"pymupdf": "2.2"}}))
        with patch.object(components.metadata, "version", side_effect=components.metadata.PackageNotFoundError), \
             patch.object(components.sys, "_MEIPASS", str(self.root), create=True):
            self.assertEqual(components._version("PyMuPDF"), "2.2")

    def test_corrupt_or_misdirected_receipts_never_claim_ownership(self):
        binary = self.entry()
        original = self.receipt("ffmpeg", binary)
        marker = binary.parent / components.RECEIPT
        variants = [[], {**original, "root": str(self.root)}, {**original, "entry": "../other.exe"},
                    {**original, "component": "chromium"}, {**original, "source": "file:///x"},
                    {**original, "install_id": None}, {**original, "sha256": "0" * 64}]
        for receipt in variants:
            with self.subTest(receipt=receipt):
                marker.write_text(json.dumps(receipt))
                self.assertEqual(components.ownership("ffmpeg", binary)["ownership"], "unknown")

    def test_cannot_record_external_entry(self):
        external = self.root / "external.exe"
        external.write_bytes(b"external")
        with self.assertRaises(ValueError):
            self.receipt("ffmpeg", external)

    @unittest.skipUnless(os.name == "nt", "Windows junction boundary")
    def test_junction_cannot_claim_external_component(self):
        external = self.root / "external"
        external.mkdir()
        (external / "ffmpeg.exe").write_bytes(b"external")
        own = paths.component_dir("ffmpeg")
        own.parent.mkdir(parents=True)
        subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(own), str(external)],
                       check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        with self.assertRaises(ValueError):
            self.receipt("ffmpeg", own / "ffmpeg.exe")
        self.assertEqual(components.ownership("ffmpeg", own / "ffmpeg.exe")["ownership"], "unknown")
        self.assertEqual((external / "ffmpeg.exe").read_bytes(), b"external")

    def test_explicit_pandoc_override_and_private_priority(self):
        own = self.entry("pandoc")
        with patch.dict(os.environ, {"PYPANDOC_PANDOC": ""}), \
             patch.object(paths, "app_dir", return_value=self.root / "app"), \
             patch.object(paths.sys, "_MEIPASS", str(self.root / "none"), create=True), \
             patch.object(paths.shutil, "which", return_value="external.exe"):
            self.assertEqual(paths.find_bundled_pandoc(), own)
            with patch.dict(os.environ, {"PYPANDOC_PANDOC": str(self.root / "missing.exe")}):
                self.assertEqual(paths.find_bundled_pandoc(), self.root / "missing.exe")

    def test_broken_private_ffmpeg_is_not_silently_replaced_by_system(self):
        own = self.entry()
        with patch.object(ffmpeg.shutil, "which", return_value="external.exe"):
            self.assertEqual(ffmpeg.find_ffmpeg(), str(own))
            self.assertEqual(components.probe_ffmpeg()["status"], "broken")

    def test_frozen_flag_is_not_core_readiness(self):
        with patch.object(installer, "is_frozen", return_value=True), \
             patch.object(components, "probe_markitdown", return_value={"status": "broken"}):
            self.assertFalse(installer.markitdown_installed())
            self.assertFalse(installer.core_ready())

    def test_missing_model_is_broken_even_when_package_imports(self):
        with patch("markitdown.MarkItDown", side_effect=FileNotFoundError("model.onnx")):
            result = components.probe_markitdown()
        self.assertEqual(result["status"], "broken")
        self.assertIn("model.onnx", result["detail"])

    def test_pandoc_version_without_conversion_is_not_ready(self):
        binary = self.entry("pandoc")
        with patch.object(components.pandoc, "get_pandoc_path", return_value=str(binary)), \
             patch.object(components, "_run", side_effect=[b"pandoc 3.10\n", b""]):
            self.assertEqual(components.probe_pandoc()["status"], "broken")

    def test_expected_chromium_revision_only_and_private_priority(self):
        shared = self.root / "cache/chromium-1255/chrome-win64/chrome.exe"
        browser_type = SimpleNamespace(executable_path=str(shared))
        other = paths.component_dir("chromium") / "chromium-0000/chrome-win64/chrome.exe"
        other.parent.mkdir(parents=True)
        other.touch()
        self.assertEqual(chromium.executable_path(browser_type), shared)
        own = paths.component_dir("chromium") / "chromium-1255/chrome-win64/chrome.exe"
        own.parent.mkdir(parents=True)
        own.touch()
        self.assertEqual(chromium.executable_path(browser_type), own)

    def test_chromium_wrong_version_is_rejected(self):
        from unittest.mock import MagicMock
        browser_type = MagicMock(executable_path=str(self.root / "chromium-1255/chrome.exe"))
        browser_type.launch.return_value.version = "1.0"
        with self.assertRaisesRegex(RuntimeError, "expects Chromium"):
            chromium.launch(browser_type)
        browser_type.launch.return_value.close.assert_called_once()

    def test_latex_version_without_pdf_resources_is_broken(self):
        binary = self.entry("miktex")
        with patch.object(latex, "find_pdf_engine", return_value=str(binary)), \
             patch.object(components.pandoc, "get_pandoc_path", return_value="pandoc"), \
             patch.object(components, "_run", side_effect=[b"MiKTeX 25\n", RuntimeError("missing fancyvrb.sty")]):
            result = components.probe_latex()
        self.assertEqual(result["status"], "broken")
        self.assertIn("fancyvrb.sty", result["detail"])

    def test_latex_private_engine_precedes_path(self):
        binary = paths.component_dir("miktex") / "miktex/bin/x64/xelatex.exe"
        binary.parent.mkdir(parents=True)
        binary.touch()
        with patch.object(latex.shutil, "which", return_value="external.exe"):
            self.assertEqual(latex.find_pdf_engine(), str(binary))

    def test_shared_browser_cache_never_becomes_owned(self):
        binary = self.root / "ms-playwright/chromium-1255/chrome.exe"
        binary.parent.mkdir(parents=True)
        binary.touch()
        self.assertEqual(components.ownership("chromium", binary)["ownership"], "unknown")

    def test_probe_timeout_reaps_process(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            components._run([sys.executable, "-c", "import time; time.sleep(60)"], timeout=.15)


if __name__ == "__main__":
    unittest.main()
