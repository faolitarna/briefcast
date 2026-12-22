import shutil
from pathlib import Path

from briefcast.tools.ffmpeg import trim_audio


def import_audio(source_path: Path, work_dir: Path, trim_seconds: int | None = None) -> Path:
    """Copy an audio file into work_dir, and return the path of the copy, trimmed if trim_seconds is set.

    Later steps save their files next to the audio, so a copy keeps them out of the owner's folder.
    The copy has a fixed name, so a renamed file reuses the saved results.
    """
    copy_path = work_dir / f"podcast{source_path.suffix}"
    shutil.copyfile(source_path, copy_path)
    if trim_seconds is not None:
        return trim_audio(copy_path, trim_seconds)
    return copy_path
