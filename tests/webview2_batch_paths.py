"""B02 user flows, called by the isolated EXE harness with --batch-paths."""
from pathlib import Path


def check_batch_paths(page, run: Path) -> dict:
    from playwright.sync_api import expect
    import pymupdf

    root = run / "batch-paths"
    root.mkdir()
    results = {}
    selectors = {
        "pandoc": ("#panOutput", "#panConvertBtn"),
        "markitdown": ("#midOutput", "#midConvertBtn"),
        "images": ("#imgDest", "#imgExtractBtn"),
    }

    def source(name, text):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    first = source("первый/документ.md", "# FIRST DOCUMENT\n")
    second = source("второй/документ.md", "# SECOND DOCUMENT\n")
    originals = {p: p.read_bytes() for p in (first, second)}

    def select(paths, target, tab="pandoc", fmt="html"):
        field, _ = selectors[tab]
        # Use the application's real file handoff; keep API and converters intact.
        page.locator(f'.nav-tab[data-tab="{tab}"]').click()
        page.locator(field).fill("")
        page.evaluate("data => window.docforge.onIncomingFiles(data)",
                      {"paths": [str(p) for p in paths], "tab": tab})
        page.wait_for_function("s => document.querySelector(s).value !== ''", arg=field)
        if tab == "pandoc":
            page.locator("#panFormatSelect").select_option(fmt)
            # onchange computes the output asynchronously; wait before overriding it.
            expected = str(paths[0].parent) if len(paths) > 1 else str(paths[0].with_suffix(f".{fmt}"))
            expect(page.locator(field)).to_have_value(expected)
        page.locator(field).fill(str(target))

    def click_start(tab="pandoc"):
        page.evaluate("() => { window.__checkCompleted = null; }")
        page.locator(selectors[tab][1]).click()

    def conflict(count=1):
        expect(page.locator("#modalConflict")).to_be_visible()
        expect(page.locator("#conflictMessageText")).to_contain_text(f"{count} ")

    def completed(count=2, tab="pandoc"):
        page.wait_for_function("() => window.__checkCompleted !== null", timeout=30000)
        data = page.evaluate("() => window.__checkCompleted")
        if data["ok"] != count or data["failed"] != 0:
            raise AssertionError(f"Conversion failed: {data}")
        page.wait_for_function("s => !document.querySelector(s).classList.contains('cancel')",
                               arg=selectors[tab][1])
        return data

    def contents(folder, names, markers=("FIRST DOCUMENT", "SECOND DOCUMENT")):
        for name, marker in zip(names, markers):
            assert marker in (folder / name).read_text(encoding="utf-8"), name

    out = root / "результаты"
    select([first, second], out)
    click_start()
    conflict()
    assert not out.exists(), "Workers must not start before the conflict choice"
    page.screenshot(path=str(root / "conflict.png"))
    page.locator("#btnConflictCancel").click()
    assert not out.exists()
    click_start()
    conflict()
    page.locator("#btnConflictRename").click()
    results["duplicate_names"] = completed()
    contents(out, ("документ.html", "документ-2.html"))
    expect(page.locator("#queueList .queue-open")).to_have_text(["документ.html", "документ-2.html"])
    expect(page.locator("#queueList .source-name")).to_have_text(["документ.md · первый", "документ.md · второй"])
    expect(page.locator("#btnOpenResult")).to_have_attribute("title", str(out))
    page.locator("#btnQueueBack").click()
    expect(page.locator("#panOutput")).to_have_value(str(out))
    page.locator("#btnShowQueue").click()
    expect(page.locator("#queueList .queue-open").last).to_have_attribute("title", str(out / "документ-2.html"))

    select([first, second], out)
    click_start()
    conflict(2)
    page.locator("#btnConflictRename").click()
    results["repeat_rename"] = completed()
    contents(out, ("документ-3.html", "документ-4.html"))
    contents(out, ("документ.html", "документ-2.html"))

    # Overwrite may replace only the requested existing result; a duplicate gets a free name.
    (out / "документ.html").write_text("REPLACE ME", encoding="utf-8")
    protected = {p: p.read_bytes() for p in out.glob("документ-*.html")}
    select([first, second], out)
    click_start()
    conflict(2)
    page.locator("#btnConflictOverwrite").click()
    results["overwrite_existing"] = completed()
    contents(out, ("документ.html", "документ-5.html"))
    assert all(p.read_bytes() == data for p, data in protected.items())

    select([first], first)
    click_start()
    page.wait_for_function("() => document.querySelector('#logConsole').textContent.includes('" + first.name + "')")
    page.wait_for_function("() => !document.querySelector('#panConvertBtn').classList.contains('cancel')")
    assert page.evaluate("() => window.__checkCompleted") is None
    expect(page.locator('#queueList [data-status="skipped"]')).to_have_count(1)
    expect(page.locator("#btnOpenResult")).to_be_hidden()
    assert first.read_bytes() == originals[first]
    results["source_protected"] = True

    missing = source("исчезнет.md", "# MISSING\n")
    missing_out = root / "после исчезновения"
    select([first, missing], missing_out)
    missing.unlink()
    click_start()
    results["missing_input"] = completed(1)
    expect(page.locator('#queueList [data-status="skipped"]')).to_have_count(1)
    expect(page.locator("#btnOpenResult")).to_have_attribute("title", str(missing_out))
    expect(page.locator("#logConsole")).to_contain_text(missing.name)
    contents(missing_out, ("документ.html",), ("FIRST DOCUMENT",))
    assert missing_out.is_dir()

    broken = source("broken.docx", "invalid ZIP")
    mixed = root / "partial"
    select([first, broken, missing], mixed)
    click_start()
    page.wait_for_function("() => !!window.__checkCompleted")
    result = page.evaluate("() => window.__checkCompleted")
    assert (result["ok"], result["failed"], result["skipped_count"]) == (1, 1, 1)
    assert page.locator("#queueList li").evaluate_all(
        "rows => rows.map(r => r.dataset.status)") == ["done", "failed", "skipped"]
    expect(page.locator("#queueList .queue-open:visible")).to_have_count(1)
    expect(page.locator("#btnOpenResult")).to_have_attribute("title", str(mixed))
    expect(page.locator("#queueNote")).to_be_visible()
    page.screenshot(path=str(root / "partial.png"), animations="disabled")
    # Verify the row passes the exact path to the real Open API without launching a viewer.
    (mixed / "документ.html").unlink()
    page.locator("#queueList .queue-open:visible").click()
    expect(page.locator("#statusText")).to_contain_text(str(mixed / "документ.html"))
    results["partial_results"] = True

    # A second engine uses the same preparation contract and actual batch workers.
    mid_out = root / "markdown"
    select([first, second], mid_out, "markitdown")
    click_start("markitdown")
    conflict()
    page.locator("#btnConflictRename").click()
    results["markitdown_batch"] = completed(tab="markitdown")
    contents(mid_out, ("документ.md", "документ-2.md"))

    pdfs = []
    for index, shade in enumerate((32, 192)):
        pdf = root / str(index) / "рисунок.pdf"
        pdf.parent.mkdir()
        with pymupdf.open() as document:
            pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20))
            pixmap.clear_with(shade)
            document.new_page().insert_image(pymupdf.Rect(10, 10, 100, 100), stream=pixmap.tobytes("png"))
            document.save(pdf)
        pdfs.append(pdf)
    image_out = root / "изображения"
    select(pdfs, image_out, "images")
    click_start("images")
    conflict()
    page.locator("#btnConflictRename").click()
    results["image_directories"] = completed(tab="images")
    images = [list((image_out / name).glob("*.png")) for name in ("рисунок_images", "рисунок_images-2")]
    assert all(len(files) == 1 for files in images)
    assert images[0][0].read_bytes() != images[1][0].read_bytes()

    image_input = source("с картинкой.md", f"# IMAGE DOCUMENT\n\n![image](<{images[0][0].as_posix()}>)\n")
    docx = root / "с картинкой.docx"
    select([image_input], docx, fmt="docx")
    click_start()
    completed(1)
    for tab in ("pandoc", "markitdown"):
        target = root / f"{tab}-media.md"
        sentinel = source(f"{tab}-media_media/image1.png", "KEEP ORIGINAL IMAGE")
        select([docx], target, tab, fmt="md")
        if tab == "markitdown":
            page.locator("#midExtractImages").check()
        click_start(tab)
        conflict()
        page.locator("#btnConflictRename").click()
        results[f"{tab}_media"] = completed(1, tab)
        contents(root, (f"{tab}-media-2.md",), ("IMAGE DOCUMENT",))
        assert list((root / f"{tab}-media-2_media").rglob("*.png"))
        assert sentinel.read_text(encoding="utf-8") == "KEEP ORIGINAL IMAGE"
        assert not target.exists()

    assert all(p.read_bytes() == data for p, data in originals.items())
    results["sources_unchanged"] = True
    results["success"] = True
    page.screenshot(path=str(root / "completed.png"))
    return results
