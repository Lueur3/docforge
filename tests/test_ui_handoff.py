"""B05 input delivery, persistence and OS action boundary checks."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import Mock, patch

from docforge import i18n, settings
from docforge.api import Api
from docforge.core import presets, single_instance


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"DOCFORGE_DATA": self.tmp.name})
        self.env.start()
        settings._CACHE = None
        # Tests must not migrate or change existing Windows integration.
        self.migrate = patch.object(settings, "_migrate_from_registry")
        self.migrate.start()

    def tearDown(self):
        settings._CACHE = None
        self.migrate.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_inputs_survive_before_window_and_drain_once(self):
        api = Api(["first.md"])
        api.notify_js = Mock()
        api.load_incoming_files(["second.md", "first.md"])
        api.notify_js.assert_not_called()
        self.assertEqual(api.take_incoming_files()["paths"], ["first.md", "second.md"])
        self.assertEqual(api.take_incoming_files()["paths"], [])
        api.load_incoming_files(["third.pdf"])
        api.notify_js.assert_called_once_with("onIncomingFilesAvailable")
        self.assertEqual(api.take_incoming_files(), {"paths": ["third.pdf"], "tab": "markitdown"})

    def test_native_drop_uses_only_existing_full_paths(self):
        source = Path(self.tmp.name) / "файл.md"
        source.write_text("# test", encoding="utf-8")
        api = Api()
        api.on_drop({"dataTransfer": {"files": [
            {"name": source.name, "pywebviewFullPath": str(source)},
            {"name": "untrusted-relative.md", "path": "bad"},
            {"pywebviewFullPath": self.tmp.name},
        ]}})
        self.assertEqual(api.take_incoming_files()["paths"], [str(source)])

    def test_real_socket_acknowledges_queued_delivery(self):
        source = Path(self.tmp.name) / "второй запуск.md"
        source.write_text("test", encoding="utf-8")
        api = Api()
        server = single_instance.SingleInstanceServer(api.load_incoming_files)
        try:
            self.assertTrue(single_instance.send_to_existing_instance([str(source)]))
            self.assertEqual(api.take_incoming_files()["paths"], [str(source)])
            self.assertTrue(single_instance.send_to_existing_instance([]))
        finally:
            server.close()
        self.assertFalse(single_instance._port_file().exists())

    def test_unrelated_socket_cannot_claim_delivery(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            single_instance._port_file().write_text(str(sock.getsockname()[1]), encoding="utf-8")
            from threading import Thread
            def reject():
                with sock.accept()[0] as client:
                    client.recv(4096)
                    client.sendall(b"NO")
            thread = Thread(target=reject)
            thread.start()
            self.assertFalse(single_instance.send_to_existing_instance(["file.md"]))
            thread.join(3)

    def test_old_server_close_preserves_new_server_port(self):
        first = single_instance.SingleInstanceServer(lambda paths: None)
        second = single_instance.SingleInstanceServer(lambda paths: None)
        try:
            first.close()
            self.assertEqual(int(single_instance._port_file().read_text()), second._port)
        finally:
            second.close()

    def test_preset_name_and_active_choice_persist(self):
        api = Api()
        result = api.save_preset("  Мой пресет  ", {"format": "html", "highlight": "tango"})
        self.assertEqual(result, {"status": "ok", "name": "Мой пресет"})
        settings._CACHE = None
        self.assertIn("Мой пресет", presets.user_presets())
        self.assertEqual(settings.get_str("pandoc/last_preset"), "Мой пресет")
        self.assertEqual(api.delete_preset("Мой пресет")["status"], "ok")
        self.assertEqual(settings.get_str("pandoc/last_preset"), "")

    def test_concurrent_ui_snapshots_keep_valid_settings(self):
        api = Api()
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda i: api.save_setting(f"test/{i}", i), range(40)))
        data = json.loads(settings._settings_file().read_text(encoding="utf-8"))
        self.assertEqual(len(data), 40)
        api.save_pandoc_settings({"format": "html", "toc": True, "unrelated": "ignore"})
        settings._CACHE = None
        self.assertEqual(settings.get_str("pandoc/format"), "html")
        self.assertTrue(settings.get_bool("pandoc/toc", False))
        self.assertEqual(settings.get_str("pandoc/unrelated"), "")

    def test_invalid_settings_root_recovers(self):
        settings._settings_file().write_text("[]", encoding="utf-8")
        self.assertEqual(settings.get_str("ui/theme", "dark"), "dark")
        settings.put("ui/theme", "light")
        self.assertEqual(json.loads(settings._settings_file().read_text())["ui/theme"], "light")

    @unittest.skipUnless(os.name == "nt", "Windows delete-sharing rules")
    def test_transient_reader_does_not_lose_settings(self):
        from threading import Timer
        settings.put("ui/theme", "dark")
        with settings._settings_file().open("r", encoding="utf-8") as reader:
            release = Timer(0.05, reader.close)
            release.start()
            try:
                settings.put("ui/theme", "light")
            finally:
                release.join()
        self.assertEqual(json.loads(settings._settings_file().read_text())["ui/theme"], "light")

    def test_failed_write_is_reported_without_false_cache_success(self):
        settings.put("ui/theme", "dark")
        with patch.object(Path, "replace", side_effect=PermissionError("held by another process")), \
                patch("docforge.settings.time.sleep"):
            with self.assertRaises(PermissionError):
                settings.put("ui/theme", "light")
        self.assertEqual(settings.get_str("ui/theme"), "dark")
        self.assertEqual(json.loads(settings._settings_file().read_text())["ui/theme"], "dark")

    def test_conversion_does_not_erase_disabled_ui_preferences(self):
        source = Path(self.tmp.name) / "source.md"
        source.write_text("# test", encoding="utf-8")
        api = Api()
        api.save_pandoc_settings({"format": "md", "toc": True, "number_sections": True, "highlight": "tango"})
        # Numbering/highlighting are disabled for this format, but remain chosen for other formats.
        with patch("docforge.api.pandoc.convert"):
            result = api.start_pandoc([str(source)], "md", str(source.with_name("output.md")),
                                      {"toc": True, "number_sections": False, "highlight": ""})
            self.assertEqual(result["status"], "started")
            api._runner.join(3)
        self.assertTrue(settings.get_bool("pandoc/number_sections", False))
        self.assertEqual(settings.get_str("pandoc/highlight"), "tango")

    def test_cancelled_picker_preserves_recent(self):
        api = Api()
        api.set_window(Mock(create_file_dialog=Mock(return_value=None)))
        api.remember_inputs("pandoc", ["old.md"])
        self.assertEqual(api.browse_files("pandoc"), [])
        self.assertEqual(api.browse_folder("pandoc"), {"folder": "", "files": []})
        self.assertEqual(settings.get_recent("pandoc"), [["old.md"]])

    def test_ui_language_does_not_modify_another_installation_menu(self):
        old = i18n.current()
        try:
            with patch("docforge.api.wi.update_context_menu_label") as update, patch("docforge.api.wi.registered_extensions", return_value=[]):
                self.assertEqual(Api().set_language("en")["status"], "ok")
                update.assert_called_once_with([])
        finally:
            i18n.set_language(old)

    @unittest.skipUnless(os.name == "nt", "Windows shell action")
    def test_open_result_dispatch_and_missing_error(self):
        result = Path(self.tmp.name) / "результат.txt"
        result.write_text("converted", encoding="utf-8")
        api = Api()
        with patch("os.startfile") as launch:
            self.assertEqual(api.open_path(str(result)), {"status": "ok"})
            launch.assert_called_once_with(str(result))
            result.unlink()
            self.assertEqual(api.open_path(str(result))["status"], "error")
            self.assertEqual(launch.call_count, 1)


if __name__ == "__main__":
    unittest.main()
