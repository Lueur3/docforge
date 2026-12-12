"""Current-user shell integration; only exact launcher matches may be changed."""
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from docforge.core.paths import app_dir, get_resource_path, is_frozen
from docforge.i18n import tr
from docforge.proc import NO_WINDOW

log = logging.getLogger(__name__)
VERB = "DocForge"
SENDTO_NAME = "DocForge.lnk"
_ASSOCIATIONS = r"Software\Classes\SystemFileAssociations"
_SHELL_KEY = _ASSOCIATIONS + r"\{ext}\shell\{verb}"


def verb_label() -> str:
    return tr("Convert with DocForge")


def launcher() -> tuple[str, Path]:
    if is_frozen():
        return sys.executable, Path(sys.executable)
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    return str(windowless if windowless.is_file() else exe), app_dir() / "main.py"


def icon_path() -> Path:
    return get_resource_path("app.ico")


def _command() -> str:
    exe, script = launcher()
    return f'"{exe}" "%1"' if is_frozen() else f'"{exe}" "{script}" "%1"'


def _key(ext: str) -> str:
    if not re.fullmatch(r"\.[a-zA-Z0-9_-]+", ext):
        raise ValueError(f"Invalid extension: {ext!r}")
    return _SHELL_KEY.format(ext=ext, verb=VERB)


def context_menu_state(ext: str) -> str:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _key(ext)):
            pass
    except FileNotFoundError:
        return "absent"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _key(ext) + r"\command") as key:
            command, kind = winreg.QueryValueEx(key, "")
        return "owned" if kind == winreg.REG_SZ and command == _command() else "foreign"
    except FileNotFoundError:
        return "foreign"


def context_menu_installed(ext: str) -> bool:
    return sys.platform == "win32" and context_menu_state(ext) == "owned"


def registered_extensions() -> list[str]:
    """Include obsolete extensions; never remove their association containers."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _ASSOCIATIONS) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])
                    if re.fullmatch(r"\.[a-zA-Z0-9_-]+", winreg.EnumKey(key, i))]
    except FileNotFoundError:
        return []


def install_context_menu(exts: list[str]) -> None:
    if sys.platform != "win32":
        return
    import winreg
    for ext in exts:
        if context_menu_state(ext) == "foreign":
            raise FileExistsError(f"Context menu for {ext} belongs to another copy or has an unknown command")
    for ext in exts:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _key(ext)) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, verb_label())
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, str(icon_path()))
            winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _key(ext) + r"\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, _command())
        if not context_menu_installed(ext):
            raise OSError(f"Failed to verify context menu: {ext}")


def update_context_menu_label(exts: list[str]) -> None:
    if sys.platform != "win32":
        return
    import winreg
    for ext in exts:
        if context_menu_installed(ext):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _key(ext), 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, verb_label())


def uninstall_context_menu(exts: list[str]) -> None:
    if sys.platform != "win32":
        return
    import winreg
    for ext in sorted(set(exts) | set(registered_extensions())):
        if context_menu_installed(ext):
            # DeleteKey refuses unexpected subtrees rather than recursively deleting them.
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _key(ext) + r"\command")
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _key(ext))
            if context_menu_state(ext) != "absent":
                raise OSError(f"Failed to remove context menu: {ext}")


def sendto_dir() -> Path:
    # The shell known folder honors profile redirection, unlike APPDATA concatenation.
    return Path(_powershell("[Environment]::GetFolderPath('SendTo')").strip())


def sendto_shortcut() -> Path:
    return sendto_dir() / SENDTO_NAME


def _quote(value: str | Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _powershell(script: str) -> str:
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.check_output(
        [str(exe), "-NoProfile", "-NonInteractive", "-Command",
         "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script],
        encoding="utf-8-sig", creationflags=NO_WINDOW, timeout=30,
    )


def sendto_state() -> str:
    lnk = sendto_shortcut()
    if not lnk.exists():
        return "absent"
    if lnk.is_symlink() or lnk.is_junction():
        return "foreign"
    data = json.loads(_powershell(
        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({_quote(lnk)}); "
        "@{target=$s.TargetPath; arguments=$s.Arguments} | ConvertTo-Json -Compress"))
    exe, script = launcher()
    args = "" if is_frozen() else f'"{script}"'
    owned = os.path.normcase(data["target"]) == os.path.normcase(exe) and data["arguments"] == args
    return "owned" if owned else "foreign"


def sendto_installed() -> bool:
    return sys.platform == "win32" and sendto_state() == "owned"


def install_sendto() -> None:
    if sys.platform != "win32":
        return
    if sendto_state() == "foreign":
        raise FileExistsError("SendTo shortcut belongs to another copy or has an unknown target")
    exe, script = launcher()
    lnk = sendto_shortcut()
    lnk.parent.mkdir(parents=True, exist_ok=True)
    args = "" if is_frozen() else f'"{script}"'
    _powershell(
        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({_quote(lnk)}); "
        f"$s.TargetPath={_quote(exe)}; $s.Arguments={_quote(args)}; "
        f"$s.WorkingDirectory={_quote(script.parent)}; $s.IconLocation={_quote(icon_path())}; "
        "$s.Description='DocForge'; $s.Save()")
    if not sendto_installed():
        raise OSError("Failed to verify SendTo shortcut")


def uninstall_sendto() -> None:
    if sys.platform != "win32":
        return
    if sendto_state() == "owned":
        sendto_shortcut().unlink()
        if sendto_state() != "absent":
            raise OSError("Failed to remove SendTo shortcut")


def register_cleanup_owner() -> None:
    from docforge.core.paths import user_data_dir
    helper = get_resource_path("cleanup.ps1")
    _powershell(f"& {_quote(helper)} -Application {_quote(app_dir())} -DataDirectory {_quote(user_data_dir())} -Register; if($LASTEXITCODE) {{exit $LASTEXITCODE}}")


def _cleanup_command() -> list[str]:
    from docforge.core.paths import user_data_dir
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
            str(get_resource_path("cleanup.ps1")), "-Application", str(app_dir()), "-DataDirectory", str(user_data_dir())]


def can_remove_miktex() -> bool:
    from docforge.core.paths import component_dir
    if not is_frozen() or not (component_dir("miktex") / "docforge-install.json").is_file():
        return False
    try:
        return subprocess.run([*_cleanup_command(), "-CheckMiKTeX"], creationflags=NO_WINDOW, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def prepare_cleanup(*, remove_data: bool, remove_miktex: bool, wait_for_exit: bool) -> str:
    import uuid
    report = Path(os.environ["TEMP"]) / ("DocForge-cleanup-" + uuid.uuid4().hex + ".json")
    args = [*_cleanup_command(), "-Report", str(report),
            "-WaitForProcess" if wait_for_exit else "-IgnoreProcessId", str(os.getpid())]
    if remove_data:
        args.append("-RemoveData")
    if remove_miktex:
        args.append("-RemoveMiKTeX")
    if wait_for_exit:
        preflight = ["-IgnoreProcessId" if value == "-WaitForProcess" else value for value in args]
        subprocess.run([*preflight, "-Preflight"], check=True, creationflags=NO_WINDOW, timeout=120)
        subprocess.Popen(args, creationflags=NO_WINDOW)
    else:
        subprocess.run(args, check=True, creationflags=NO_WINDOW, timeout=120)
    return str(report)
