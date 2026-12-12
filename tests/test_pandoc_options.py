"""B04 option propagation, component errors and actual document contents."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docforge import settings
from docforge.api import Api
from docforge.core import chromium, pandoc
from docforge.core.pandoc import PandocOptions


class PandocOptionsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "документ.md"
        self.source.write_text("# Проверка настроек\n\nТекст документа.\n\n## Подраздел\n\n```python\nprint(42)\n```\n", encoding="utf-8")
        self.env = patch.dict(os.environ, {"DOCFORGE_DATA": str(self.root / "data")})
        self.env.start()
        settings._CACHE = None
        self.api = Api()

    def tearDown(self):
        self.api.shutdown()
        settings._CACHE = None
        self.env.stop()
        self.temp.cleanup()

    def test_api_highlight_values_are_unique_strings(self):
        values = self.api.get_initial_state()["highlight_styles"]
        self.assertTrue(all(isinstance(v["label"], str) and isinstance(v["value"], str) for v in values))
        self.assertEqual(len(values), len({v["value"] for v in values}))
        self.assertIn("--no-highlight", [v["value"] for v in values])

    def test_missing_pandoc_has_friendly_error(self):
        with patch("docforge.core.paths.find_bundled_pandoc", return_value=None), \
             patch("shutil.which", return_value=None), \
             patch("pypandoc.get_pandoc_path", side_effect=OSError("missing")), \
             patch("os.path.isfile", return_value=False), \
             patch.object(Path, "is_file", return_value=False):
            with self.assertRaisesRegex(pandoc.PandocError, "pandoc|Pandoc"):
                pandoc.get_pandoc_path()

    def test_engine_alias_and_invalid_options(self):
        self.assertEqual(PandocOptions(format="pdf", engine="xelatex").pdf_engine, "latex")
        for options in ({"engine": "unknown"}, {"margin": "-2cm"}, {"margin": "abc"}, {"highlight": "broken"}):
            with self.subTest(options=options):
                result = self.api.start_pandoc([str(self.source)], "pdf", str(self.root / "invalid.pdf"), options)
                self.assertEqual(result["status"], "error")
                self.assertIsNone(self.api._runner)

    def test_chromium_preparation_receives_all_document_options(self):
        opts = PandocOptions(format="pdf", toc=True, number_sections=True, highlight="tango", margin="3cm")
        with patch.object(chromium, "available", return_value=True), \
             patch.object(pandoc, "_run_pandoc") as run, \
             patch.object(chromium, "html_to_pdf") as render:
            pandoc.convert(str(self.source), str(self.root / "out.pdf"), opts)
        args = run.call_args.args[0]
        for arg in ("--toc", "--number-sections", "--highlight-style=tango", "--embed-resources", "--standalone"):
            self.assertIn(arg, args)
        self.assertIn(f"--resource-path={self.source.parent}", args)
        self.assertEqual(render.call_args.args[2], "3cm")
        self.assertTrue(render.call_args.kwargs["prepared"])
        self.assertFalse(Path(render.call_args.args[0]).exists())

    def test_authored_html_is_preserved_and_limit_explained(self):
        html = self.root / "original.html"
        html.write_text('<h1 style="color:red">Original</h1>')
        messages = []
        with patch.object(chromium, "available", return_value=True), \
             patch.object(pandoc, "_run_pandoc") as run, \
             patch.object(chromium, "html_to_pdf") as render:
            pandoc.convert(str(html), str(self.root / "out.pdf"), PandocOptions(format="pdf", toc=True), messages.append)
        run.assert_not_called()
        self.assertEqual(render.call_args.args[0], str(html))
        self.assertFalse(render.call_args.kwargs["prepared"])
        self.assertTrue(any("HTML" in msg for msg in messages))

    def test_missing_selected_engine_never_falls_back(self):
        with patch.object(chromium, "available", return_value=False), \
             patch("docforge.core.latex.find_pdf_engine") as latex:
            with self.assertRaises(pandoc.PandocError):
                pandoc.convert(str(self.source), str(self.root / "a.pdf"), PandocOptions(format="pdf"))
            latex.assert_not_called()
        with patch("docforge.core.latex.find_pdf_engine", return_value=None), \
             patch.object(chromium, "html_to_pdf") as render:
            with self.assertRaises(pandoc.PandocError):
                pandoc.convert(str(self.source), str(self.root / "b.pdf"), PandocOptions(format="pdf", engine="latex"))
            render.assert_not_called()

    def test_unsupported_options_are_explained_and_not_forwarded(self):
        messages = []
        args, _ = pandoc._build_args(str(self.root / "plain.txt"),
            PandocOptions(format="txt", toc=True, number_sections=True, highlight="tango"), messages.append)
        self.assertIn("--toc", args)
        self.assertNotIn("--number-sections", args)
        self.assertFalse(any(a.startswith("--highlight-style") for a in args))
        self.assertTrue(messages)

    def test_miktex_uses_per_process_no_install_option(self):
        with patch("docforge.core.latex.find_pdf_engine", return_value="C:/MiKTeX/xelatex.exe"), \
             patch.object(Path, "is_file", return_value=True), \
             patch("docforge.core.latex.ensure_autoinstall") as autoinstall:
            args, _ = pandoc._build_args("out.pdf", PandocOptions(format="pdf", engine="latex", margin="2cm"), lambda _: None)
        autoinstall.assert_not_called()
        self.assertIn("--pdf-engine-opt=--disable-installer", args)
        self.assertIn("geometry:margin=2cm", args)

    def test_missing_latex_package_explains_explicit_installation(self):
        with patch.object(pandoc, "_build_args", return_value=([], None)), \
             patch.object(pandoc, "_run_pandoc", side_effect=RuntimeError("File `fancyvrb.sty' not found")):
            with self.assertRaisesRegex(pandoc.PandocError, "MiKTeX"):
                pandoc.convert(str(self.source), str(self.root / "missing.pdf"),
                               PandocOptions(format="pdf", engine="latex"))

    def test_real_html_and_docx_keep_text_toc_numbering_and_highlight(self):
        for fmt in ("html", "docx"):
            target = self.root / f"result.{fmt}"
            pandoc.convert(str(self.source), str(target), PandocOptions(format=fmt, toc=True, number_sections=True, highlight="tango"))
            if fmt == "html":
                text = target.read_text(encoding="utf-8")
                self.assertIn('id="TOC"', text)
                self.assertIn('class="header-section-number">1', text)
                self.assertIn('class="bu"', text)
                self.assertIn("Проверка настроек", text)
            else:
                with ZipFile(target) as archive:
                    document = archive.read("word/document.xml").decode()
                    styles = archive.read("word/styles.xml").decode()
                self.assertIn("Проверка настроек", document)
                self.assertIn("TOC", document)
                self.assertIn('w:val="SectionNumber"', document)
                self.assertIn('>1.1</w:t>', document)
                self.assertIn("BuiltInTok", styles)


if __name__ == "__main__":
    unittest.main()
