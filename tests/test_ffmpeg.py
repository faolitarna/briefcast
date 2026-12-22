"""Tests for briefcast/tools/ffmpeg.py — audio assembly.

All tests mock subprocess.run; no real ffmpeg calls are made.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import AssembleFailed

PATCH_SUBPROCESS = "briefcast.tools.ffmpeg.subprocess.run"


def _fake_success(returncode: int = 0) -> MagicMock:
    result = MagicMock()
    result.returncode = returncode
    result.stderr = ""
    return result


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_concat_to_m4a_returns_output_path(tmp_path: Path) -> None:
    """concat_to_m4a() returns the output_path it was given."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    chapter_paths = [tmp_path / "ch_0.mp3"]
    output_path = tmp_path / "output.m4a"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()):
        result = concat_to_m4a(chapter_paths, output_path)

    assert result == output_path


def test_concat_to_m4a_calls_ffmpeg_subprocess(tmp_path: Path) -> None:
    """concat_to_m4a() invokes ffmpeg via subprocess.run."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        concat_to_m4a([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    mock_run.assert_called_once()
    cmd = mock_run.call_args.args[0]
    assert cmd[0] == "ffmpeg"


def test_concat_to_m4a_passes_input_file_to_ffmpeg(tmp_path: Path) -> None:
    """Each chapter path is passed as a -i flag to ffmpeg."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    ch0 = tmp_path / "ch_0.mp3"
    ch1 = tmp_path / "ch_1.mp3"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        concat_to_m4a([ch0, ch1], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-i" in cmd
    assert str(ch0) in cmd
    assert str(ch1) in cmd


def test_concat_to_m4a_output_path_in_ffmpeg_command(tmp_path: Path) -> None:
    """The output path appears as the last argument in the ffmpeg command."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    output_path = tmp_path / "output.m4a"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        concat_to_m4a([tmp_path / "ch_0.mp3"], output_path)

    cmd = mock_run.call_args.args[0]
    assert cmd[-1] == str(output_path)


def test_concat_to_m4a_encodes_aac_lc_128k(tmp_path: Path) -> None:
    """ffmpeg command must specify AAC codec at 128 kbps."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        concat_to_m4a([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-c:a" in cmd
    idx = cmd.index("-c:a")
    assert cmd[idx + 1] == "aac"
    assert "-b:a" in cmd
    idx = cmd.index("-b:a")
    assert cmd[idx + 1] == "128k"


def test_concat_to_m4a_sets_sample_rate_44100(tmp_path: Path) -> None:
    """ffmpeg command must set sample rate to 44100 Hz."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        concat_to_m4a([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-ar" in cmd
    idx = cmd.index("-ar")
    assert cmd[idx + 1] == "44100"


def test_concat_to_m4a_applies_loudnorm_filter(tmp_path: Path) -> None:
    """filter_complex must include loudnorm=I=-16 to normalise output loudness."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        concat_to_m4a([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "loudnorm" in filter_str
    assert "I=-16" in filter_str


def test_concat_to_m4a_multi_chapter_includes_silence(tmp_path: Path) -> None:
    """With multiple chapters, the filter_complex references silence (anullsrc)."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    ch_paths = [tmp_path / f"ch_{i}.mp3" for i in range(3)]

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        concat_to_m4a(ch_paths, tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "anullsrc" in filter_str


def test_concat_to_m4a_single_chapter_no_silence(tmp_path: Path) -> None:
    """With a single chapter, no silence padding is needed."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        concat_to_m4a([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "anullsrc" not in filter_str


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


def test_concat_to_m4a_raises_concat_to_m4a_failed_on_nonzero_exit(tmp_path: Path) -> None:
    """Any non-zero ffmpeg exit code raises AssembleFailed (non-retryable)."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    failed = MagicMock()
    failed.returncode = 1
    failed.stderr = "Invalid option: -bad"

    with patch(PATCH_SUBPROCESS, return_value=failed):
        with pytest.raises(AssembleFailed, match="ffmpeg exited 1"):
            concat_to_m4a([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")


def test_concat_to_m4a_error_message_includes_stderr(tmp_path: Path) -> None:
    """AssembleFailed message includes ffmpeg stderr for diagnosis."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    failed = MagicMock()
    failed.returncode = 2
    failed.stderr = "No such filter: badfilter"

    with patch(PATCH_SUBPROCESS, return_value=failed):
        with pytest.raises(AssembleFailed, match="badfilter"):
            concat_to_m4a([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")


def test_concat_to_m4a_raises_when_no_audio_paths(tmp_path: Path) -> None:
    """Empty audio_paths raises AssembleFailed immediately, before calling ffmpeg."""
    from briefcast.tools.ffmpeg import concat_to_m4a

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        with pytest.raises(AssembleFailed, match="No audio paths provided"):
            concat_to_m4a([], tmp_path / "output.m4a")

    mock_run.assert_not_called()


# ---------------------------------------------------------------------------
# compress_speech()
# ---------------------------------------------------------------------------


def test_compress_speech_makes_a_mono_16_khz_48_kbit_mp3(tmp_path: Path) -> None:
    from briefcast.tools.ffmpeg import compress_speech

    source, target = tmp_path / "podcast.webm", tmp_path / "speech.mp3"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        compress_speech(source, target)

    cmd = mock_run.call_args.args[0]
    assert cmd[cmd.index("-i") + 1] == str(source)
    assert cmd[cmd.index("-ac") + 1] == "1"
    assert cmd[cmd.index("-ar") + 1] == "16000"
    assert cmd[cmd.index("-b:a") + 1] == "48k"
    assert cmd[-1] == str(target)


def test_compress_speech_raises_compress_failed_with_the_ffmpeg_error(tmp_path: Path) -> None:
    from briefcast.errors import CompressFailed
    from briefcast.tools.ffmpeg import compress_speech

    failed = _fake_success(returncode=1)
    failed.stderr = "invalid data"

    with patch(PATCH_SUBPROCESS, return_value=failed):
        with pytest.raises(CompressFailed, match="invalid data"):
            compress_speech(tmp_path / "podcast.webm", tmp_path / "speech.mp3")


def test_missing_ffmpeg_raises_the_error_of_the_step(tmp_path: Path) -> None:
    """Python raises FileNotFoundError when the ffmpeg program is not installed."""
    from briefcast.errors import CompressFailed
    from briefcast.tools.ffmpeg import compress_speech

    with (
        patch(PATCH_SUBPROCESS, side_effect=FileNotFoundError(2, "No such file or directory", "ffmpeg")),
        pytest.raises(CompressFailed, match="ffmpeg is not installed"),
    ):
        compress_speech(tmp_path / "podcast.webm", tmp_path / "speech.mp3")
