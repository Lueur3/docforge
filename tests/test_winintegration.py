"""Real Windows registry and COM checks in a disposable namespace."""
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import winreg

from docforge.core import winintegration as wi


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.namespace = 'Software\\DocForgeTests\\' + uuid.uuid4().hex
        self.patches = [
            patch.object(wi, '_ASSOCIATIONS', self.namespace),
            patch.object(wi, '_SHELL_KEY', self.namespace + r'\{ext}\shell\{verb}'),
            patch.object(wi, 'sendto_dir', return_value=self.root),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        def delete(key):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                children = [winreg.EnumKey(handle, i) for i in range(winreg.QueryInfoKey(handle)[0])]
            for child in children:
                delete(key + '\\' + child)
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        try:
            delete(self.namespace)
        except FileNotFoundError:
            pass
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_menu_cycle_and_legacy(self):
        wi.install_context_menu(['.md', '.old'])
        self.assertTrue(wi.context_menu_installed('.md'))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.namespace + r'\.old') as key:
            winreg.SetValueEx(key, 'keep', 0, winreg.REG_SZ, 'preserved')
        wi.uninstall_context_menu(['.md'])
        self.assertFalse(wi.context_menu_installed('.old'))
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.namespace + r'\.old') as key:
            self.assertEqual(winreg.QueryValueEx(key, 'keep')[0], 'preserved')
        wi.uninstall_context_menu([])

    def test_other_copy_preserved(self):
        wi.install_context_menu(['.md'])
        with patch.object(wi, '_command', return_value='"C:\\other\\DocForge.exe" "%1"'):
            self.assertFalse(wi.context_menu_installed('.md'))
            with self.assertRaises(FileExistsError):
                wi.install_context_menu(['.md', '.txt'])
            wi.update_context_menu_label(['.md'])
            wi.uninstall_context_menu([])
        self.assertTrue(wi.context_menu_installed('.md'))
        self.assertEqual(wi.context_menu_state('.txt'), 'absent')

    def test_shortcut_cycle_and_other_copy(self):
        wi.install_sendto()
        self.assertTrue(wi.sendto_installed())
        with patch.object(wi, 'launcher', return_value=('C:\\other\\pythonw.exe', Path('C:/other/main.py'))):
            self.assertFalse(wi.sendto_installed())
            with self.assertRaises(FileExistsError):
                wi.install_sendto()
            wi.uninstall_sendto()
        self.assertTrue(wi.sendto_installed())
        wi.uninstall_sendto()
        self.assertFalse(wi.sendto_installed())

    def test_quote_and_validation(self):
        self.assertEqual(wi._quote("O'Brien"), "'O''Brien'")
        with self.assertRaises(ValueError):
            wi.install_context_menu([r'.md\bad'])


if __name__ == '__main__':
    unittest.main()
