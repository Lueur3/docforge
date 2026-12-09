"""Installation boundaries, transaction recovery and cancellation of real children."""
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from docforge.api import Api
from docforge.core import components, installer, paths


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.environment = patch.dict(os.environ, {'DOCFORGE_DATA': str(self.root / 'data')})
        self.environment.start()
        self.probe = patch.object(components, 'probe_ffmpeg', side_effect=lambda path=None:
            {'status': 'ready', 'version': 'test', 'detail': ''} if path else {'status': 'missing'})
        self.probe.start()
        self.configure = patch.object(installer.ffmpeg, 'configure_pydub')
        self.configure.start()
        self.addCleanup(self.temporary.cleanup)
        self.addCleanup(self.environment.stop)
        self.addCleanup(self.probe.stop)
        self.addCleanup(self.configure.stop)

    def install(self, worker, action=None):
        def create(work, payload):
            binary = payload / 'ffmpeg.exe'
            binary.write_bytes(b'checked binary')
            return binary
        with patch.object(worker, '_install_ffmpeg', side_effect=action or create):
            worker.start()
            worker.join(15)
        self.assertFalse(worker.is_alive())
        return worker.snapshot()

    def no_partial(self):
        parent = paths.component_dir('ffmpeg').parent
        self.assertFalse(paths.component_dir('ffmpeg').exists())
        self.assertFalse(list(parent.glob('.install-*')))

    def test_only_selected_component_is_installed_with_valid_receipt(self):
        worker = installer.SetupWorker('ffmpeg')
        with patch.object(worker, '_install_chromium', side_effect=AssertionError('unselected')), \
             patch.object(worker, '_install_miktex', side_effect=AssertionError('unselected')):
            self.assertEqual(self.install(worker)['status'], 'ready')
        binary = paths.component_dir('ffmpeg') / 'ffmpeg.exe'
        self.assertEqual(components.ownership('ffmpeg', binary)['ownership'], 'managed')
        self.assertFalse(paths.component_dir('chromium').exists())
        self.assertFalse(paths.component_dir('miktex').exists())

    def test_network_failure_cleans_transaction_then_retry_succeeds(self):
        def interrupted(work, payload):
            (payload / 'ffmpeg.exe').write_bytes(b'partial')
            raise OSError('network disconnected')
        self.assertEqual(self.install(installer.SetupWorker('ffmpeg'), interrupted)['status'], 'error')
        self.no_partial()
        self.assertEqual(self.install(installer.SetupWorker('ffmpeg'))['status'], 'ready')

    def test_failed_real_operation_cannot_publish_or_record_ownership(self):
        with patch.object(components, 'probe_ffmpeg', side_effect=[{'status': 'missing'},
             {'status': 'broken', 'detail': 'decoder failed'}]):
            result = self.install(installer.SetupWorker('ffmpeg'))
        self.assertEqual(result['status'], 'error')
        self.assertIn('decoder failed', result['error'])
        self.no_partial()

    def test_receipt_write_failure_rolls_back_publish(self):
        with patch.object(components, 'record_install', side_effect=PermissionError('receipt denied')):
            self.assertEqual(self.install(installer.SetupWorker('ffmpeg'))['status'], 'error')
        self.no_partial()

    def test_failure_after_publish_cannot_leave_false_ready_component(self):
        with patch.object(components,'probe_ffmpeg',side_effect=[{'status':'missing'},
             {'status':'ready','version':'test','detail':''},
             {'status':'broken','detail':'relocated operation failed'}]):
            result=self.install(installer.SetupWorker('ffmpeg'))
        self.assertEqual(result['status'],'error')
        self.no_partial()

    def test_miktex_is_prepared_and_checked_at_final_location(self):
        worker=installer.SetupWorker('miktex');root=paths.component_dir('miktex')
        def prepare(work,payload):
            self.assertEqual(payload,root)
            binary=payload/'texmfs/install/miktex/bin/x64/xelatex.exe'
            binary.parent.mkdir(parents=True);binary.write_bytes(b'checked binary')
            return binary
        def probe(path=None):
            if path is None:return {'status':'missing'}
            self.assertTrue(path.is_relative_to(root))
            return {'status':'ready','version':'test','detail':''}
        with patch.object(worker,'_install_miktex',side_effect=prepare), \
             patch.object(components,'probe_latex',side_effect=probe):
            worker.start();worker.join(5)
        self.assertEqual(worker.snapshot()['status'],'ready')
        self.assertTrue((root/components.RECEIPT).is_file())

    def test_cancel_miktex_removes_only_new_unfinished_final_folder(self):
        worker=installer.SetupWorker('miktex');root=paths.component_dir('miktex');entered=threading.Event()
        def prepare(work,payload):
            self.assertEqual(payload,root)
            (payload/'partial').write_bytes(b'partial');entered.set()
            worker._cancel.wait(5);worker._check_cancel()
        with patch.object(worker,'_install_miktex',side_effect=prepare), \
             patch.object(components,'probe_latex',return_value={'status':'missing'}):
            worker.start();self.assertTrue(entered.wait(2));worker.cancel();worker.join(5)
        self.assertEqual(worker.snapshot()['status'],'cancelled')
        self.assertFalse(root.exists())
        self.assertFalse(list(root.parent.glob('.install-*')))

    def test_existing_unowned_folder_is_never_overwritten(self):
        root = paths.component_dir('ffmpeg')
        root.mkdir(parents=True)
        (root / 'precious.txt').write_text('keep')
        with patch.object(installer.SetupWorker, '_install_ffmpeg', side_effect=AssertionError('overwrite')):
            worker = installer.SetupWorker('ffmpeg');worker.run()
        self.assertEqual(worker.snapshot()['status'], 'error')
        self.assertEqual((root / 'precious.txt').read_text(), 'keep')
        self.assertFalse((root / components.RECEIPT).exists())

    def test_ready_external_component_is_not_downloaded_or_adopted(self):
        with patch.object(components, 'probe_ffmpeg', return_value={'status': 'ready'}), \
             patch.object(installer.SetupWorker, '_install_ffmpeg', side_effect=AssertionError('download')):
            worker = installer.SetupWorker('ffmpeg');worker.run()
        self.assertEqual(worker.snapshot()['status'], 'ready')
        self.no_partial()

    def test_cancel_during_transaction_cleans_up_and_allows_retry(self):
        worker = installer.SetupWorker('ffmpeg')
        entered = threading.Event()
        def interrupted(work, payload):
            (payload / 'ffmpeg.exe').write_bytes(b'partial')
            entered.set()
            worker._cancel.wait(5)
            worker._check_cancel()
        with patch.object(worker, '_install_ffmpeg', side_effect=interrupted):
            worker.start();self.assertTrue(entered.wait(5));worker.cancel();worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(worker.snapshot()['status'], 'cancelled')
        self.no_partial()
        self.assertEqual(self.install(installer.SetupWorker('ffmpeg'))['status'], 'ready')

    def test_cancel_before_start_downloads_nothing(self):
        worker = installer.SetupWorker('ffmpeg');worker.cancel()
        with patch.object(worker, '_install_ffmpeg', side_effect=AssertionError('download')):
            worker.run()
        self.assertEqual(worker.snapshot()['status'], 'cancelled')
        self.no_partial()

    def test_hash_mismatch_and_incomplete_body_are_rejected(self):
        worker = installer.SetupWorker('ffmpeg')
        class Response(io.BytesIO):
            url = 'https://publisher.test/artifact'
            headers = {'Content-Length': '8'}
        for body in (b'abcdefgh', b'abc'):
            with self.subTest(body=body), patch.object(installer.urllib.request, 'urlopen', return_value=Response(body)):
                with self.assertRaises(RuntimeError):
                    worker._download(Response.url, self.root / str(len(body)), '0' * 64)

    def test_verified_https_download_is_accepted(self):
        worker = installer.SetupWorker('ffmpeg')
        class Response(io.BytesIO):
            url = 'https://publisher.test/artifact'
            headers = {}
        target = self.root / 'download'
        with patch.object(installer.urllib.request, 'urlopen', return_value=Response(b'abc')):
            worker._download(Response.url, target, hashlib.sha256(b'abc').hexdigest())
        self.assertEqual(target.read_bytes(), b'abc')

    def test_slow_download_checks_cancellation_between_partial_reads(self):
        worker = installer.SetupWorker('ffmpeg')
        class Response(io.BytesIO):
            url = 'https://publisher.test/artifact'
            headers = {}
            def read1(self, size):
                worker.cancel()
                return b'x'
        with patch.object(installer.urllib.request, 'urlopen', return_value=Response()):
            with self.assertRaises(installer.InstallCancelled):
                worker._download(Response.url, self.root / 'partial', 'x')

    def test_http_redirect_is_rejected(self):
        worker = installer.SetupWorker('ffmpeg')
        class Response(io.BytesIO):
            url = 'http://publisher.test/artifact'
            headers = {}
        with patch.object(installer.urllib.request, 'urlopen', return_value=Response(b'abc')):
            with self.assertRaises(RuntimeError):
                worker._download('https://publisher.test/artifact', self.root / 'download', 'x')

    def test_archive_cannot_escape_or_create_links(self):
        worker = installer.SetupWorker('ffmpeg')
        for name in ('../escape.exe', '/escape.exe', 'C:/escape.exe', r'..\escape.exe', 'safe:stream'):
            archive = self.root / 'bad.zip'
            with zipfile.ZipFile(archive, 'w') as stream:stream.writestr(name, b'bad')
            with self.subTest(name=name), self.assertRaises(ValueError):
                worker._extract(archive, self.root / 'extract')
        archive = self.root / 'link.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            item = zipfile.ZipInfo('link');item.external_attr = 0o120777 << 16;stream.writestr(item, b'../escape')
        with self.assertRaises(ValueError):worker._extract(archive, self.root / 'extract')

    def test_os_lock_prevents_two_publishers_and_releases_after_error(self):
        with installer._installation_lock():
            with self.assertRaises(RuntimeError):
                with installer._installation_lock():pass
        with installer._installation_lock():pass

    def test_miktex_preparation_is_scoped_to_new_portable_copy(self):
        worker=installer.SetupWorker('miktex')
        payload=self.root/'portable';payload.mkdir()
        calls=[]
        def command(args, work, *, environment):
            calls.append((args,environment))
            if args[-1]=='install':
                binary=payload/'texmfs/install/miktex/bin/x64/xelatex.exe'
                binary.parent.mkdir(parents=True)
                binary.touch();binary.with_name('initexmf.exe').touch()
                config=payload/'texmfs/install/miktex/config/miktexstartup.ini'
                config.parent.mkdir(parents=True);config.write_text('[Auto]\nConfig=Portable\n')
        with patch.object(worker,'_download'),patch.object(worker,'_extract'), \
             patch.object(worker,'_command',side_effect=command), \
             patch.object(installer.pandoc,'get_pandoc_path',return_value='bundled-pandoc.exe'), \
             patch.dict(os.environ,{'MIKTEX_USERCONFIG':'external-config'}):
            binary=worker._install_miktex(self.root,payload)
        self.assertTrue(binary.is_relative_to(payload))
        for args,env in calls:
            self.assertNotIn('MIKTEX_USERCONFIG',env)
            if '--pdf-engine-opt=--enable-installer' in args:
                self.assertIn('--pdf-engine='+str(binary),args)
                self.assertEqual(env['MIKTEX_REPOSITORY'],installer.MIKTEX_REPOSITORY)
            else:
                self.assertIn('--use-registry=no',args)
                self.assertIn('--modify-path=no',args)
                self.assertIn('--portable='+str(payload),args)
        self.assertEqual(sum('--pdf-engine-opt=--enable-installer' in args for args,_ in calls),1)

    def test_miktex_cannot_fetch_packages_without_portable_startup(self):
        worker=installer.SetupWorker('miktex');payload=self.root/'not-portable';payload.mkdir()
        with patch.object(worker,'_download'),patch.object(worker,'_extract'), \
             patch.object(worker,'_command') as command:
            with self.assertRaises(RuntimeError):worker._install_miktex(self.root,payload)
        self.assertEqual(command.call_count,2)

    @unittest.skipUnless(os.name == 'nt', 'Windows junction boundary')
    def test_junction_parent_does_not_redirect_downloads(self):
        external = self.root / 'external';external.mkdir()
        parent = paths.component_dir('ffmpeg').parent
        parent.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['cmd.exe','/c','mklink','/J',str(parent),str(external)],check=True,
                       capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        worker = installer.SetupWorker('ffmpeg');worker.run()
        self.assertEqual(worker.snapshot()['status'], 'error')
        self.assertEqual(list(external.iterdir()), [])

    def test_command_timeout_reaps_its_real_process(self):
        worker = installer.SetupWorker('ffmpeg')
        pid_file = self.root / 'pid'
        code = 'import os,time,pathlib;pathlib.Path('+repr(str(pid_file))+').write_text(str(os.getpid()));time.sleep(60)'
        processes=[]
        popen=subprocess.Popen
        def launch(*args,**kwargs):
            process=popen(*args,**kwargs);processes.append(process);return process
        # A Windows venv python.exe is a launcher with a different child PID.
        python=Path(sys.base_prefix)/'python.exe' if os.name=='nt' else Path(sys.executable)
        with patch.object(installer.subprocess,'Popen',side_effect=launch):
            with self.assertRaises(TimeoutError):
                worker._command([str(python),'-c',code],self.root,timeout=1)
        self.assertEqual(processes[0].pid,int(pid_file.read_text()))
        self.assertIsNone(worker._process)
        self.assertIsNotNone(processes[0].poll())

    def test_api_checks_selection_and_serializes_installs(self):
        api = Api()
        self.addCleanup(api.shutdown)
        self.assertEqual(api.install_component('ffmpeg')['status'], 'error')
        api._components_state = {'details': {'ffmpeg': {'status':'missing'}}}
        for name in ('core','pandoc','../x',None,[]):
            self.assertEqual(api.install_component(name)['status'], 'error')
        worker = installer.SetupWorker('ffmpeg')
        entered=threading.Event()
        def run():entered.set();worker._cancel.wait(5)
        with patch.object(worker,'run',side_effect=run),patch('docforge.api.SetupWorker',return_value=worker):
            self.assertEqual(api.install_component('ffmpeg')['status'],'started')
            self.assertTrue(entered.wait(2))
            self.assertEqual(api.install_component('chromium')['status'],'busy')
            self.assertEqual(api.start_images([],str(self.root))['status'],'error')
            api.cancel_component_install();worker.join(5)
        self.assertFalse(api.get_installation_state()['active'])

    def test_shutdown_cancels_and_joins_installer(self):
        api=Api();worker=installer.SetupWorker('ffmpeg');api._setup_worker=worker
        entered=threading.Event()
        def run():entered.set();worker._cancel.wait(5)
        with patch.object(worker,'run',side_effect=run):
            worker.start();self.assertTrue(entered.wait(2));api.shutdown()
        self.assertFalse(worker.is_alive())
        self.assertTrue(worker._cancel.is_set())
        self.assertEqual(api.install_component('chromium')['status'],'error')


class RegistryPreservationTests(unittest.TestCase):
    def test_housekeeping_is_reported_without_claiming_unchanged_registry(self):
        import winreg
        from check_install_webview2 import assess_component_registry
        prefix=f'{winreg.HKEY_CURRENT_USER}\\Software\\MiKTeX.org\\MiKTeX\\2.9\\'
        before={prefix+'Core\\LastUserMaintenance':'old',prefix+'Setup\\LastUserDiagnose':'old'}
        after={name:'new' for name in before}
        result=assess_component_registry(before,after)
        self.assertTrue(result['miktex_settings_and_windows_path_unchanged'])
        self.assertFalse(result['miktex_registry_and_windows_path_unchanged'])
        self.assertEqual(len(result['registry_service_metadata_changed']),2)

    def test_settings_paths_and_unknown_changes_are_never_exempted(self):
        import winreg
        from check_install_webview2 import assess_component_registry
        prefix=f'{winreg.HKEY_CURRENT_USER}\\Software\\MiKTeX.org\\MiKTeX\\2.9\\'
        for name in [prefix+'MPM\\AutoInstall',prefix+'Core\\UserInstall',
                     f'{winreg.HKEY_CURRENT_USER}\\Environment\\PATH',
                     prefix+'MPM\\AuthToken',prefix+'Unknown\\LastUserMaintenance']:
            with self.subTest(name=name):
                result=assess_component_registry({name:'old'},{name:'new'})
                self.assertFalse(result['miktex_settings_and_windows_path_unchanged'])
                self.assertEqual(result['registry_service_metadata_changed'],[])


if __name__ == '__main__':
    unittest.main()
