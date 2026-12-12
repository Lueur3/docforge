"""Opt-in B07 real downloads, retry/cancel and private-desktop EXE acceptance.

Network errors use a local CONNECT proxy; successful requests tunnel real TLS to
publishers. Never replaces the user's installed application or component stores.
"""
import argparse
import hashlib
import json
import os
import select
import socket
import socketserver
import threading
import time
import traceback
import uuid
from pathlib import Path

import pymupdf
from playwright.sync_api import expect, sync_playwright

from check_webview2 import (DesktopApp, cdp_ready, digest, snapshot_windows_integration,
                           snapshot_working_profile, verify_bundle, wait_until)
from check_latex_component import snapshot as snapshot_ini


def snapshot_component_registry():
    import winreg
    result={}
    def visit(hive,path):
        try:
            with winreg.OpenKey(hive,path) as key:
                result[f'{hive}\\{path}']=True
                for i in range(winreg.QueryInfoKey(key)[1]):
                    name,value,kind=winreg.EnumValue(key,i)
                    result[f'{hive}\\{path}\\{name}']=hashlib.sha256(repr((value,kind)).encode()).hexdigest()
                children=[winreg.EnumKey(key,i) for i in range(winreg.QueryInfoKey(key)[0])]
            for child in children:visit(hive,path+'\\'+child)
        except FileNotFoundError:pass
    for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):visit(hive,r'Software\MiKTeX.org')
    for hive,path in [(winreg.HKEY_CURRENT_USER,r'Environment'),
                      (winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment')]:
        with winreg.OpenKey(hive,path) as key:
            try:result[f'{hive}\\{path}\\PATH']=hashlib.sha256(repr(winreg.QueryValueEx(key,'PATH')).encode()).hexdigest()
            except FileNotFoundError:result[f'{hive}\\{path}\\PATH']=None
    return result


def assess_component_registry(before, after):
    import winreg
    changed=[name for name in sorted(before.keys()|after.keys()) if before.get(name)!=after.get(name)]
    prefix=f'{winreg.HKEY_CURRENT_USER}\\Software\\MiKTeX.org\\MiKTeX\\2.9\\'
    # MiKTeX's daily housekeeping stamps do not configure installation or paths.
    # Keep these changes visible; no other value is exempted from the gate.
    housekeeping={prefix+'Core\\LastUserMaintenance',prefix+'Setup\\LastUserDiagnose'}
    return {'registry_changed_values':changed,
            'registry_service_metadata_changed':[name for name in changed if name in housekeeping],
            'miktex_registry_and_windows_path_unchanged':not changed,
            'miktex_settings_and_windows_path_unchanged':not any(name not in housekeeping for name in changed)}


class Proxy(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        super().__init__(('127.0.0.1', 0), Tunnel)
        self.mode = 'fail'
        self.events = []
        self.changed = threading.Event()
        self.thread = threading.Thread(target=self.serve_forever, daemon=True)
        self.thread.start()

    def set_mode(self, mode):
        self.changed.set()
        self.mode = mode
        self.changed = threading.Event()

    def close(self):
        self.changed.set()
        self.shutdown();self.server_close();self.thread.join(3)


class Tunnel(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(15)
        self.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        first = self.rfile.readline(16384).decode('ascii', errors='replace').strip()
        if not first:return
        while self.rfile.readline(16384).strip():pass
        event = {'request':first, 'mode':self.server.mode, 'bytes':0}
        self.server.events.append(event)
        try:
            if event['mode'] == 'hold':
                self.server.changed.wait(12)
                self.connection.sendall(b'HTTP/1.1 502 Interrupted test connection\r\nContent-Length: 0\r\n\r\n')
                return
            if event['mode'] == 'fail':
                self.connection.sendall(b'HTTP/1.1 502 Controlled network failure\r\nContent-Length: 0\r\n\r\n')
                return
            method, authority, _ = first.split(' ', 2)
            if method != 'CONNECT':raise ValueError(first)
            host, port = authority.rsplit(':',1)
            if port != '443':raise ValueError('Only TLS download tunnels are allowed')
            with socket.create_connection((host,int(port)),timeout=15) as remote:
                remote.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                remote.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,1048576)
                self.connection.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,1048576)
                self.connection.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
                while True:
                    if self.server.mode=='hold':
                        event['held']=True
                        self.server.changed.wait(12)
                        return
                    if self.server.mode=='fail':
                        event['interrupted']=True
                        return
                    ready,_,_=select.select([self.connection,remote],[],[],30)
                    if not ready:return
                    for source in ready:
                        data=source.recv(65536)
                        if not data:return
                        destination=remote if source is self.connection else self.connection
                        destination.sendall(data)
                        event['bytes']+=len(data)
        except (OSError,ValueError) as error:
            event['error']=str(error)


def open_components(page):
    if not page.locator('#modalComponents').is_visible():page.locator('#btnComponents').click()
    page.wait_for_function("() => !document.querySelector('#btnCheckComponents').disabled",timeout=90000)
    def checked():
        value=page.evaluate('() => window.pywebview.api.get_initial_state()')['components']
        return value if not value.get('checking') else None
    return wait_until(checked,timeout=90)


def terminal(page, timeout=900000):
    def finished():
        state=page.evaluate('() => window.pywebview.api.get_installation_state()')
        return state if not state['active'] and state['status'] in ('ready','error','cancelled') else None
    result=wait_until(finished,timeout=timeout/1000)
    page.wait_for_function("() => !document.querySelector('#btnCheckComponents').disabled",timeout=90000)
    return result


def install(page,name):
    button=page.locator(f'.component-install[data-component="{name}"]')
    expect(button).to_be_enabled(timeout=90000)
    serial=page.evaluate('() => window.__b07StartSerial')
    button.click()
    page.wait_for_function('previous => window.__b07StartSerial > previous',arg=serial)
    assert page.evaluate('() => window.__b07StartResponse.status')=='started'
    return button


def no_publish(run,name):
    root=run/'data/components'
    assert not (root/name).exists(), name
    assert not list(root.glob('.install-*')), list(root.glob('.install-*'))


def operation(page, run, name):
    status=page.evaluate('() => window.pywebview.api.check_components()')
    item=status['details'][name]
    assert item['status']=='ready' and item['ownership']=='managed', item
    assert Path(item['path']).resolve().is_relative_to((run/'data/components'/name).resolve()),item
    if name in ('chromium','miktex'):
        page.locator('#btnDismissComponents').click()
        page.locator('.nav-tab[data-tab="pandoc"]').click()
        source=run/'проверка Б07.md'
        source.write_text('# Б07\n\nКириллица и реальная установка.\n\n```python\nprint(42)\n```\n',encoding='utf-8')
        target=run/(name+'-'+uuid.uuid4().hex[:6]+'.pdf')
        page.evaluate("p => window.docforge.onIncomingFiles({paths:[p],tab:'pandoc'})",str(source))
        page.locator('#panFormatSelect').select_option('pdf')
        if not page.locator('#panSettingsCard').evaluate("e => e.classList.contains('open')"):
            page.locator('#panSettingsToggle').click()
        page.locator('#panEngineSelect').select_option('latex' if name=='miktex' else 'chromium')
        page.locator('#panHighlightSelect').select_option('tango')
        page.locator('#panOutput').fill(str(target))
        page.evaluate('() => window.__b07Completion=null')
        page.locator('#panConvertBtn').click()
        page.wait_for_function('() => window.__b07Completion !== null',timeout=90000)
        completed=page.evaluate('() => window.__b07Completion')
        assert (completed['ok'],completed['failed'])==(1,0),completed
        with pymupdf.open(target) as document:
            text=''.join(page.get_text() for page in document)
            assert 'Б07' in text and 'print' in text,text
        item={**item,'output':str(target),'pdf_sha256':digest(target)}
        open_components(page)
    # ffmpeg's real WAV decode is performed by check_components in the EXE.
    return item


def session(exe,run,fixture,proxy,action):
    run.mkdir(parents=True,exist_ok=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    address='http://127.0.0.1:'+str(proxy.server_address[1])
    app=DesktopApp(exe,fixture,run,port,extra_environment={'HTTPS_PROXY':address,'HTTP_PROXY':address,
        'ALL_PROXY':address,'NO_PROXY':'127.0.0.1,localhost'},close_timeout_ms=20000)
    result={}
    try:
        wait_until(lambda:cdp_ready(port))
        with sync_playwright() as driver:
            browser=driver.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
            page=next(p for c in browser.contexts for p in c.pages if 'index.html' in p.url)
            page.set_default_timeout(20000)
            page.wait_for_function("() => document.querySelector('#panFormatSelect').options.length>5",timeout=45000)
            page.evaluate('''() => {const old=window.docforge.onCompleted;
                window.docforge.onCompleted=data=>{window.__b07Completion=data;return old(data);};
                const start=window.pywebview.api.install_component;
                window.__b07StartSerial=0;
                window.pywebview.api.install_component=async name=>{
                    const response=await start(name);window.__b07StartResponse=response;
                    window.__b07StartSerial++;return response;};}''')
            result=action(page,app)
    finally:app.close()
    result.update(exit_code=app.exit_code,graceful_close=app.closed_gracefully,
                  desktop_unchanged=app.input_desktop()==app.before,
                  remaining_before_cleanup=app.remaining_converters,cleanup=app.cleanup_complete)
    assert app.exit_code==0 and app.closed_gracefully and app.cleanup_complete,result
    assert result['desktop_unchanged'] and not app.remaining_converters,result
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe',type=Path,required=True)
    parser.add_argument('--artifacts',type=Path,required=True)
    parser.add_argument('--components',nargs='+',choices=['ffmpeg','chromium','miktex'],default=['ffmpeg','chromium','miktex'])
    parser.add_argument('--skip-faults',action='store_true')
    args=parser.parse_args()
    run=args.artifacts.resolve()/('installation-'+uuid.uuid4().hex[:8]);run.mkdir(parents=True)
    fixture=run/'вход.md';fixture.write_text('# Б07\n',encoding='utf-8')
    report={'success':False,'run':str(run),'sessions':[]}
    profile=snapshot_working_profile();integration=snapshot_windows_integration()
    roots=[Path(os.environ['APPDATA'])/'MiKTeX',Path(os.environ['LOCALAPPDATA'])/'MiKTeX',
           Path(os.environ['LOCALAPPDATA'])/'Programs/MiKTeX']
    ini=snapshot_ini(roots)
    registry=snapshot_component_registry()
    (run/'registry-before.json').write_text(json.dumps(registry,indent=2),encoding='utf-8')
    system_pandoc=Path(os.environ['LOCALAPPDATA'])/'Pandoc/pandoc.exe'
    pandoc_hash=digest(system_pandoc) if system_pandoc.is_file() else None
    proxy=Proxy()
    try:
        report['build']=verify_bundle(args.exe.resolve(),Path(__file__).resolve().parents[1])
        for name in args.components:
            component_run=run/name
            def cycle(page,app):
                before=open_components(page)
                assert not before[name],before['details'][name]
                unselected=[other for other in ['ffmpeg','chromium','miktex'] if other!=name]
                result={'component':name,'initial':before['details'][name]}
                if not args.skip_faults:
                    proxy.set_mode('fail');offset=len(proxy.events)
                    install(page,name)
                    failure=terminal(page,90000)
                    assert failure['status']=='error',failure
                    assert any(x['mode']=='fail' for x in proxy.events[offset:]),proxy.events[offset:]
                    no_publish(component_run,name)
                    page.screenshot(path=str(component_run/'network-error.png'))
                    result['network_error']=failure
                    proxy.set_mode('allow' if name=='miktex' else 'hold');offset=len(proxy.events)
                    install(page,name)
                    if name=='miktex':
                        wait_until(lambda:any(p['Name'].lower()=='miktexsetup_standalone.exe'
                                              for p in app.process_commands()),timeout=45)
                        proxy.set_mode('hold')
                        wait_until(lambda:any(x.get('held') for x in proxy.events[offset:]),timeout=30)
                    else:
                        wait_until(lambda:len(proxy.events)>offset,timeout=30)
                    expect(page.locator('#btnCancelInstall')).to_be_visible(timeout=5000)
                    for button in page.locator('.component-install').all():expect(button).to_be_disabled()
                    assert page.evaluate('() => window.pywebview.api.install_component("chromium")')['status']=='busy'
                    page.locator('#btnDismissComponents').click()
                    page.locator('#btnComponents').click()
                    expect(page.locator('#btnCancelInstall')).to_be_visible()
                    page.locator('#btnCancelInstall').click()
                    proxy.set_mode('fail')
                    cancelled=terminal(page,30000)
                    assert cancelled['status']=='cancelled',cancelled
                    no_publish(component_run,name)
                    result['cancel']=cancelled
                proxy.set_mode('allow');offset=len(proxy.events)
                install(page,name)
                installed=terminal(page)
                assert installed['status']=='ready',installed
                assert any(x['mode']=='allow' and x['bytes']>10000 for x in proxy.events[offset:]),'No real network download'
                for other in unselected:assert not (component_run/'data/components'/other).exists(),other
                result['installed']=installed
                result['operation']=operation(page,component_run,name)
                page.screenshot(path=str(component_run/'ready-en-dark.png'))
                assert page.locator('#modalComponents').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
                return result
            report['sessions'].append(session(args.exe.resolve(),component_run,fixture,proxy,cycle))
            def restart(page,app):
                status=open_components(page)
                assert status[name] and status['details'][name]['ownership']=='managed',status
                expect(page.locator(f'.component-install[data-component="{name}"]')).to_be_disabled()
                return {'component':name,'restart_operation':operation(page,component_run,name)}
            report['sessions'].append(session(args.exe.resolve(),component_run,fixture,proxy,restart))
            (run/'progress.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        if not args.skip_faults:
            close_run=run/'close-during-install'
            def close_active(page,app):
                open_components(page);proxy.set_mode('hold');offset=len(proxy.events)
                install(page,'chromium')
                wait_until(lambda:len(proxy.events)>offset,timeout=30)
                processes=app.process_commands()
                assert any(p['Name'].lower()=='node.exe' for p in processes),processes
                return {'close_during_install':True,'active_processes':processes}
            report['sessions'].append(session(args.exe.resolve(),close_run,fixture,proxy,close_active))
            no_publish(close_run,'chromium')
        report['success']=True
    except Exception:
        report['error']=traceback.format_exc()
    finally:
        proxy.close();report['network']=proxy.events
        report['working_profile_unchanged']=profile==snapshot_working_profile()
        report['integration_unchanged']=integration==snapshot_windows_integration()
        report['miktex_ini_unchanged']=ini==snapshot_ini(roots)
        report['miktex_ini_count']=len(ini)
        after_registry=snapshot_component_registry()
        (run/'registry-after.json').write_text(json.dumps(after_registry,indent=2),encoding='utf-8')
        report.update(assess_component_registry(registry,after_registry))
        report['pandoc_unchanged']=pandoc_hash==(digest(system_pandoc) if system_pandoc.is_file() else None)
        report['success']=report['success'] and all(report[k] for k in ['working_profile_unchanged','integration_unchanged','miktex_ini_unchanged','pandoc_unchanged','miktex_settings_and_windows_path_unchanged'])
        (run/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in report.items() if k not in ('sessions','network')},ensure_ascii=True,indent=2))
    return 0 if report['success'] else 1


if __name__=='__main__':raise SystemExit(main())
