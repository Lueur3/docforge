"""B04 real UI conversions, missing components, and PDF content/geometry checks."""
from pathlib import Path
import shutil
from zipfile import ZipFile

import pymupdf
from playwright.sync_api import expect


def inspect_pdf(path: Path, *, numbered=True, a4=True) -> dict:
    with pymupdf.open(path) as document:
        text = "\n".join(page.get_text() for page in document)
        assert "Проверка настроек" in text and "Кириллица" in text and "print" in text
        assert "�" not in text and "□" not in text
        if numbered:
            assert "1.1" in text
        spans = [span for page in document for block in page.get_text("dict")["blocks"]
                 if "lines" in block for line in block["lines"] for span in line["spans"]]
        for index, page in enumerate(document):
            if a4:
                assert abs(page.rect.width - 595.28) < 2 and abs(page.rect.height - 841.89) < 2
            page.get_pixmap(matrix=pymupdf.Matrix(1.25, 1.25)).save(path.with_name(path.stem + f"-{index+1}.png"))
        return {"pages": document.page_count, "text_checked": True,
                "page_size": [document[0].rect.width, document[0].rect.height],
                "left": min(s["bbox"][0] for s in spans),
                "text_colors": sorted({s["color"] for s in spans}),
                "images": sum(len(page.get_images()) for page in document)}


def check_pdf_options(page, run: Path, app, browser_cache: Path) -> dict:
    root = run / "pdf-options"
    root.mkdir()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 30))
    pix.clear_with(128)
    pix.save(root / "asset.png")
    source = root / "проверка.md"
    source.write_text("# Проверка настроек\n\nКириллица сохранена.\n\n## Подраздел\n\n"
                      "```python\nprint(42)\n```\n\n![Изображение](asset.png)\n", encoding="utf-8")
    results = {}
    page.evaluate("""() => {
        window.__pdfCompletion = null;
        const original = window.docforge.onCompleted;
        window.docforge.onCompleted = data => { window.__pdfCompletion = data; return original(data); };
    }""")

    def select(fmt, target, inputs=None, engine="chromium", highlight="tango", margin="2cm"):
        paths = inputs or [source]
        page.locator('.nav-tab[data-tab="pandoc"]').click()
        page.locator("#panOutput").fill("")
        page.evaluate("p => window.docforge.onIncomingFiles({paths:p, tab:'pandoc'})", [str(p) for p in paths])
        page.wait_for_function("() => document.querySelector('#panOutput').value !== ''")
        page.locator("#panFormatSelect").select_option(fmt)
        expect(page.locator("#panOutput")).to_have_value(str(paths[0].with_suffix("." + fmt)))
        page.locator("#panOutput").fill(str(target))
        if not page.locator("#panSettingsCard").evaluate("e => e.classList.contains('open')"):
            page.locator("#panSettingsToggle").click()
        if fmt == "pdf":
            page.locator("#panEngineSelect").select_option(engine)
            page.locator("#panMargin").fill(margin)
        for selector in ("#panToc", "#panNumberSections"):
            if page.locator(selector).is_enabled() and not page.locator(selector).is_checked():
                page.locator(selector).locator("..").click()
                expect(page.locator(selector)).to_be_checked()
        if page.locator("#panHighlightSelect").is_enabled():
            page.locator("#panHighlightSelect").select_option(highlight)

    def convert(*, success=True):
        page.evaluate("() => { window.__pdfCompletion = null; }")
        page.locator("#panConvertBtn").click()
        page.wait_for_function("() => window.__pdfCompletion !== null", timeout=90000)
        result = page.evaluate("() => window.__pdfCompletion")
        assert (result["ok"], result["failed"]) == ((1, 0) if success else (0, 1)), result
        assert not result["cancelled"]
        return result

    values = page.locator("#panHighlightSelect option").evaluate_all("opts => opts.map(o => o.value)")
    assert len(values) == len(set(values)) and "tango" in values and "--no-highlight" in values
    select("html", root / "options.html")
    convert()
    html = (root / "options.html").read_text(encoding="utf-8")
    assert 'id="TOC"' in html and 'class="header-section-number">1' in html
    assert 'class="bu"' in html and "data:image/png" in html
    select("docx", root / "options.docx")
    expect(page.locator("#panOptionsNote")).to_contain_text("editor")
    convert()
    with ZipFile(root / "options.docx") as archive:
        document = archive.read("word/document.xml").decode()
        assert "Проверка настроек" in document and "TOC" in document and 'w:val="SectionNumber"' in document
        assert 'w:val="BuiltInTok"' in document
    results["html_docx"] = True

    # Remove only this test bundle's Pandoc, then restore the exact file in finally.
    pandoc = app.exe.parent / "_internal/bin/pandoc.exe"
    hidden = pandoc.with_suffix(".b04-hidden")
    pandoc.rename(hidden)
    try:
        select("html", root / "missing-pandoc.html")
        convert(success=False)
        expect(page.locator("#logConsole")).to_contain_text("Pandoc is missing. Reinstall DocForge")
        assert not (root / "missing-pandoc.html").exists()
    finally:
        hidden.rename(pandoc)
    select("html", root / "restored-pandoc.html")
    convert()
    results["missing_and_restored_pandoc"] = True

    for engine, marker in (("chromium", "Chromium"), ("latex", "LaTeX")):
        target = root / f"missing-{engine}.pdf"
        select("pdf", target, engine=engine)
        convert(success=False)
        expect(page.locator("#logConsole")).to_contain_text(marker)
        assert not target.exists()
    results["missing_engines_no_fallback"] = True

    # Restore the approved test browser into this isolated profile, without app mocks.
    shutil.copytree(browser_cache, run / "browsers", dirs_exist_ok=True)
    assert page.evaluate("() => window.pywebview.api.check_components()")['chromium']
    for margin in ("2cm", "3cm"):
        target = root / f"chromium-{margin}.pdf"
        select("pdf", target, margin=margin)
        convert()
        result = inspect_pdf(target)
        assert len(result["text_colors"]) > 1 and result["images"] > 0
        results[margin] = result
    assert 25 < results["3cm"]["left"] - results["2cm"]["left"] < 32
    assert abs(results["2cm"]["left"] - 2*72/2.54) < 4

    select("pdf", root / "no-highlight.pdf", highlight="--no-highlight")
    convert()
    result = inspect_pdf(root / "no-highlight.pdf")
    assert len(result["text_colors"]) < len(results["2cm"]["text_colors"])
    results["highlight_off"] = result
    authored = root / "authored.html"
    authored.write_text('<!doctype html><meta charset="utf-8"><h1 style="color: red">Проверка настроек</h1>'
                        '<p>Кириллица</p><pre>print(42)</pre>', encoding="utf-8")
    select("pdf", root / "authored.pdf", inputs=[authored])
    expect(page.locator("#panToc")).to_be_disabled()
    expect(page.locator("#panNumberSections")).to_be_disabled()
    expect(page.locator("#panHighlightSelect")).to_be_disabled()
    expect(page.locator("#panOptionsNote")).to_contain_text("original layout")
    convert()
    results["authored_html"] = inspect_pdf(root / "authored.pdf", numbered=False)
    assert 0xff0000 in results["authored_html"]["text_colors"]
    select("txt", root / "plain.txt")
    expect(page.locator("#panNumberSections")).to_be_disabled()
    expect(page.locator("#panHighlightSelect")).to_be_disabled()
    convert()
    results["unsupported_disabled"] = True
    page.screenshot(path=str(root / "settings.png"))
    results["success"] = True
    return results


def check_latex_options(page, run: Path) -> dict:
    root = run / "pdf-options"
    source = root / "проверка.md"
    page.locator('.nav-tab[data-tab="pandoc"]').click()
    page.locator("#panOutput").fill("")
    page.evaluate("p => window.docforge.onIncomingFiles({paths:[p], tab:'pandoc'})", str(source))
    page.wait_for_function("() => document.querySelector('#panOutput').value !== ''")
    page.locator("#panFormatSelect").select_option("pdf")
    expect(page.locator("#panOutput")).to_have_value(str(source.with_suffix(".pdf")))
    page.locator("#panEngineSelect").select_option("latex")
    for selector in ("#panToc", "#panNumberSections"):
        if not page.locator(selector).is_checked():
            page.locator(selector).locator("..").click()
            expect(page.locator(selector)).to_be_checked()
    page.locator("#panMargin").fill("2cm")
    page.evaluate("""() => {
        const original = window.docforge.onCompleted;
        window.docforge.onCompleted = data => { window.__latexCompleted = data; return original(data); };
    }""")
    results = {}
    for style in ("tango", "--no-highlight"):
        target = root / ("latex-highlight.pdf" if style == "tango" else "latex-plain.pdf")
        page.locator("#panHighlightSelect").select_option(style)
        page.locator("#panOutput").fill(str(target))
        page.evaluate("() => { window.__latexCompleted = null; }")
        page.locator("#panConvertBtn").click()
        page.wait_for_function("() => window.__latexCompleted !== null", timeout=120000)
        result = page.evaluate("() => window.__latexCompleted")
        page.locator("#btnQueueBack").click()
        if style == "tango" and result["failed"]:
            expect(page.locator("#logConsole")).to_contain_text("MiKTeX is missing required packages")
            assert not target.exists()
            results["missing_packages_explained"] = True
        else:
            assert result["ok"] == 1 and result["failed"] == 0 and not result["cancelled"]
            results[style] = inspect_pdf(target, a4=False)
    assert "--no-highlight" in results and "tango" in results, "Full LaTeX styling needs its required packages"
    assert len(results["tango"]["text_colors"]) > len(results["--no-highlight"]["text_colors"])
    results["success"] = True
    return results
