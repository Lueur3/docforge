"""B05 checks against the bundled app, including real Win32 dialogs and CDP drops."""
import ctypes as C
from ctypes import wintypes as W
import json
import os
import subprocess
from pathlib import Path
import time

from playwright.sync_api import expect


class NativeDialogs:
    """Address controls only on the test app's own private Windows desktop."""

    def __init__(self, app):
        self.app = app
        self.user = app.user
        self.user.EnumChildWindows.argtypes = [W.HWND, app.callback_type, W.LPARAM]
        self.user.EnumChildWindows.restype = W.BOOL
        self.user.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
        self.user.GetClassNameW.restype = C.c_int
        self.user.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
        self.user.GetWindowTextW.restype = C.c_int
        self.user.GetDlgCtrlID.argtypes = [W.HWND]
        self.user.GetDlgCtrlID.restype = C.c_int
        self.user.SendMessageTimeoutW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, C.POINTER(C.c_size_t)]
        self.user.SendMessageTimeoutW.restype = C.c_ssize_t

    def describe(self, hwnd):
        klass, text = C.create_unicode_buffer(256), C.create_unicode_buffer(2048)
        self.user.GetClassNameW(hwnd, klass, len(klass))
        if klass.value == "Edit":
            # GetWindowText cannot read another process's edit-control text.
            result = C.c_size_t()
            self.user.SendMessageTimeoutW(hwnd, 0x000D, len(text), C.cast(text, C.c_void_p).value,
                                          2, 1000, C.byref(result))
        else:
            self.user.GetWindowTextW(hwnd, text, len(text))
        return {"hwnd": hwnd, "class": klass.value, "text": text.value, "id": self.user.GetDlgCtrlID(hwnd)}

    def find(self):
        dialogs = []
        @self.app.callback_type
        def collect(hwnd, _):
            pid = W.DWORD()
            self.user.GetWindowThreadProcessId(hwnd, C.byref(pid))
            if pid.value == self.app.process.pid and self.describe(hwnd)["class"] == "#32770":
                dialogs.append(hwnd)
            return True
        self.user.EnumDesktopWindows(self.app.desktop, collect, 0)
        return dialogs

    def children(self, parent):
        rows = []
        @self.app.callback_type
        def collect(hwnd, _):
            rows.append(self.describe(hwnd))
            return True
        self.user.EnumChildWindows(parent, collect, 0)
        return rows

    def choose(self, page, path=None, *, cancel=False):
        from check_webview2 import wait_until
        hwnd = wait_until(lambda: self.find() or None, timeout=15)[-1]
        if cancel:
            self.user.PostMessageW(hwnd, 0x0111, 2, 0)  # IDCANCEL
        else:
            rows = self.children(hwnd)
            edits = [row for row in rows if row["class"] == "Edit" and row["id"] in {1001, 1148, 1152}]
            if not edits:
                raise AssertionError(f"No file-name edit in native dialog: {rows}")
            text = C.create_unicode_buffer(str(path))
            observations = []
            def enter_filename():
                result = C.c_size_t()
                if not self.user.SendMessageTimeoutW(edits[0]["hwnd"], 0x000C, 0,
                        C.cast(text, C.c_void_p).value, 2, 3000, C.byref(result)):
                    raise C.WinError(C.get_last_error())
                before = self.describe(edits[0]["hwnd"])
                # Shell initialization can reset an edit after its HWND exists.
                page.wait_for_timeout(300)
                after = self.describe(edits[0]["hwnd"])
                observations.append({"before": before, "after": after})
                return after["text"] == str(path)
            wait_until(enter_filename, timeout=5)
            (self.app.run / "native-filename-observation.json").write_text(
                json.dumps({"requested": str(path), "observations": observations}, ensure_ascii=False, indent=2),
                encoding="utf-8")
            self.user.PostMessageW(hwnd, 0x0111, 1, 0)  # IDOK
            if Path(path).is_dir():
                # Vista folder picker first navigates to a typed full path.
                page.wait_for_timeout(700)
                if hwnd in self.find():
                    self.user.PostMessageW(hwnd, 0x0111, 1, 0)
        try:
            wait_until(lambda: hwnd not in self.find(), timeout=15)
        except TimeoutError:
            raise AssertionError(f"Native dialog did not accept {path}: {self.children(hwnd)}")
        page.wait_for_timeout(150)


def check_shell(page, root: Path) -> int:
    """Exercise the real WebView at both supported sizes and restore its settings."""
    html = page.locator("html")
    original = html.get_attribute("lang"), html.get_attribute("data-theme")
    tab = page.locator(".nav-tab.active").get_attribute("data-tab")
    cdp = page.context.new_cdp_session(page)
    screens = 0

    def appearance(lang, theme):
        if html.get_attribute("lang") != lang:
            page.locator("#langBtn").click()
            page.locator(f'[data-lang="{lang}"]').click()
            expect(html).to_have_attribute("lang", lang)
        button = page.locator(f'[data-set-theme="{theme}"]')
        button.click()
        expect(html).to_have_attribute("data-theme", theme)
        expect(button).to_have_attribute("aria-pressed", "true")

    titles = {
        "ru": ("Преобразование в Markdown", "Извлечение изображений", "Конвертация"),
        "en": ("Convert to Markdown", "Image extraction", "Conversion"),
    }
    actions = {"markitdown": "midConvertBtn", "images": "imgExtractBtn", "pandoc": "panConvertBtn"}
    services = {
        "components": ("Компоненты", "Components", "#btnCheckComponents"),
        "integration": ("Интеграция с Windows", "Windows integration", "#btnApplyIntegration"),
    }

    def form_and_results():
        return page.evaluate("""() => [
            document.querySelector('#panOutput').value,
            document.querySelector('#panFormatSelect').value,
            document.querySelector('#panSettingsCard').classList.contains('open'),
            document.querySelector('#panToc').checked,
            [...document.querySelectorAll('#panInputs .source-info')].map(e => e.title),
            document.querySelector('#queueList').textContent,
        ]""")

    try:
        page.wait_for_function("() => [...document.querySelectorAll('.sidebar img')].every(i => i.naturalWidth)")
        expect(page.locator(".mascot img")).to_have_css("width", "80px")
        for width, height in ((860, 620), (780, 520)):
            cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": height, "mobile": False, "deviceScaleFactor": 1,
            })
            for lang in ("ru", "en"):
                for theme in ("light", "dark"):
                    appearance(lang, theme)
                    for tool, title in zip(actions, titles[lang], strict=True):
                        page.locator(f'[data-tab="{tool}"]').click()
                        expect(page.locator("#pageTitle")).to_have_text(title)
                        expect(page.locator(".btn-action:visible")).to_have_id(actions[tool])
                        expect(page.locator(f"#{actions[tool]}")).to_be_in_viewport(ratio=1)
                        assert page.evaluate("""() => [...document.querySelectorAll(
                            '.sidebar, .sidebar button, .app-header, .main-content, .status-card, .app-footer'
                        )].every(e => e.scrollWidth <= e.clientWidth + 1)"""), (width, lang, theme, tool)
                        screens += 1
                    page.screenshot(path=str(root / f"shell-{width}-{lang}-{theme}.png"), animations="disabled")
                    before = form_and_results()
                    for tool, (ru, en, button) in services.items():
                        page.locator(f'[data-tab="{tool}"]').click()
                        expect(page.locator("#pageTitle")).to_have_text(ru if lang == "ru" else en)
                        expect(page.locator(".nav-tab.active")).to_have_attribute("data-tab", tool)
                        expect(page.locator(".btn-action:visible")).to_have_count(0)
                        expect(page.locator(button)).to_be_in_viewport(ratio=1)
                        expect(page.locator("#btnCheckComponents" if tool == "components" else "#chkSendTo")).to_be_enabled(timeout=90000)
                        assert page.evaluate("""() => [...document.querySelectorAll(
                            '.main-content, .service.active, .status-card, .sidebar button'
                        )].every(e => e.scrollWidth <= e.clientWidth + 1)"""), (width, lang, theme, tool)
                        page.keyboard.press("Control+Enter")
                        page.screenshot(path=str(root / f"{tool}-{width}-{lang}-{theme}.png"), animations="disabled")
                        screens += 1
                    page.locator('[data-tab="pandoc"]').click()
                    assert form_and_results() == before
        page.locator("#btnIntegration").click()
        expect(page.locator("#chkContextMenu")).to_be_enabled()
        page.locator("#removal summary").focus()
        page.keyboard.press("Space")
        page.locator("#cleanupData").check()
        expect(page.locator("#btnApplyIntegration")).to_be_disabled()
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.locator("#btnPrepareRemoval").click()
        page.locator("#btnComponents").click()
        page.locator("#btnIntegration").click()
        expect(page.locator("#btnPrepareRemoval")).to_be_hidden()
        page.locator("#removal summary").click()
        expect(page.locator("#cleanupData")).not_to_be_checked()
        expect(page.locator("#cleanupMiKTeX")).to_be_hidden()
        page.locator('[data-tab="markitdown"]').focus()
        page.keyboard.press("Tab")
        expect(page.locator('[data-tab="pandoc"]')).to_be_focused()
        page.keyboard.press("Space")
        expect(page.locator("#pane-pandoc")).to_be_visible()
    finally:
        cdp.send("Emulation.clearDeviceMetricsOverride")
        cdp.detach()
        appearance(*original)
        page.locator(f'[data-tab="{tab}"]').click()
    return screens


def check_document_forms(page, root: Path, picker, source: Path) -> None:
    """Exercise the rendered rows, selection transitions and audio cancellation."""
    dest = root / "экспорт"
    page.locator("#panOutput").fill(str(dest))
    page.locator("#panBrowseFiles").click()
    picker.choose(page, source)
    expect(page.locator("#panInputs .source-name")).to_have_text(["one.MD", "two.txt", source.name])
    for ext in ("pdf", "html"):
        page.locator("#panFormatSelect").select_option(ext)
        expect(page.locator("#panInputs .proposed span")).to_have_text(
            [f"one.{ext}", f"two.{ext}", f"{source.stem}.{ext}"])
        expect(page.locator("#panOutput")).to_have_value(str(dest))
    remove = page.locator("#panInputs .remove-source").first
    remove.click()
    expect(remove).to_be_focused()
    page.keyboard.press("Space")
    expect(page.locator("#panOutput")).to_have_value(str(dest / source.with_suffix(".html").name))
    expect(page.locator("#panInputs .source-info")).to_have_attribute("title", str(source))
    remove.click()
    expect(page.locator("#panBrowseFiles")).to_be_focused()
    expect(page.locator("#pane-pandoc .source-empty")).to_be_visible()
    expect(page.locator("#panOutput")).to_have_value("")

    def select(tab, paths):
        page.evaluate("d => window.docforge.onIncomingFiles(d)",
                      {"tab": tab, "paths": list(map(str, paths))})

    # No audio or external request is needed to verify the consent boundary.
    audio = root / "test.WAV"
    select("markitdown", [root / "scan/two.txt", audio])
    expect(page.locator("#midOutput")).to_have_value(str(root / "scan"))
    page.keyboard.press("Control+Enter")
    expect(page.locator("#modalAudio")).to_be_visible()
    expect(page.locator("#audioNotice")).to_contain_text("Google")
    expect(page.locator('#modalAudio [value="cancel"]')).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#modalAudio")).to_be_hidden()
    expect(page.locator("body.converting")).to_have_count(0)
    assert not (root / "scan/two.md").exists()

    pdf = root.parent / "картинка.pdf"
    select("markitdown", [pdf])
    expect(page.locator("#midPdfNote")).to_be_visible()
    expect(page.locator("#midOutput")).to_have_value(str(pdf.with_suffix(".md")))
    select("images", [pdf, root / "other" / pdf.name])
    expect(page.locator("#imgInputs .source-dir")).to_have_text([str(pdf.parent), str(root / "other")])
    expect(page.locator("#imgInputs .proposed span")).to_have_text(["картинка_images"] * 2)
    page.locator("#imgDest").fill(str(dest))
    page.locator("#imgInputs .remove-source").last.click()
    expect(page.locator("#imgDest")).to_have_value(str(dest / "картинка_images"))
    page.locator('[data-tab="markitdown"]').click()
    expect(page.locator("#midInputs .source-name")).to_have_text(pdf.name)
    page.locator('[data-tab="pandoc"]').click()
    expect(page.locator("#panOutput")).to_have_value("")


def check_interface(page, run: Path, app, *, restart: bool, open_docx: bool = False) -> dict:
    root = run / "interface"
    root.mkdir(exist_ok=True)
    settings_file = run / "data/settings.json"
    results = {}

    def language(code):
        if page.locator("#langBtn").inner_text() != code.upper():
            page.locator("#langBtn").click()
            page.locator(f'[data-lang="{code}"]').click()
        expect(page.locator("html")).to_have_attribute("lang", code)

    def persisted(key, value):
        from check_webview2 import wait_until
        def matches():
            try:
                return json.loads(settings_file.read_text(encoding="utf-8")).get(key) == value
            except (PermissionError, FileNotFoundError):
                # Windows may briefly deny a reader during atomic replacement.
                return False
        wait_until(matches)

    page.evaluate("""() => {
        const original = window.docforge.onCompleted;
        window.docforge.onCompleted = data => { window.__b05Completed = data; original(data); };
    }""")

    def convert(target):
        page.locator("#panOutput").fill(str(target))
        page.evaluate("() => { window.__b05Completed = null; }")
        page.locator("#panConvertBtn").click()
        page.wait_for_function("() => !!window.__b05Completed", timeout=45000)
        completion = page.evaluate("() => window.__b05Completed")
        assert completion["ok"] == 1 and completion["failed"] == 0, completion
        assert target.is_file() and "Б05" in target.read_text(encoding="utf-8")
        expect(page.locator("#btnOpenResult")).to_be_visible()
        expect(page.locator("#queueList .queue-open")).to_have_attribute("title", str(target))
        expect(page.locator("#progressWrap")).to_have_attribute("aria-valuenow", "100")
        return completion

    source = root / "передача файлов.md"
    second = root / "повторный запуск.md"
    if restart:
        expect(page.locator("#langBtn")).to_have_text("RU")
        expect(page.locator("#panPresetSelect")).to_have_value("Б05 HTML")
        expect(page.locator("#panFormatSelect")).to_have_value("html")
        expect(page.locator("#panToc")).to_be_checked()
        expect(page.locator("#panNumberSections")).to_be_checked()
        expect(page.locator("#panHighlightSelect")).to_have_value("tango")
        expect(page.locator("#midExtractImages")).not_to_be_checked()
        # Restore an input through the persisted Recent menu, then repeat the conversion.
        page.locator("#panRecentBtn").click()
        page.locator("#panRecentMenu button").filter(has_text=second.name).first.click()
        expect(page.locator("#panInputs .source-info")).to_have_attribute("title", str(second))
        convert(root / "повтор после перезапуска.html")
        page.locator("#btnQueueBack").click()
        results["restored_settings_preset_recent_and_conversion"] = True
        # Delete custom preset through the real confirmation dialog.
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#panDeletePresetBtn").click()
        persisted("pandoc/last_preset", "")
        expect(page.locator("#panPresetSelect")).to_have_value("")
        results["delete_preset"] = True
        page.screenshot(path=str(root / "restart-ru-light.png"), animations="disabled")
        return results

    language("en")
    source.write_text("# Б05 Проверка файлов\n\n```python\nprint(42)\n```\n", encoding="utf-8")
    second.write_text("# Б05 Повторный запуск\n\nНе потерян.\n", encoding="utf-8")
    picker = NativeDialogs(app)
    page.locator('.nav-tab[data-tab="pandoc"]').click()
    page.locator("#panBrowseFiles").click()
    picker.choose(page, source)
    expect(page.locator("#panInputs .source-info")).to_have_attribute("title", str(source))
    page.locator("#panBrowseFiles").click()
    picker.choose(page, cancel=True)
    expect(page.locator("#panInputs .source-info")).to_have_attribute("title", str(source))
    results["native_file_dialog_and_cancel"] = True

    folder = root / "scan"
    folder.mkdir()
    (folder / "one.MD").write_text("# one", encoding="utf-8")
    (folder / "two.txt").write_text("two", encoding="utf-8")
    (folder / "ignored.exe").write_bytes(b"not executable")
    (folder / "nested").mkdir()
    (folder / "nested/skip.md").write_text("skip", encoding="utf-8")
    page.locator("#panBrowseFolder").click()
    picker.choose(page, folder)
    expect(page.locator("#panInputs .source-name")).to_have_text(["one.MD", "two.txt"])
    results["native_folder_scan_nonrecursive"] = True
    empty = root / "empty"
    empty.mkdir()
    page.locator("#panBrowseFolder").click()
    picker.choose(page, empty)
    expect(page.locator("#statusText")).to_have_text("No supported files found in this folder.")
    expect(page.locator("#panInputs .source-name")).to_have_text(["one.MD", "two.txt"])
    results["empty_folder_recovery"] = True
    check_document_forms(page, root, picker, source)
    results["document_forms_and_audio_cancel"] = True

    # Browser delivers real filesystem-backed Files. No direct Python/JS handoff call.
    client = page.context.new_cdp_session(page)
    data = {"items": [], "files": [str(source)], "dragOperationsMask": 1}
    page.evaluate("""() => {
        window.__nativeDrop = null;
        document.addEventListener('drop', e => window.__nativeDrop = {
            trusted: e.isTrusted, names: Array.from(e.dataTransfer.files, f => f.name)
        }, {once: true});
    }""")
    for kind in ("dragEnter", "dragOver", "drop"):
        client.send("Input.dispatchDragEvent", {"type": kind, "x": 180, "y": 220, "data": data})
    expect(page.locator("#panInputs .source-info")).to_have_attribute("title", str(source))
    drop = page.evaluate("() => window.__nativeDrop")
    assert drop == {"trusted": True, "names": [source.name]}, drop
    results["webview2_filesystem_drop"] = drop

    # Delay a REAL output-path response until after the user edits the destination.
    page.evaluate("""() => {
        const api = window.pywebview.api;
        window.__b05Compute = api.compute_output_path;
        window.__b05Waiting = false;
        api.compute_output_path = async (...args) => {
            const result = await window.__b05Compute(...args);
            window.__b05Waiting = true;
            await new Promise(resolve => window.__b05Release = resolve);
            return result;
        };
    }""")
    page.evaluate("p => window.docforge.onIncomingFiles({paths:[p], tab:'pandoc'})", str(source))
    page.wait_for_function("() => window.__b05Waiting")
    chosen_output = root / "ручной выход.html"
    page.locator("#panOutput").fill(str(chosen_output))
    page.evaluate("() => { window.__b05Release(); window.pywebview.api.compute_output_path = window.__b05Compute; }")
    page.wait_for_timeout(100)
    expect(page.locator("#panOutput")).to_have_value(str(chosen_output))
    results["late_automatic_path_preserves_manual_destination"] = True

    page.locator("#panFormatSelect").select_option("html")
    # A format change recomputes; reselecting the current format keeps the manual path.
    page.locator("#panFormatSelect").select_option("docx")
    expect(page.locator("#panOutput")).to_have_value(str(source.with_suffix(".docx")))
    page.locator("#panFormatSelect").select_option("html")
    expect(page.locator("#panOutput")).to_have_value(str(source.with_suffix(".html")))
    # Native Save dialog is also exercised without invoking the system default viewer.
    target = root / ("длинное имя результата " * 5 + ".html")
    page.locator("#panBrowseOutput").click()
    picker.choose(page, target)
    expect(page.locator("#panOutput")).to_have_value(str(target))
    expect(page.locator("#panOutput")).to_have_attribute("title", str(target))
    results["native_save_dialog"] = True
    for checkbox in ("#panToc", "#panNumberSections"):
        if not page.locator(checkbox).is_checked():
            page.locator(checkbox).locator("..").click()
    page.locator("#panHighlightSelect").select_option("tango")
    convert(target)
    for code in ("ru", "en"):
        language(code)
        expect(page.locator("#statusText")).to_have_text("Готово" if code == "ru" else "Done")
        expect(page.locator("#btnOpenResult")).to_have_attribute("title", str(target))
        boxes = page.locator("#statusText, .status-actions").evaluate_all("els => els.map(e => { const r=e.getBoundingClientRect(); return {left:r.left,right:r.right}; })")
        assert boxes[0]["right"] <= boxes[1]["left"], boxes
        page.screenshot(path=str(root / f"completed-{code}-light.png"), animations="disabled")
    page.locator("#btnToggleLog").click()
    expect(page.locator("#logConsole")).to_contain_text(str(target))
    page.locator("#btnToggleLog").click()
    results["long_result_no_overlap_and_language_keeps_result"] = True

    # Missing result exercises the real Open button -> Python -> visible error.
    target.unlink()
    page.locator("#btnOpenResult").click()
    expect(page.locator("#statusText")).to_contain_text("no longer exists")
    results["open_missing_result_error"] = True
    assert app.secondary_launch([second]) == 0
    expect(page.locator("#panInputs .source-info")).to_have_attribute("title", str(second))
    convert(root / "второй экземпляр.html")
    page.locator("#btnQueueBack").click()
    assert len([p for p in app.process_commands() if p["Name"].lower() == "docforge.exe"]) == 1
    results["second_exe_handoff_and_conversion"] = True

    if open_docx:
        from zipfile import ZipFile
        from xml.etree import ElementTree as ET
        page.locator("#panFormatSelect").select_option("docx")
        expect(page.locator("#panOutput")).to_have_value(str(second.with_suffix(".docx")))
        word_result = root / "Б05 открыть результат.docx"
        page.locator("#panOutput").fill(str(word_result))
        page.evaluate("() => { window.__b05Completed = null; }")
        page.locator("#panConvertBtn").click()
        page.wait_for_function("() => !!window.__b05Completed")
        completion = page.evaluate("() => window.__b05Completed")
        assert completion["ok"] == 1 and completion["failed"] == 0
        # This locally generated fixture has no active content or external relationships.
        with ZipFile(word_result) as archive:
            assert archive.testzip() is None
            assert not any("vbaProject" in name or name.startswith("word/embeddings/") for name in archive.namelist())
            for name in archive.namelist():
                if name.endswith((".xml", ".rels")):
                    xml = ET.fromstring(archive.read(name))
                    if name.endswith(".rels"):
                        assert not any(rel.get("TargetMode") == "External" for rel in xml)
        assert not Path(str(word_result) + ":Zone.Identifier").exists()
        script = Path(__file__).with_name("check_opened_word.ps1")
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        page.locator("#btnOpenResult").click()
        checked = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
                                  "-DesktopName", app.desktop_name(), "-DocumentPath", str(word_result)],
                                 capture_output=True, timeout=50, creationflags=0x08000000)
        (root / "word-open.stdout.txt").write_bytes(checked.stdout)
        (root / "word-open.stderr.txt").write_bytes(checked.stderr)
        assert checked.returncode == 0, checked.stderr.decode("utf-8", errors="replace")
        results["system_open_docx_in_word"] = json.loads(checked.stdout.decode("utf-8-sig"))
        page.locator("#btnQueueBack").click()
        page.locator("#panFormatSelect").select_option("html")
        expect(page.locator("#panOutput")).to_have_value(str(second.with_suffix(".html")))

    # A preset and settings changed WITHOUT starting another conversion must survive restart.
    results["shell_screens"] = check_shell(page, root)
    page.locator("#panSavePresetBtn").click()
    page.locator("#presetNameInput").fill("Б05 HTML")
    page.locator("#btnConfirmSavePreset").click()
    expect(page.locator("#modalSavePreset")).not_to_be_visible()
    persisted("pandoc/last_preset", "Б05 HTML")
    page.locator('.nav-tab[data-tab="markitdown"]').click()
    if page.locator("#midExtractImages").is_checked():
        page.locator("#midExtractImages").locator("..").click()
    persisted("markitdown/extract_images", False)
    page.locator('.nav-tab[data-tab="pandoc"]').click()
    language("ru")
    persisted("ui/language", "ru")
    # Both themes in both languages, finish on original light theme expected by harness.
    for code in ("ru", "en"):
        language(code)
        page.locator('[data-set-theme="dark"]').click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.screenshot(path=str(root / f"settings-{code}-dark.png"), animations="disabled")
        page.locator('[data-set-theme="light"]').click()
        expect(page.locator("html")).to_have_attribute("data-theme", "light")
    language("ru")
    persisted("ui/theme", "light")
    results["settings_saved_without_conversion"] = True
    return results
