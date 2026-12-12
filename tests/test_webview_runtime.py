"""Verify the renderer decision before pywebview creates the native window."""
import unittest
from unittest.mock import patch

from webview.event import Event

from docforge import app


class WebViewRuntimeTests(unittest.TestCase):
    def test_missing_runtime_cancels_window_and_explains_recovery(self):
        initialized = Event(None, should_lock=True)
        with (
            patch.object(app, "webview") as gui,
            patch.object(app, "Api"),
            patch.object(app, "SingleInstanceServer") as server,
            patch.object(app, "send_to_existing_instance", return_value=False),
            patch.object(app, "setup_logging"),
            patch.object(app.i18n, "load_language"),
            patch("ctypes.windll.user32.MessageBoxW") as dialog,
            self.assertLogs(app.log, level="ERROR"),
        ):
            gui.create_window.return_value.events.initialized = initialized
            gui.renderer = "mshtml"
            gui.start.side_effect = lambda *a, **kw: self.assertTrue(initialized.set(gui.renderer))
            with self.assertRaises(SystemExit) as result:
                app.main()
            self.assertNotEqual(result.exception.code, 0)
            self.assertIn("WebView2", dialog.call_args.args[1])
            server.return_value.close.assert_called_once()
            self.assertFalse(initialized.set("edgechromium"))
            dialog.assert_called_once()
