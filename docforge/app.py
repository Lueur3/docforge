"""DocForge entry point (pywebview desktop GUI)."""
import ctypes
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

import webview
from webview.dom import DOMEventHandler

from docforge import i18n
from docforge.api import Api
from docforge.core.paths import get_resource_path, is_frozen
from docforge.core.single_instance import SingleInstanceServer, send_to_existing_instance
from docforge.logging_setup import setup_logging

log = logging.getLogger(__name__)


def _deferred_init() -> None:
    """Non-blocking background tasks run after window is visible."""
    try:
        from docforge.core.ffmpeg import configure_pydub, find_ffmpeg
        ffmpeg_path = find_ffmpeg()
        if ffmpeg_path:
            configure_pydub(ffmpeg_path)
    except Exception as e:
        log.debug("Фоновая инициализация ffmpeg: %s", e)


def get_ui_path() -> Path:
    """Find the path to index.html."""
    candidates = [
        Path(__file__).resolve().parent / "dist_ui" / "index.html",
        Path(__file__).resolve().parents[1] / "dist_ui" / "index.html",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return candidates[0]


def run_shell_command(arguments: list[str]) -> int:
    """Installer and portable commands report expected failures without a GUI crash."""
    from docforge.core import winintegration as wi
    try:
        if arguments == ["--install-sendto"]:
            wi.install_sendto()
        elif arguments and arguments[0] == "--prepare-removal":
            allowed = {"--prepare-removal", "--remove-data", "--remove-miktex"}
            if set(arguments) - allowed:
                raise ValueError("Unknown removal option")
            if is_frozen():
                wi.register_cleanup_owner()
                wi.prepare_cleanup(remove_data="--remove-data" in arguments,
                                   remove_miktex="--remove-miktex" in arguments, wait_for_exit=False)
            else:
                wi.uninstall_context_menu([])
                wi.uninstall_sendto()
        else:
            raise ValueError("Unknown shell command")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report = Path(os.environ.get("TEMP", str(Path.home()))) / "DocForge-command.log"
        try:
            with report.open("a", encoding="utf-8") as stream:
                stream.write(f"{arguments!r}: {error}\n")
        except OSError:
            pass
        return 3 if isinstance(error, FileExistsError) else 1


def main() -> None:
    if sys.argv[1:] and sys.argv[1] in {"--install-sendto", "--prepare-removal"}:
        raise SystemExit(run_shell_command(sys.argv[1:]))
    log_file = setup_logging()

    if is_frozen() and sys.platform == "win32":
        from docforge.core import winintegration as wi
        try:
            wi.register_cleanup_owner()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            log.warning("Cannot register cleanup ownership: %s", error)

    # files passed on the command line (Explorer context menu / SendTo)
    incoming = [os.path.abspath(a) for a in sys.argv[1:] if os.path.isfile(a)]

    # Check if another DocForge instance is already running
    if send_to_existing_instance(incoming):
        # Forwarded files to running instance, exit immediately
        sys.exit(0)

    # Windows taskbar AppID
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DocForge")
        except Exception:
            pass

    i18n.load_language()
    icon_path = get_resource_path("app.ico")

    ui_file = get_ui_path()
    if not ui_file.is_file():
        log.warning("Файл интерфейса не найден по пути: %s", ui_file)

    api = Api(incoming_files=incoming)
    single_server = SingleInstanceServer(api.load_incoming_files)

    window = webview.create_window(
        title="DocForge",
        url=str(ui_file) if ui_file.is_file() else None,
        js_api=api,
        width=860,
        height=620,
        min_size=(780, 520),
        background_color="#121316",
        text_select=True,
    )
    api.set_window(window)
    # pywebview falls back to MSHTML on Windows without WebView2. Our UI
    # cannot run there. Cancel before the native browser window is created.
    window.events.initialized += lambda renderer: renderer != "mshtml"
    window.events.closing += api.on_closing
    single_server.set_window(window)

    def bind_drop() -> None:
        window.dom.document.events.drop += DOMEventHandler(api.on_drop, prevent_default=True)

    window.events.loaded += bind_drop

    def on_window_ready() -> None:
        log.info("Окно инициализировано, лог пишется в %s", log_file)
        threading.Thread(target=_deferred_init, daemon=True).start()

    try:
        webview.start(
            on_window_ready,
            debug=False,
            icon=str(icon_path) if icon_path.is_file() else None,
        )
        if webview.renderer == "mshtml":
            message = i18n.tr("Install or repair Microsoft Edge WebView2 Runtime, then restart DocForge.")
            log.error("%s", message)
            ctypes.windll.user32.MessageBoxW(None, message, "DocForge", 0x10)
            raise SystemExit(1)
    finally:
        api.shutdown()
        single_server.close()


if __name__ == "__main__":
    main()
