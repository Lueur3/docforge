import logging
import json
from pathlib import Path

from docforge.core.paths import component_dir

log = logging.getLogger(__name__)


def executable_path(browser_type) -> Path:
    """Use only the revision expected by this driver's Chromium channel."""
    expected = Path(browser_type.executable_path)
    for parent in expected.parents:
        if parent.name.startswith("chromium-"):
            own = component_dir("chromium") / parent.name / expected.relative_to(parent)
            if own.is_file():
                return own
            break
    return expected


def launch(browser_type, *, executable: Path | None = None):
    import playwright
    descriptor = Path(playwright.__file__).parent / "driver" / "package" / "browsers.json"
    expected = next(item["browserVersion"] for item in json.loads(descriptor.read_text())["browsers"]
                    if item["name"] == "chromium")
    browser = browser_type.launch(channel="chromium", executable_path=str(executable or executable_path(browser_type)),
                                  timeout=15000)
    if browser.version != expected:
        browser.close()
        raise RuntimeError(f"Playwright expects Chromium {expected}, found {browser.version}")
    return browser


def available() -> bool:
    """A driver, compatible browser and actual PDF printing must all work."""
    from docforge.core.components import probe_chromium
    return probe_chromium()["status"] == "ready"


def html_to_pdf(html_path: str, out_pdf: str, margin: str = "", *, prepared: bool = False) -> None:
    """Render a local HTML file to PDF with the Chromium engine (browser-style)."""
    from playwright.sync_api import sync_playwright

    pdf_kwargs = {"path": out_pdf, "print_background": True, "format": "A4"}
    if margin:
        pdf_kwargs["margin"] = {"top": margin, "right": margin,
                                "bottom": margin, "left": margin}

    log.info("Chromium: рендер %s → %s (поля=%s)", html_path, out_pdf, margin or "по умолч.")
    with sync_playwright() as p:
        browser = launch(p.chromium)
        try:
            page = browser.new_page()
            page.goto(Path(html_path).resolve().as_uri(), wait_until="networkidle")
            if prepared:
                page.add_style_tag(content="@media print { body { max-width: none; margin: 0; padding: 0; } }")
            page.pdf(**pdf_kwargs)
        finally:
            browser.close()
