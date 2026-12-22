"""Tests for briefcast/tools/local_audio.py. Only ffmpeg is replaced; the files are real."""

from pathlib import Path
from unittest.mock import patch

from briefcast.tools.local_audio import import_audio


def test_the_copy_goes_to_the_work_folder_and_the_original_stays(tmp_path: Path) -> None:
    """The transcript is saved next to the audio, so the audio must not stay in the owner's folder."""
    source = tmp_path / "Moon Maps.mp3"
    source.write_bytes(b"audio")
    work_dir = tmp_path / "work"
    work_dir.mkdir()

    copy = import_audio(source, work_dir)

    assert copy.parent == work_dir
    assert copy.read_bytes() == b"audio"
    assert source.read_bytes() == b"audio"


def test_a_renamed_file_gives_the_same_copy(tmp_path: Path) -> None:
    """A new name must not make briefcast pay for a second transcript."""
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    for name in ("first.mp3", "second.mp3"):
        (tmp_path / name).write_bytes(b"audio")

    first_copy = import_audio(tmp_path / "first.mp3", work_dir)
    second_copy = import_audio(tmp_path / "second.mp3", work_dir)

    assert first_copy == second_copy


def test_trim_seconds_returns_a_trimmed_copy(tmp_path: Path) -> None:
    source = tmp_path / "Moon Maps.mp3"
    source.write_bytes(b"audio")
    work_dir = tmp_path / "work"
    work_dir.mkdir()

    with patch("briefcast.tools.ffmpeg.subprocess.run") as run:
        run.return_value.returncode = 0
        trimmed = import_audio(source, work_dir, trim_seconds=90)

    command = run.call_args.args[0]
    assert command[command.index("-t") + 1] == "90"
    assert command[-1] == str(trimmed)
    assert trimmed.parent == work_dir
