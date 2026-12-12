"""Real B03 UI cycle and a running batch left for the native close check."""
import os
from pathlib import Path

from playwright.sync_api import expect

from check_webview2 import wait_until


def check_lifecycle(page, run: Path, app) -> dict:
    root = run / "lifecycle"
    root.mkdir()
    small = root / "small.md"
    small.write_text("# RECOVERY DOCUMENT\n", encoding="utf-8")
    large = root / "large.md"
    large.write_text("# Cancellation test\n\n" + (
        "A paragraph with **bold**, [a link](https://example.invalid), and `code`.\n\n" * 30000
    ), encoding="utf-8")
    paths = []
    for index in range(24):
        path = root / f"source-{index:02}.md"
        os.link(large, path)
        paths.append(path)
    original = large.read_bytes()

    def select(inputs, target, tab="pandoc"):
        page.locator(f'.nav-tab[data-tab="{tab}"]').click()
        field = "#panOutput" if tab == "pandoc" else "#midOutput"
        page.locator(field).fill("")
        page.evaluate("d => window.docforge.onIncomingFiles(d)",
                      {"paths": [str(p) for p in inputs], "tab": tab})
        page.wait_for_function("s => document.querySelector(s).value !== ''", arg=field)
        if tab == "pandoc":
            page.locator("#panFormatSelect").select_option("html")
            expected = str(inputs[0].parent) if len(inputs) > 1 else str(inputs[0].with_suffix(".html"))
            expect(page.locator(field)).to_have_value(expected)
        page.locator(field).fill(str(target))

    page.evaluate("""() => {
        window.__lifecycleCompleted = [];
        const original = window.docforge.onCompleted;
        window.docforge.onCompleted = data => {
            window.__lifecycleCompleted.push(data);
            return original(data);
        };
    }""")

    select(paths, root / "cancelled-results")
    page.locator("#panConvertBtn").click()
    page.wait_for_function("() => document.querySelector('#panConvertBtn').classList.contains('cancel') && !document.querySelector('#panConvertBtn').disabled")
    wait_until(lambda: any(row["Name"].lower() == "pandoc.exe" for row in app.process_commands()))
    expect(page.locator('#queueList [data-status="running"]').first).to_be_visible()
    expect(page.locator('#queueList [data-status="queued"]').first).to_be_attached()
    page.screenshot(path=str(root / "running.png"), animations="disabled")
    rejected = page.evaluate("a => window.pywebview.api.start_markitdown([a[0]], a[1], false)",
                            [str(small), str(root / "backend-forbidden.md")])
    assert rejected["status"] == "busy" and rejected["batch"]["tab"] == "pandoc"
    select([small], root / "ui-forbidden.md", "markitdown")
    page.locator("#midConvertBtn").click()
    expect(page.locator("#statusText")).to_contain_text("already running")
    assert not (root / "ui-forbidden.md").exists()
    assert not (root / "backend-forbidden.md").exists()
    assert not page.locator("#midConvertBtn").evaluate("e => e.classList.contains('cancel')")
    page.screenshot(path=str(root / "busy.png"))
    page.locator('.nav-tab[data-tab="pandoc"]').click()
    page.locator("#panConvertBtn").click()
    page.wait_for_function("() => window.__lifecycleCompleted.length === 1", timeout=30000)
    cancelled = page.evaluate("() => window.__lifecycleCompleted[0]")
    assert cancelled["cancelled"] and cancelled["cancelled_count"] > 0
    assert cancelled["ok"] + cancelled["failed"] + cancelled["cancelled_count"] == len(paths)
    expect(page.locator("#statusText")).to_contain_text("Partial results")
    expect(page.locator("#btnOpenResult")).to_be_hidden()
    expect(page.locator('#queueList [data-status="cancelled"]')).to_have_count(cancelled["cancelled_count"])
    assert int(page.locator("#progressWrap").get_attribute("aria-valuenow")) < 100
    wait_until(lambda: not any(row["Name"].lower() == "pandoc.exe" for row in app.process_commands()))
    page.screenshot(path=str(root / "cancelled.png"))

    select([small], root / "recovery.html")
    page.locator("#panConvertBtn").click()
    page.wait_for_function("() => window.__lifecycleCompleted.length === 2", timeout=30000)
    recovered = page.evaluate("() => window.__lifecycleCompleted[1]")
    assert recovered["ok"] == 1 and recovered["failed"] == 0 and not recovered["cancelled"]
    assert "RECOVERY DOCUMENT" in (root / "recovery.html").read_text(encoding="utf-8")

    # Exercise the server busy response when a batch was started outside the UI.
    started = page.evaluate("a => window.pywebview.api.start_pandoc(a[0], 'html', a[1], {})",
                           [[str(p) for p in paths], str(root / "api-results")])
    assert started["status"] == "started"
    select([small], root / "busy-response.md", "markitdown")
    page.locator("#midConvertBtn").click()
    page.wait_for_function("() => document.querySelector('#panConvertBtn').classList.contains('cancel') && !document.querySelector('#midConvertBtn').classList.contains('cancel')")
    expect(page.locator("#midConvertBtn")).to_be_enabled()
    page.locator('.nav-tab[data-tab="pandoc"]').click()
    page.locator("#panConvertBtn").click()
    page.wait_for_function("() => window.__lifecycleCompleted.length === 3", timeout=30000)
    assert page.evaluate("() => window.__lifecycleCompleted[2].cancelled")

    # Leave actual Pandoc processes and queued jobs for WM_CLOSE, not a test kill.
    select(paths, root / "close-results")
    page.locator("#panConvertBtn").click()
    page.wait_for_function("() => document.querySelector('#panConvertBtn').classList.contains('cancel') && !document.querySelector('#panConvertBtn').disabled")
    converters = wait_until(lambda: [row for row in app.process_commands() if row["Name"].lower() == "pandoc.exe"])
    assert large.read_bytes() == original
    return {"success": True, "cancelled": cancelled, "recovery": recovered,
            "backend_busy": rejected, "busy_response_recovered": True,
            "close_with_active_converters": len(converters), "sources_unchanged": True}
