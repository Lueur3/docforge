"""Opt-in B08 source WebView2 cycle; real registry and shortcuts in test namespaces."""
import argparse
import json
from pathlib import Path
import socket
import sys
import uuid
import winreg

from playwright.sync_api import expect, sync_playwright
from check_webview2 import DesktopApp, wait_until, cdp_ready, conversion_baseline
from docforge.core.paths import find_bundled_pandoc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--artifacts', type=Path, required=True)
    args = parser.parse_args()
    pandoc = find_bundled_pandoc()
    if not pandoc or not pandoc.is_file():
        parser.error('Set PYPANDOC_PANDOC to the full path of pandoc.exe')
    run = args.artifacts.resolve() / ('integration-' + uuid.uuid4().hex[:8])
    run.mkdir(parents=True)
    source = Path(__file__).resolve().parents[1]
    namespace = 'Software\\DocForgeTests\\' + uuid.uuid4().hex
    fixture = run / 'входной файл с пробелами.md'
    fixture.write_text('# Проверка WebView2\n\nТест интеграции.\n', encoding='utf-8')
    wrapper = run / 'launch.py'
    wrapper.write_text(f'''
import sys
from pathlib import Path
sys.path.insert(0, {str(source)!r})
from docforge.core import winintegration as wi
import docforge.api as api
wi._ASSOCIATIONS = {namespace!r}
wi._SHELL_KEY = {namespace!r} + r"\\{{ext}}\\shell\\{{verb}}"
wi.sendto_dir = lambda: Path({str(run / 'SendTo')!r})
api.MENU_EXTS = ['.md']
from docforge.app import main
main()
''', encoding='utf-8')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    app = DesktopApp(Path(sys.executable).with_name('pythonw.exe'), fixture, run, port,
                     arguments=[str(wrapper)],
                     extra_environment={'PYTHONUTF8': '1', 'PYPANDOC_PANDOC': str(pandoc.resolve())})
    result = {'namespace': namespace, 'source': str(source), 'mode': 'source, isolated namespace'}
    try:
        wait_until(lambda: cdp_ready(port))
        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
            page = browser.contexts[0].pages[0]
            page.wait_for_function('() => document.querySelector("#panFormatSelect").options.length > 5')
            page.locator('#btnIntegration').click()
            menu = page.locator('#chkContextMenu')
            sendto = page.locator('#chkSendTo')
            apply = page.locator('#btnApplyIntegration')
            cancel = page.locator('#btnDismissIntegration')
            expect(menu).to_be_enabled()
            expect(apply).to_be_disabled()
            menu.check()
            sendto.check()
            expect(apply).to_be_enabled()
            cancel.click()
            expect(menu).not_to_be_checked()
            expect(sendto).not_to_be_checked()
            expect(apply).to_be_disabled()
            assert not (run / 'SendTo/DocForge.lnk').exists()
            menu.check()
            sendto.check()
            apply.click()
            expect(menu).to_be_enabled(timeout=30000)
            expect(apply).to_be_disabled()
            expect(menu).to_be_checked()
            expect(sendto).to_be_checked()
            page.screenshot(path=str(run / 'applied.png'))
            result['apply_and_discard'] = True
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, namespace + r'\.md\shell\DocForge\command') as key:
                command = winreg.QueryValueEx(key, '')[0]
            # Execute exactly the registered command, with the selected file substituted.
            # secondary_launch uses CreateProcess on the same private desktop/job.
            import shlex
            parts = shlex.split(command.replace('%1', str(fixture)), posix=False)
            paths = [Path(p.strip('"')) for p in parts[1:]]
            assert app.secondary_launch(paths) == 0
            wait_until(lambda: page.locator('#panInputs .source-info').get_attribute('title') == str(fixture))
            result['registered_command_handoff'] = True
            from docforge.core import winintegration as wi
            shortcut = run / 'SendTo/DocForge.lnk'
            data = json.loads(wi._powershell(
                f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({wi._quote(shortcut)}); "
                "@{target=$s.TargetPath; arguments=$s.Arguments} | ConvertTo-Json -Compress"))
            assert Path(data['target']).samefile(app.exe)
            second = run / 'второй файл.md'
            second.write_text(fixture.read_text(encoding='utf-8'), encoding='utf-8')
            assert app.secondary_launch([Path(data['arguments'].strip('"')), second]) == 0
            wait_until(lambda: page.locator('#panInputs .source-info').get_attribute('title') == str(second))
            result['shortcut_target_handoff'] = True
            result['conversion'] = conversion_baseline(page, run, fixture)
            assert all(item['success'] for item in result['conversion'].values()), result['conversion']
            page.locator('#btnIntegration').click()
            expect(menu).to_be_enabled()
            expect(menu).to_be_checked()
            expect(sendto).to_be_checked()
            page.locator('#removal summary').click()
            expect(page.locator('#cleanupData')).to_be_hidden()
            page.once('dialog', lambda dialog: dialog.dismiss())
            page.locator('#btnPrepareRemoval').click()
            assert (run / 'SendTo/DocForge.lnk').exists()
            page.locator('[data-tab="pandoc"]').click()
            page.locator('#btnIntegration').click()
            expect(menu).to_be_enabled()
            expect(page.locator('#btnPrepareRemoval')).to_be_hidden()
            page.locator('#removal summary').click()
            assert not page.locator('#cleanupData').is_checked()
            assert not page.locator('#cleanupMiKTeX').is_checked()
            assert not page.locator('label:has(#cleanupMiKTeX)').is_visible()
            page.once('dialog', lambda dialog: dialog.accept())
            page.locator('#btnPrepareRemoval').click()
            expect(menu).to_be_enabled(timeout=30000)
            expect(menu).not_to_be_checked()
            expect(sendto).not_to_be_checked()
            wait_until(lambda: not (run / 'SendTo/DocForge.lnk').exists())
            response = page.evaluate('() => window.pywebview.api.get_windows_integration()')
            assert not response['context_menu'] and not response['sendto'], response
            page.screenshot(path=str(run / 'prepared.png'))
            result['prepare_removal'] = True
            browser.close()
        result['success'] = True
    finally:
        # The venv pythonw launcher owns a child interpreter hosting the window.
        import ctypes as C
        from ctypes import wintypes as W
        @app.callback_type
        def find_window(hwnd, _):
            title = C.create_unicode_buffer(256)
            app.user.GetWindowTextW(hwnd, title, len(title))
            if title.value == 'DocForge':
                pid = W.DWORD()
                app.user.GetWindowThreadProcessId(hwnd, C.byref(pid))
                app.process.pid = pid.value
            return True
        app.user.EnumDesktopWindows(app.desktop, find_window, 0)
        app.close()
        result.update(exit_code=app.exit_code, cleanup=app.cleanup_complete,
                      desktop_unchanged=app.before == app.input_desktop())
        (run / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(run)
        # Only the unique disposable namespace is eligible for recursive cleanup.
        def delete(key):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                children = [winreg.EnumKey(handle, i) for i in range(winreg.QueryInfoKey(handle)[0])]
            for child in children:
                delete(key + '\\' + child)
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        try:
            delete(namespace)
        except FileNotFoundError:
            pass


if __name__ == '__main__':
    main()
