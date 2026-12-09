"""Single instance application guard via local TCP socket.

When the user invokes DocForge again (e.g. via Explorer "Send to" or context menu),
incoming file paths are forwarded to the already running window, bringing it
to the foreground without spawning redundant Python processes or duplicating memory.
"""
import getpass
import hashlib
import logging
import os
import socket
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from docforge.core.paths import user_data_dir

log = logging.getLogger(__name__)


def _port_file() -> Path:
    user = getpass.getuser() or "default"
    h = hashlib.md5(user.encode("utf-8")).hexdigest()[:8]
    return user_data_dir() / f"instance_{h}.port"


def send_to_existing_instance(files: list[str]) -> bool:
    """If another DocForge instance is running, forward files to it and return True."""
    p_file = _port_file()
    if not p_file.is_file():
        return False

    try:
        port = int(p_file.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        return False

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2.0) as s:
            payload = "\n".join(os.path.abspath(f) for f in files).encode("utf-8")
            s.sendall(payload)
            s.shutdown(socket.SHUT_WR)
            if s.recv(2) != b"OK":
                return False
        log.info("Передано %d файлов уже запущенному экземпляру DocForge на порт %d", len(files), port)
        return True
    except Exception as e:
        log.debug("Не удалось связаться с существующим экземпляром (порт %d): %s", port, e)
        # Port is dead / stale file
        try:
            if p_file.read_text(encoding="utf-8").strip() == str(port):
                p_file.unlink(missing_ok=True)
        except OSError:
            pass
        return False


class SingleInstanceServer:
    """Listens for files forwarded from secondary DocForge launches."""

    def __init__(self, on_files_received: Callable[[list[str]], None],
                 window: Optional[Any] = None) -> None:
        self._on_files_received = on_files_received
        self._window = window
        self._running = True
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        # Bind to localhost with an OS-assigned ephemeral port
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(5)
        self._sock.settimeout(1.0)
        port = self._sock.getsockname()[1]
        self._port = port

        p_file = _port_file()
        try:
            p_file.write_text(str(port), encoding="utf-8")
            log.debug("SingleInstanceServer слушает на порту %d", port)
        except OSError as e:
            log.warning("Не удалось записать порт single instance: %s", e)

        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def set_window(self, window: Any) -> None:
        self._window = window

    def _listen_loop(self) -> None:
        while self._running:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with conn:
                try:
                    conn.settimeout(2.0)
                    chunks = []
                    while True:
                        part = conn.recv(4096)
                        if not part:
                            break
                        chunks.append(part)
                    data = b"".join(chunks).decode("utf-8", errors="replace")
                    paths = [
                        line.strip() for line in data.splitlines()
                        if line.strip() and os.path.isfile(line.strip())
                    ]
                    if paths:
                        log.info("Получено %d файлов от нового вызова", len(paths))
                        self._on_files_received(paths)
                    conn.sendall(b"OK")

                    if self._window is not None:
                        try:
                            self._window.restore()
                            self._window.show()
                        except Exception as e:
                            log.debug("Ошибка восстановления окна: %s", e)
                except Exception as e:
                    log.warning("Ошибка обработки входящего подключения: %s", e)

    def close(self) -> None:
        self._running = False
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=3)
        try:
            p_file = _port_file()
            if p_file.read_text(encoding="utf-8").strip() == str(self._port):
                p_file.unlink(missing_ok=True)
        except OSError:
            pass
