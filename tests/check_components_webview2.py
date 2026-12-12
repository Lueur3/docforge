"""B06 disposable EXE matrix: private/shared/missing/broken resources, UI + restart.

Uses existing verified binaries only. Never installs or downloads components.
"""
import argparse
import json
import os
import shutil
import socket
import traceback
import uuid
from pathlib import Path
from unittest.mock import patch

import pymupdf
import playwright
from playwright.sync_api import expect, sync_playwright

from check_webview2 import (DesktopApp, cdp_ready, digest, snapshot_windows_integration,
                           snapshot_working_profile, verify_bundle, wait_until)
from docforge.core.components import record_install


def receipt(run: Path, name: str, entry: Path, version: str, source: str, application: Path):
    with patch.dict(os.environ, {"DOCFORGE_DATA": str(run / "data")}), \
         patch("docforge.core.components.app_dir", return_value=application):
        return record_install(name, entry, version=version, source=source)


def browser_copy(cache: Path, run: Path, application: Path) -> Path:
    descriptor = Path(playwright.__file__).parent / "driver/package/browsers.json"
    browsers = json.loads(descriptor.read_text(encoding="utf-8"))["browsers"]
    chrome = next(item for item in browsers if item["name"] == "chromium")
    revision = cache / f"chromium-{chrome['revision']}"
    executable = revision / "chrome-win64/chrome.exe"
    if not executable.is_file():
        raise FileNotFoundError(f"Playwright requires Chromium {chrome['browserVersion']} at {executable}")
    target = run / "data/components/chromium" / revision.name
    shutil.copytree(revision, target, dirs_exist_ok=True)
    own = target / executable.relative_to(revision)
    receipt(run, "chromium", own, chrome["browserVersion"], "https://cdn.playwright.dev/", application)
    return own


def check(page) -> dict:
    page.locator("#btnComponents").click()
    expect(page.locator("#pane-components")).to_be_visible()
    page.wait_for_function("() => !document.querySelector('#btnCheckComponents').disabled", timeout=90000)
    result = page.evaluate("() => window.pywebview.api.get_initial_state()")['components']
    assert not result.get("checking"), result
    # Three core tools share one row. All six diagnostics must be accessible.
    expect(page.locator("#pane-components details")).to_have_count(4)
    for item in page.locator("#pane-components details").all():
        if not item.evaluate("e => e.open"):
            item.locator("summary").click()
    expect(page.locator(".component-meta > div:visible")).to_have_count(6)
    for name, info in result["details"].items():
        entry = page.locator(".component-meta > div").filter(has=page.locator("strong", has_text=name))
        for key in ("path", "version"):
            if info[key]:
                expect(entry).to_contain_text(info[key])
    assert page.locator("#pane-components").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    return result


def convert(page, source: Path, target: Path, fmt="pdf", *, success=True, tab="pandoc"):
    page.locator(f'.nav-tab[data-tab="{tab}"]').click()
    page.evaluate("p => window.docforge.onIncomingFiles({paths:[p[0]],tab:p[1]})", [str(source), tab])
    if tab == "pandoc":
        page.locator("#panFormatSelect").select_option(fmt)
        if fmt == "pdf":
            if not page.locator("#panSettingsCard").evaluate("e => e.classList.contains('open')"):
                page.locator("#panSettingsToggle").click()
        page.locator("#panOutput").fill(str(target))
        button = "#panConvertBtn"
    else:
        page.locator("#midOutput").fill(str(target))
        button = "#midConvertBtn"
    page.evaluate("() => window.__b06Completion = null")
    page.locator(button).click()
    page.wait_for_function("() => window.__b06Completion !== null", timeout=90000)
    result = page.evaluate("() => window.__b06Completion")
    assert (result["ok"], result["failed"]) == ((1, 0) if success else (0, 1)), result
    if success:
        if fmt == "pdf" and tab == "pandoc":
            with pymupdf.open(target) as document:
                assert "Б06" in "".join(p.get_text() for p in document)
        else:
            assert "Б06" in target.read_text(encoding="utf-8")
    return result


def session(exe, run, fixture, environment, operation):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    app = DesktopApp(exe, fixture, run, port, extra_environment=environment)
    result = None
    try:
        wait_until(lambda: cdp_ready(port))
        with sync_playwright() as driver:
            browser = driver.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
            page = next(page for context in browser.contexts for page in context.pages if "index.html" in page.url)
            page.set_default_timeout(20000)
            page.wait_for_function("() => document.querySelector('#panFormatSelect').options.length > 5", timeout=45000)
            page.evaluate("""() => {
                const original = window.docforge.onCompleted;
                window.docforge.onCompleted = data => { window.__b06Completion=data; return original(data); };
            }""")
            try:
                result = operation(page, app)
            except Exception:
                page.screenshot(path=str(run / "failure.png"))
                raise
    finally:
        app.close()
    closing = {"graceful": app.closed_gracefully, "cleanup_complete": app.cleanup_complete,
               "exit_code": app.exit_code, "remaining_converters": app.remaining_converters,
               "failure_state": app.close_failure_state}
    (run / ("close-" + uuid.uuid4().hex[:8] + ".json")).write_text(json.dumps(closing, indent=2))
    assert app.closed_gracefully and app.cleanup_complete and app.exit_code == 0, closing
    assert app.input_desktop() == app.before and not app.remaining_converters
    result["graceful_close_and_isolation"] = True
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--browser-cache", type=Path, required=True)
    parser.add_argument("--pandoc", type=Path, required=True)
    parser.add_argument("--latex-root", type=Path, help="Existing prepared test MiKTeX root; no downloads")
    parser.add_argument("--only-recovery", action="store_true", help="Narrow diagnosis of recovery and close")
    parser.add_argument("--restart-count", type=int, default=1)
    args = parser.parse_args()
    exe = args.exe.resolve()
    run = args.artifacts.resolve() / ("components-" + uuid.uuid4().hex[:8])
    run.mkdir(parents=True)
    fixture = run / "проверка Б06.md"
    fixture.write_text("# Проверка Б06\n\nКириллица и работа компонентов.\n", encoding="utf-8")
    report = {"success": False, "run_dir": str(run), "sessions": []}
    working = snapshot_working_profile()
    integration = snapshot_windows_integration()
    bundle_pandoc = exe.parent / "_internal/bin/pandoc.exe"
    hidden_pandoc = bundle_pandoc.with_suffix(".b06-hidden")
    try:
        report["build"] = verify_bundle(exe, Path(__file__).resolve().parents[1])
        owned = run / "owned"
        owned.mkdir()
        if not args.only_recovery:
            browser_copy(args.browser_cache, owned, exe.parent)

        def owned_cycle(page, app, restart=False):
            status = check(page)
            assert status["core"] and status["chromium"], status
            assert status["details"]["chromium"]["ownership"] == "managed"
            for name in ("pandoc", "markitdown", "pymupdf"):
                assert status["details"][name]["ownership"] == "bundled", status["details"][name]
            page.screenshot(path=str(owned / ("components-restart.png" if restart else "components-en-dark.png")))
            convert(page, fixture, owned / ("restart.pdf" if restart else "owned.pdf"))
            if not restart:
                # Simulate missing bundled model without touching source/installed copies.
                model = next((exe.parent / "_internal/magika/models").rglob("model.onnx"))
                hidden = model.with_suffix(".b06-hidden")
                model.rename(hidden)
                try:
                    damaged = check(page)
                    assert damaged["details"]["markitdown"]["status"] == "broken" and not damaged["core"]
                    convert(page, fixture, owned / "missing-model.md", tab="markitdown", success=False)
                finally:
                    hidden.rename(model)
                restored = check(page)
                assert restored["core"]
                convert(page, fixture, owned / "restored-model.md", tab="markitdown")
                node = exe.parent / "_internal/playwright/driver/node.exe"
                hidden = node.with_suffix(".b06-hidden")
                node.rename(hidden)
                try:
                    damaged = check(page)
                    assert damaged["details"]["chromium"]["status"] == "broken" and not damaged["chromium"]
                    convert(page, fixture, owned / "missing-driver.pdf", success=False)
                finally:
                    hidden.rename(node)
                assert check(page)["chromium"]
                page.locator("#langBtn").click()
                page.locator('[data-lang="ru"]').click()
                page.locator('[data-set-theme="light"]').click()
                check(page)
                page.screenshot(path=str(owned / "components-ru-light.png"), animations="disabled")
            return {"case": "owned-restart" if restart else "owned-model-driver-recovery", "components": status}

        if not args.only_recovery:
            report["sessions"].append(session(exe, owned, fixture, {}, owned_cycle))
            report["sessions"].append(session(exe, owned, fixture, {}, lambda p, a: owned_cycle(p, a, True)))
            assert report["sessions"][0]["components"] == report["sessions"][1]["components"]

        if args.latex_root and not args.only_recovery:
            latex_run = run / "latex"
            latex_run.mkdir()
            environment = {
                "PATH": str(Path(os.environ["SystemRoot"]) / "System32") + os.pathsep + str(args.latex_root.resolve() / "miktex/bin/x64"),
                "MIKTEX_USERINSTALL": str(args.latex_root.resolve()),
                "MIKTEX_USERCONFIG": str(latex_run / "miktex/config"),
                "MIKTEX_USERDATA": str(latex_run / "miktex/data"),
            }

            def latex_cycle(page, app, restart=False):
                status = check(page)
                assert status["miktex"] and status["details"]["miktex"]["ownership"] == "system", status
                page.locator('[data-tab="pandoc"]').click()
                if not page.locator("#panSettingsCard").evaluate("e => e.classList.contains('open')"):
                    page.locator("#panSettingsToggle").click()
                page.locator("#panFormatSelect").select_option("pdf")
                page.locator("#panEngineSelect").select_option("latex")
                convert(page, fixture, latex_run / ("restart.pdf" if restart else "latex.pdf"))
                return {"case": "latex-restart" if restart else "latex", "components": status}

            report["sessions"].append(session(exe, latex_run, fixture, environment, latex_cycle))
            report["sessions"].append(session(exe, latex_run, fixture, environment, lambda p, a: latex_cycle(p, a, True)))
            assert report["sessions"][-1]["components"] == report["sessions"][-2]["components"]

        # Hide only this disposable bundle's Pandoc. External/system discovery then
        # exercises PATH with a verified existing binary copied into a test directory.
        bundle_pandoc.rename(hidden_pandoc)
        external = run / "external"
        external.mkdir()
        tools = external / "tools"
        tools.mkdir()
        shutil.copy2(args.pandoc, tools / "pandoc.exe")
        environment = {"PATH": str(Path(os.environ["SystemRoot"]) / "System32") + os.pathsep + str(tools),
                       "PLAYWRIGHT_BROWSERS_PATH": str(args.browser_cache.resolve())}

        def external_cycle(page, app, restart=False):
            status = check(page)
            assert status["core"] and status["chromium"]
            assert status["details"]["pandoc"]["ownership"] == "system"
            assert status["details"]["chromium"]["ownership"] == "unknown"
            assert not (external / "data/components/chromium/docforge-install.json").exists()
            convert(page, fixture, external / ("restart.pdf" if restart else "external.pdf"))
            return {"case": "external-restart" if restart else "external", "components": status}

        if not args.only_recovery:
            report["sessions"].append(session(exe, external, fixture, environment, external_cycle))
            report["sessions"].append(session(exe, external, fixture, environment, lambda p, a: external_cycle(p, a, True)))
            assert report["sessions"][-1]["components"] == report["sessions"][-2]["components"]

        recovery = run / "recovery"
        recovery.mkdir()

        def recovery_cycle(page, app, restart=False):
            if not restart:
                missing = check(page)
                assert missing["details"]["pandoc"]["status"] == "missing" and not missing["core"]
                assert missing["details"]["chromium"]["status"] == "missing"
                convert(page, fixture, recovery / "missing.html", fmt="html", success=False)
                binary = recovery / "data/components/pandoc/pandoc.exe"
                binary.parent.mkdir(parents=True)
                binary.write_bytes(b"broken executable")
                expected = Path(missing["details"]["chromium"]["path"])
                revision = next(parent for parent in expected.parents if parent.name.startswith("chromium-"))
                chrome = recovery / "data/components/chromium" / revision.name / expected.relative_to(revision)
                chrome.parent.mkdir(parents=True)
                chrome.write_bytes(b"broken browser")
                broken = check(page)
                assert broken["details"]["pandoc"]["status"] == "broken" and not broken["core"]
                assert broken["details"]["chromium"]["status"] == "broken" and not broken["chromium"]
                assert broken["details"]["chromium"]["ownership"] == "unknown"
                page.screenshot(path=str(recovery / "broken.png"), animations="disabled")
                convert(page, fixture, recovery / "broken.html", fmt="html", success=False)
                convert(page, fixture, recovery / "broken.pdf", success=False)
                shutil.copy2(args.pandoc, binary)
                receipt(recovery, "pandoc", binary, "3.10", "https://github.com/jgm/pandoc/releases/", exe.parent)
                browser_copy(args.browser_cache, recovery, exe.parent)
            status = check(page)
            assert status["core"] and status["chromium"], status
            assert status["details"]["pandoc"]["ownership"] == "managed"
            assert status["details"]["chromium"]["ownership"] == "managed"
            convert(page, fixture, recovery / (f"restart-{restart}.pdf" if restart else "recovered.pdf"))
            return {"case": "recovery-restart" if restart else "missing-broken-recovery", "components": status}

        report["sessions"].append(session(exe, recovery, fixture, {}, recovery_cycle))
        for index in range(args.restart_count):
            report["sessions"].append(session(exe, recovery, fixture, {}, lambda p, a: recovery_cycle(p, a, index + 1)))
            assert report["sessions"][-1]["components"] == report["sessions"][-2]["components"]
        report["success"] = True
    except Exception:
        report["error"] = traceback.format_exc()
    finally:
        if hidden_pandoc.exists():
            hidden_pandoc.rename(bundle_pandoc)
        report["working_profile_unchanged"] = working == snapshot_working_profile()
        report["windows_integration_unchanged"] = integration == snapshot_windows_integration()
        report["external_pandoc_unchanged"] = digest(args.pandoc) == digest(bundle_pandoc)
        report["success"] = report["success"] and report["working_profile_unchanged"] and report["windows_integration_unchanged"] and report["external_pandoc_unchanged"]
        (run / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
