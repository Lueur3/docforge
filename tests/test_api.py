"""Unit tests for the new pywebview API bridge."""
import os
import tempfile
import unittest
from pathlib import Path

from docforge import settings
from docforge.api import Api
from docforge.core.batch import Job
from docforge.core import conflicts, scanner


class TestApi(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        os.environ["DOCFORGE_DATA"] = self.tmp_dir.name
        settings._CACHE = None
        self.api = Api()

    def tearDown(self):
        settings._CACHE = None
        os.environ.pop("DOCFORGE_DATA", None)
        self.tmp_dir.cleanup()

    def test_initial_state(self):
        state = self.api.get_initial_state()
        self.assertIn("language", state)
        self.assertIn("formats", state)
        self.assertIn("presets", state)
        self.assertIn("components", state)
        self.assertIn("recent", state)
        self.assertIn("translations", state)
        self.assertGreater(len(state["formats"]), 5)
        self.assertIn("md", [f["ext"] for f in state["formats"]])

    def test_compute_output_path(self):
        # Single file
        res = self.api.compute_output_path(["C:/path/file.docx"], "pandoc", "pdf")
        self.assertFalse(res["is_dir"])
        self.assertTrue(res["path"].endswith(".pdf"))

        # Batch
        res_batch = self.api.compute_output_path(["C:/path/a.docx", "C:/path/b.docx"], "pandoc", "md")
        self.assertTrue(res_batch["is_dir"])

        # Images single
        res_img = self.api.compute_output_path(["C:/path/doc.docx"], "images")
        self.assertTrue(res_img["is_dir"])
        self.assertTrue(res_img["path"].endswith("_images"))

    def test_preview_uses_job_names_and_retains_batch_folder(self):
        root = Path(self.tmp_dir.name)
        sources = [root / "отчёт.1.docx", root / "report.pptx"]
        for path in sources:
            path.touch()
        paths = list(map(str, sources))
        dest = str(root / "results")
        for tab, ext in (("images", ""), ("markitdown", "md"), ("pandoc", "pdf")):
            with self.subTest(tab=tab):
                preview = self.api.compute_output_path(paths, tab, ext, dest)
                jobs = self.api._prepare_jobs(paths, dest, ext, tab == "images", "ask")["jobs"]
                self.assertEqual(preview["path"], dest)
                self.assertEqual(preview["names"], [Path(job.output_path).name for job in jobs])
                last = self.api.compute_output_path(paths[:1], tab, ext, dest)
                self.assertEqual(last["path"], jobs[0].output_path)
                self.assertEqual(last["is_dir"], tab == "images")

    def test_conflicts_detection(self):
        job1 = Job("C:/test/a.docx", "C:/test/a.docx")
        safe, skipped_self, existing = conflicts.check_conflicts([job1])
        self.assertEqual(len(safe), 0)
        self.assertEqual(skipped_self, 1)

    def test_scanner_and_summary(self):
        summary = scanner.summarize(["C:/a.docx", "C:/b.docx"])
        self.assertIn("2", summary)
        self.assertIn("a.docx", summary)

    def test_browse_files_mock(self):
        class MockWindow:
            def create_file_dialog(self, dialog_type, directory, allow_multiple, file_types):
                return ["C:/test/sample.docx"]

        self.api.set_window(MockWindow())
        paths = self.api.browse_files("pandoc")
        self.assertEqual(paths, ["C:/test/sample.docx"])

    def test_browse_output_mock(self):
        class MockWindow:
            def create_file_dialog(self, dialog_type, directory, save_filename=None, file_types=None):
                return "C:/test/out.pdf"

        self.api.set_window(MockWindow())
        path = self.api.browse_output("C:/test/out.pdf", is_dir=False, ext="pdf")
        self.assertEqual(path, "C:/test/out.pdf")

    def test_presets_lifecycle(self):
        data = {
            "format": "pdf",
            "toc": True,
            "number_sections": True,
            "highlight": "zenburn",
            "engine": "chromium",
            "margin": "1.5cm",
        }
        res = self.api.save_preset("TestPresetUnit", data)
        self.assertEqual(res["status"], "ok")

        state = self.api.get_initial_state()
        self.assertIn("TestPresetUnit", state["presets"])

        del_res = self.api.delete_preset("TestPresetUnit")
        self.assertEqual(del_res["status"], "ok")

    def test_pandoc_options(self):
        from docforge.core.pandoc import PandocOptions

        # Direct canonical initialization
        o1 = PandocOptions(writer="html", standalone=True, toc=True, pdf_engine="chromium")
        self.assertEqual(o1.writer, "html")
        self.assertTrue(o1.standalone)
        self.assertTrue(o1.toc)
        self.assertEqual(o1.pdf_engine, "chromium")
        self.assertFalse(o1.is_pdf)

        # Keyword compatibility initialization (format & engine aliases)
        o2 = PandocOptions(format="html", engine="chromium", toc=False)
        self.assertEqual(o2.writer, "html")
        self.assertTrue(o2.standalone)
        self.assertEqual(o2.pdf_engine, "chromium")

        # Extension-to-writer mapping & PDF engine check
        o3 = PandocOptions(format="pdf", engine="latex")
        self.assertEqual(o3.writer, "pdf")
        self.assertEqual(o3.pdf_engine, "latex")
        self.assertTrue(o3.is_pdf)
        self.assertTrue(o3.is_heavy)

        o4 = PandocOptions(format="md")
        self.assertEqual(o4.writer, "markdown")
        self.assertFalse(o4.standalone)

    def test_start_pandoc_wiring(self):
        from unittest.mock import patch

        input_file = Path(self.tmp_dir.name) / "test.md"
        input_file.write_text("# Hello World", encoding="utf-8")
        target_file = Path(self.tmp_dir.name) / "test.docx"

        with patch("docforge.core.pandoc.convert") as mock_convert:
            options = {
                "toc": True,
                "number_sections": False,
                "highlight": "zenburn",
                "engine": "chromium",
                "margin": "2cm",
            }
            res = self.api.start_pandoc(
                input_paths=[str(input_file)],
                output_format="docx",
                output_target=str(target_file),
                options=options,
                conflict_mode="ask",
            )
            self.assertEqual(res["status"], "started")
            self.assertEqual(res["total"], 1)

            # Wait for runner thread to finish
            if self.api._runner:
                self.api._runner.join(timeout=2.0)
            self.assertTrue(mock_convert.called)
            args, _ = mock_convert.call_args
            opts_passed = args[2]
            self.assertEqual(opts_passed.writer, "docx")
            self.assertFalse(opts_passed.standalone)
            self.assertTrue(opts_passed.toc)
            self.assertEqual(opts_passed.highlight, "zenburn")

    def test_prepare_jobs_simplification(self):
        f1 = Path(self.tmp_dir.name) / "doc1.docx"
        f2 = Path(self.tmp_dir.name) / "doc2.docx"
        f1.touch()
        f2.touch()

        # Single file
        res_single = self.api._prepare_jobs([str(f1)], str(Path(self.tmp_dir.name) / "out.pdf"), "pdf", False, "ask")
        self.assertEqual(res_single["status"], "ok")
        self.assertEqual(len(res_single["jobs"]), 1)
        self.assertEqual(res_single["jobs"][0].output_path, str(Path(self.tmp_dir.name) / "out.pdf"))

        # Batch files
        res_batch = self.api._prepare_jobs([str(f1), str(f2)], self.tmp_dir.name, "pdf", False, "ask")
        self.assertEqual(res_batch["status"], "ok")
        self.assertEqual(len(res_batch["jobs"]), 2)
        self.assertTrue(res_batch["jobs"][0].output_path.endswith("doc1.pdf"))
        self.assertTrue(res_batch["jobs"][1].output_path.endswith("doc2.pdf"))

        # Images tab batch
        res_img_batch = self.api._prepare_jobs([str(f1), str(f2)], self.tmp_dir.name, "", True, "ask")
        self.assertEqual(res_img_batch["status"], "ok")
        self.assertTrue(res_img_batch["jobs"][0].output_path.endswith("doc1_images"))

    def test_winintegration_non_windows_guard(self):
        from unittest.mock import patch
        from docforge.core import winintegration as wi

        with patch("sys.platform", "linux"):
            self.assertFalse(wi.context_menu_installed(".docx"))
            self.assertFalse(wi.sendto_installed())
            # Ensure no exceptions raised
            wi.install_context_menu([".docx"])
            wi.update_context_menu_label([".docx"])
            wi.uninstall_context_menu([".docx"])
            wi.install_sendto()
            wi.uninstall_sendto()


if __name__ == "__main__":
    unittest.main()
