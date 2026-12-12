"""Regression coverage for batch target planning and preservation of sources."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from docforge import settings
from docforge.api import Api
from docforge.core.batch import Job
from docforge.core.conflicts import apply_unique_names, check_conflicts
from docforge.core.paths import same_file, unique_path


class BatchPathsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"DOCFORGE_DATA": str(self.root / "profile")})
        self.env.start()
        settings._CACHE = None
        self.api = Api()

    def tearDown(self):
        if self.api._runner:
            self.api._runner.join(10)
        settings._CACHE = None
        self.env.stop()
        self.temp.cleanup()

    def source(self, name, content="# Original\n"):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return str(p)

    def prepare(self, inputs, target, mode="ask", ext="html", is_dir=False):
        return self.api._prepare_jobs(inputs, str(target), ext, is_dir, mode)

    def test_duplicate_future_results_prompt_before_start(self):
        inputs = [self.source("a/doc.md"), self.source("b/doc.md")]
        result = self.prepare(inputs, self.root / "out")
        self.assertEqual(result["status"], "conflict")
        self.assertEqual(result["existing_count"], 1)
        self.assertIsNone(self.api._runner)
        self.assertFalse((self.root / "out").exists())

    def test_both_policies_reserve_original_names_before_alternatives(self):
        inputs = [self.source("a/doc.md"), self.source("b/doc.md"), self.source("c/doc-2.md")]
        for mode in ("rename", "overwrite"):
            with self.subTest(mode=mode):
                result = self.prepare(inputs, self.root / "out", mode)
                self.assertEqual(result["status"], "ok")
                self.assertEqual([Path(j.output_path).name for j in result["jobs"]],
                                 ["doc.html", "doc-3.html", "doc-2.html"])

    def test_existing_result_needs_choice_and_rename_does_not_replace(self):
        source = self.source("in.md")
        target = Path(self.source("result.html", "KEEP"))
        self.assertEqual(self.prepare([source], target)["status"], "conflict")
        rename = self.prepare([source], target, "rename")["jobs"][0]
        overwrite = self.prepare([source], target, "overwrite")["jobs"][0]
        self.assertEqual(Path(rename.output_path).name, "result-2.html")
        self.assertEqual(overwrite.output_path, str(target))
        self.assertEqual(target.read_text(), "KEEP")

    def test_every_policy_protects_same_source_and_hardlinks(self):
        source = self.source("source.md")
        link = self.root / "alias.md"
        os.link(source, link)
        for target in (source, str(link)):
            for mode in ("ask", "rename", "overwrite"):
                with self.subTest(target=target, mode=mode):
                    result = self.prepare([source], target, mode, ext="md")
                    self.assertEqual(result["status"], "error")
                    self.assertEqual(result["skipped"][0]["reason"], "source")
        self.assertEqual(Path(source).read_text(), "# Original\n")

    def test_output_cannot_replace_another_input(self):
        inputs = [self.source("doc.md"), self.source("doc.html", "PROTECTED")]
        result = self.prepare(inputs, self.root, "overwrite")
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["skipped"]), 2)
        self.assertEqual(Path(inputs[1]).read_text(), "PROTECTED")

    def test_missing_input_keeps_original_batch_folder(self):
        source = self.source("in.md")
        missing = str(self.root / "removed.md")
        for is_dir, name in ((False, "in.html"), (True, "in_images")):
            with self.subTest(is_dir=is_dir):
                result = self.prepare([source, missing], self.root / "out", is_dir=is_dir)
                self.assertEqual(result["jobs"][0].output_path, str(self.root / "out" / name))
                self.assertEqual(result["skipped"][0]["input_path"], missing)
                self.assertEqual(result["skipped"][0]["reason"], "missing")

    def test_all_missing_inputs_have_explicit_results(self):
        for inputs in ([str(self.root / "missing.md")],
                       [str(self.root / "a.md"), str(self.root / "b.md")]):
            result = self.prepare(inputs, self.root / "out")
            self.assertEqual(result["status"], "error")
            self.assertEqual(len(result["skipped"]), len(inputs))

    def test_image_directories_share_collision_policy(self):
        inputs = [self.source("a/doc.pdf"), self.source("b/doc.pdf")]
        self.assertEqual(self.prepare(inputs, self.root / "out", is_dir=True)["status"], "conflict")
        result = self.prepare(inputs, self.root / "out", "overwrite", is_dir=True)
        self.assertEqual([Path(j.output_path).name for j in result["jobs"]], ["doc_images", "doc_images-2"])

    def test_empty_image_directory_is_reusable_but_source_container_is_not(self):
        source = self.source("input.pdf")
        empty = self.root / "empty"
        empty.mkdir()
        self.assertEqual(self.prepare([source], empty, is_dir=True)["jobs"][0].output_path, str(empty))
        result = self.prepare([source], self.root, "overwrite", is_dir=True)
        self.assertEqual(result["status"], "error")

    def test_wrong_output_kind_gets_a_free_name_even_with_overwrite(self):
        source = self.source("input.md")
        directory = self.root / "result.html"
        directory.mkdir()
        self.assertEqual(self.prepare([source], directory)["status"], "conflict")
        result = self.prepare([source], directory, "overwrite")
        self.assertEqual(Path(result["jobs"][0].output_path).name, "result-2.html")
        self.assertTrue(directory.is_dir())

    def test_hardlinked_results_do_not_share_writes(self):
        first = self.source("out/a.html")
        second = self.root / "out/b.html"
        os.link(first, second)
        jobs = [Job(self.source("a.md"), first), Job(self.source("b.md"), str(second))]
        planned = apply_unique_names(jobs, overwrite=True)
        self.assertFalse(same_file(planned[0].output_path, planned[1].output_path))

    def test_media_folders_participate_in_conflict_detection_and_renaming(self):
        source = self.source("input.html")
        target = self.root / "result.md"
        self.source("result_media/image1.png", "KEEP")
        self.source("result-2_media/image1.png", "KEEP SECOND")
        result = self.api._prepare_jobs([source], str(target), "md", False, "ask", media=True)
        self.assertEqual(result["status"], "conflict")
        result = self.api._prepare_jobs([source], str(target), "md", False, "rename", media=True)
        self.assertEqual(Path(result["jobs"][0].output_path).name, "result-3.md")
        self.assertEqual((self.root / "result_media/image1.png").read_text(), "KEEP")

    def test_media_output_cannot_contain_an_input(self):
        source = self.source("result_media/input.html")
        result = self.api._prepare_jobs([source], str(self.root / "result.md"), "md", False,
                                        "overwrite", media=True)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["skipped"][0]["reason"], "source")

    @unittest.skipUnless(os.name == "nt", "Windows path semantics")
    def test_windows_case_slashes_and_relative_segments(self):
        source = self.source("in.md")
        variant = source.upper().replace("\\", "/")
        self.assertEqual(self.prepare([source], variant, "overwrite")["status"], "error")
        target = self.root / "out" / "Name.html"
        jobs = [Job(source, str(target)), Job(source, str(target).upper().replace("\\", "/"))]
        self.assertEqual(len(check_conflicts(jobs)[2]), 1)
        self.assertEqual(unique_path(target, {str(target.parent / ".." / "out" / "NAME.HTML")}).name,
                         "Name-2.html")

    def test_real_pandoc_batch_repeated_without_losing_results(self):
        inputs = [self.source("a/doc.md", "# FIRST\n"), self.source("b/doc.md", "# SECOND\n")]
        target = self.root / "converted"
        self.assertEqual(self.api.start_pandoc(inputs, "html", str(target), {})["status"], "conflict")
        for expected in (("doc.html", "doc-2.html"), ("doc-3.html", "doc-4.html")):
            result = self.api.start_pandoc(inputs, "html", str(target), {}, "rename")
            self.assertEqual(result["status"], "started")
            self.api._runner.join(20)
            self.assertFalse(self.api._runner.is_alive())
            for name, marker in zip(expected, ("FIRST", "SECOND")):
                self.assertIn(marker, (target / name).read_text(encoding="utf-8"))
        self.assertEqual(Path(inputs[0]).read_text(), "# FIRST\n")
        self.assertEqual(Path(inputs[1]).read_text(), "# SECOND\n")


if __name__ == "__main__":
    unittest.main()
