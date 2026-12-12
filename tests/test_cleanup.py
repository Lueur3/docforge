"""Cleanup acceptance against real filesystem, current SID and PowerShell."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docforge.core import components, winintegration

HELPER=Path(__file__).resolve().parents[1]/'docforge/resources/cleanup.ps1'
PS=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'

class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name).resolve()
        self.app=self.root/'app'; self.app.mkdir()
        self.data=self.root/'data'; self.data.mkdir()
        self.report=self.root/'report.json'
        self.call('-Register')

    def tearDown(self):
        self.temp.cleanup()

    def call(self,*args,ok=True):
        result=subprocess.run([str(PS),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(HELPER),'-Application',str(self.app),'-DataDirectory',str(self.data),'-Report',str(self.report),*args],capture_output=True,timeout=60)
        self.assertEqual(result.returncode,0 if ok else 1,result.stderr.decode(errors='replace') + self.report.read_text(encoding='utf-8-sig'))
        report=json.loads(self.report.read_text(encoding='utf-8-sig'))
        self.assertEqual(report['success'],ok,report)
        return report

    def test_register_portable_copy_with_spaces(self):
        app = self.root / "Копия DocForge"
        app.mkdir()
        with patch.object(winintegration, "app_dir", return_value=app), \
             patch.dict(os.environ, {"DOCFORGE_DATA": str(self.data), "TEMP": str(self.root)}):
            winintegration.register_cleanup_owner()
        owner = json.loads((app / ".docforge-owner.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(Path(owner["application"]), app)
        self.assertIn(str(self.data), owner["profiles"])

    def install(self,name='ffmpeg'):
        entry=self.data/'components'/name/'tool.exe'
        entry.parent.mkdir(parents=True,exist_ok=True)
        entry.write_bytes(b'installed binary')
        with patch.dict(os.environ,{'DOCFORGE_DATA':str(self.data)}),patch.object(components,'app_dir',return_value=self.app):
            components.record_install(name,entry,version='1.0',source='https://example.org/archive')
        return entry

    def test_components_removed_documents_and_data_kept(self):
        entry=self.install(); unknown=entry.parent/'document.md'; unknown.write_text('keep')
        settings=self.data/'settings.json'; settings.write_text('{}')
        self.call()
        self.assertFalse(entry.exists()); self.assertTrue(unknown.exists()); self.assertTrue(settings.exists())
        self.call()

    def test_miktex_defaults_to_keep_explicit_removes(self):
        entry=self.install('miktex'); self.call(); self.assertTrue(entry.exists())
        self.call('-RemoveMiKTeX'); self.assertFalse(entry.exists())

    def test_miktex_prompt_requires_verified_ownership_and_never_deletes(self):
        def eligible():
            return subprocess.run(
                [str(PS), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                 '-File', str(HELPER), '-Application', str(self.app), '-Report', str(self.report),
                 '-RemoveData', '-CheckMiKTeX'], capture_output=True, timeout=30,
            ).returncode

        settings = self.data / 'settings.json'
        settings.write_text('{}')
        self.assertEqual(eligible(), 2)
        entry = self.install('miktex')
        self.assertEqual(eligible(), 0)
        self.assertTrue(entry.exists())
        entry.write_bytes(b'changed')
        self.assertEqual(eligible(), 2)
        entry = self.install('miktex')
        marker = entry.parent / components.RECEIPT
        receipt = json.loads(marker.read_text())
        receipt['application'] = str(self.root / 'other')
        marker.write_text(json.dumps(receipt))
        self.assertEqual(eligible(), 2)
        self.assertTrue(settings.exists())
        self.assertTrue(entry.exists())

    def test_changed_payload_preserved(self):
        entry=self.install(); entry.write_bytes(b'changed')
        self.call(); self.assertTrue(entry.exists())

    def test_legacy_and_foreign_receipts_preserved(self):
        entry=self.install(); marker=entry.parent/components.RECEIPT
        data=json.loads(marker.read_text()); data.pop('files'); marker.write_text(json.dumps(data))
        self.call(); self.assertTrue(entry.exists())
        data['application']=str(self.root/'other'); marker.write_text(json.dumps(data))
        self.call(); self.assertTrue(entry.exists())

    def test_explicit_data_removal_preserves_documents(self):
        (self.data/'settings.json').write_text('{}'); doc=self.data/'source.docx'; doc.write_bytes(b'document')
        self.call('-RemoveData'); self.assertFalse((self.data/'settings.json').exists()); self.assertTrue(doc.exists())

    def test_other_client_preserves_shared_settings(self):
        settings=self.data/'settings.json'; settings.write_text('{}')
        other=self.root/'other'; other.mkdir()
        (self.data/'.owners/other.json').write_text(json.dumps({'application':str(other)}))
        self.call('-RemoveData'); self.assertTrue(settings.exists())

    def test_junction_prevents_all_mutation(self):
        entry=self.install(); outside=self.root/'outside'; outside.mkdir(); keep=outside/'keep.txt'; keep.write_text('keep')
        junction=entry.parent/'linked'
        subprocess.run(['cmd','/c','mklink','/J',str(junction),str(outside)],check=True,capture_output=True)
        try:
            self.call(ok=False); self.assertTrue(entry.exists()); self.assertTrue(keep.exists())
        finally:
            junction.rmdir()

    def test_profile_owner_mismatch_refused(self):
        owner=self.app/'.docforge-owner.json'; value=json.loads(owner.read_text(encoding='utf-8-sig')); value['sid']='S-1-0-0'; owner.write_text(json.dumps(value))
        self.call(ok=False)

    def test_locked_component_prevents_removal(self):
        entry=self.install()
        import ctypes as c
        from ctypes import wintypes as w
        kernel=c.WinDLL('kernel32',use_last_error=True)
        kernel.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,c.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
        kernel.CreateFileW.restype=w.HANDLE
        kernel.CloseHandle.argtypes=[w.HANDLE]
        handle=kernel.CreateFileW(str(entry),0x80000000,0,None,3,0,None)
        try:
            self.call(ok=False); self.assertTrue(entry.exists())
        finally:
            kernel.CloseHandle(handle)
        self.call(); self.assertFalse(entry.exists())

    def test_partial_payload_retries(self):
        entry=self.install(); extra=entry.parent/'extra.dll'; extra.write_bytes(b'payload')
        with patch.dict(os.environ,{'DOCFORGE_DATA':str(self.data)}),patch.object(components,'app_dir',return_value=self.app):
            components.record_install('ffmpeg',entry,version='1.0',source='https://example.org/archive')
        extra.unlink()
        self.call(); self.assertFalse(entry.exists())

    def test_multiple_registered_data_directories(self):
        first=self.install()
        original=self.data
        self.data=self.root/'second'; self.data.mkdir()
        self.call('-Register')
        second=self.install()
        self.data=original
        result=subprocess.run([str(PS),'-NoProfile','-ExecutionPolicy','Bypass','-File',str(HELPER),'-Application',str(self.app),'-Report',str(self.report)],capture_output=True,timeout=60)
        self.assertEqual(result.returncode,0,self.report.read_text(encoding='utf-8-sig'))
        self.assertFalse(first.exists()); self.assertFalse(second.exists())

    def test_copied_application_registers_separate_owner(self):
        import shutil
        other=self.root/'copy'; other.mkdir()
        shutil.copyfile(self.app/'.docforge-owner.json',other/'.docforge-owner.json')
        self.app=other
        self.call('-Register')
        owner=json.loads((other/'.docforge-owner.json').read_text(encoding='utf-8-sig'))
        self.assertEqual(owner['application'],str(other))
        self.assertEqual(len(list((self.data/'.owners').glob('*.json'))),2)

    def test_corrupt_receipt_preserved_without_blocking_cleanup(self):
        entry=self.install()
        (entry.parent/components.RECEIPT).write_text('{broken json')
        report=self.call()
        self.assertTrue(entry.exists())
        self.assertTrue(report['preserved'])

    def test_changed_auxiliary_file_kept_while_owned_binary_removed(self):
        entry=self.install('miktex')
        auxiliary=entry.parent/'runtime.log'; auxiliary.write_bytes(b'initial log')
        with patch.dict(os.environ,{'DOCFORGE_DATA':str(self.data)}),patch.object(components,'app_dir',return_value=self.app):
            components.record_install('miktex',entry,version='1.0',source='https://example.org/archive')
        auxiliary.write_bytes(b'log changed after real use')
        report=self.call('-RemoveMiKTeX')
        self.assertFalse(entry.exists()); self.assertTrue(auxiliary.exists())
        self.assertTrue(any('changed file' in str(value) for value in report['preserved']))

    def test_running_private_component_prevents_cleanup(self):
        import shutil
        from docforge.core.batch import BatchRunner
        entry=self.data/'components/ffmpeg/tool.exe'; entry.parent.mkdir(parents=True)
        shutil.copyfile(Path(os.environ['SystemRoot'])/'System32/cmd.exe',entry)
        with patch.dict(os.environ,{'DOCFORGE_DATA':str(self.data)}),patch.object(components,'app_dir',return_value=self.app):
            components.record_install('ffmpeg',entry,version='1.0',source='https://example.org/archive')
        process=subprocess.Popen([str(entry),'/c','ping -n 20 127.0.0.1 >nul'],creationflags=0x08000000)
        try:
            report=self.call(ok=False)
            self.assertIn('Component is in use',report['error'])
            self.assertTrue(entry.exists())
        finally:
            BatchRunner._stop_process(process)
            process.wait(timeout=10)

    def test_preflight_is_not_completion(self):
        entry=self.install()
        report=self.call('-Preflight')
        self.assertEqual(report['phase'],'preflight'); self.assertTrue(entry.exists())
        report=self.call()
        self.assertEqual(report['phase'],'complete'); self.assertFalse(entry.exists())

    def test_unicode_application_and_data_paths(self):
        self.app=self.root/'приложение'; self.app.mkdir()
        self.data=self.root/'данные'; self.data.mkdir()
        self.call('-Register')
        entry=self.install()
        self.call()
        self.assertFalse(entry.exists())

if __name__=='__main__': unittest.main()
