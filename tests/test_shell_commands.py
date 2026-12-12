"""Expected shell integration failures must never reach the windowed bootloader."""
import tempfile
import unittest
from unittest.mock import patch
from docforge.app import run_shell_command

class ShellCommandTests(unittest.TestCase):
    def test_foreign_shortcut_is_controlled_conflict(self):
        with tempfile.TemporaryDirectory() as root, patch.dict('os.environ',{'TEMP':root}), patch('docforge.core.winintegration.install_sendto',side_effect=FileExistsError('belongs to another copy')):
            self.assertEqual(run_shell_command(['--install-sendto']),3)
            from pathlib import Path
            self.assertIn('another copy',(Path(root)/'DocForge-command.log').read_text(encoding='utf-8'))

    def test_success_and_invalid_options(self):
        with tempfile.TemporaryDirectory() as root, patch.dict('os.environ',{'TEMP':root}), patch('docforge.core.winintegration.install_sendto') as install:
            self.assertEqual(run_shell_command(['--install-sendto']),0)
            self.assertEqual(run_shell_command(['--install-sendto','--bad']),1)
            install.assert_called_once()

    def test_busy_cleanup_returns_failure(self):
        import subprocess
        with tempfile.TemporaryDirectory() as root, patch.dict('os.environ',{'TEMP':root}), patch('docforge.app.is_frozen',return_value=True), patch('docforge.core.winintegration.register_cleanup_owner'), patch('docforge.core.winintegration.prepare_cleanup',side_effect=subprocess.CalledProcessError(1,'cleanup')):
            self.assertEqual(run_shell_command(['--prepare-removal']),1)

if __name__=='__main__': unittest.main()
