import logging
import os
import shutil
from pathlib import Path
from typing import Optional
from docforge.core.paths import component_dir

log = logging.getLogger(__name__)


def find_ffmpeg() -> Optional[str]:
    """Private copy, then PATH and the shared Python environment."""
    own = component_dir("ffmpeg") / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if own.is_file():
        return str(own)
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        return None


def configure_pydub(ffmpeg_path: str) -> None:
    """Point pydub at the ffmpeg binary we found."""
    try:
        import pydub
        pydub.AudioSegment.converter = ffmpeg_path
        # pydub resolves ffprobe through PATH. Limit this to the current process;
        # the user's Windows environment is never written.
        directory = Path(ffmpeg_path).parent
        if (directory / "ffprobe.exe").is_file():
            entries = os.environ.get("PATH", "").split(os.pathsep)
            if str(directory) not in entries:
                os.environ["PATH"] = os.pathsep.join([str(directory), *entries])
    except ImportError:
        pass
