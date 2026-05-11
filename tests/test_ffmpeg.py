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


def test_assemble_returns_output_path(tmp_path):
    """assemble() returns the output_path it was given."""
    from briefcast.tools.ffmpeg import assemble

    chapter_paths = [tmp_path / "ch_0.mp3"]
    output_path = tmp_path / "output.m4a"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()):
        result = assemble(chapter_paths, output_path)

    assert result == output_path


def test_assemble_calls_ffmpeg_subprocess(tmp_path):
    """assemble() invokes ffmpeg via subprocess.run."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    mock_run.assert_called_once()
    cmd = mock_run.call_args.args[0]
    assert cmd[0] == "ffmpeg"


def test_assemble_passes_input_file_to_ffmpeg(tmp_path):
    """Each chapter path is passed as a -i flag to ffmpeg."""
    from briefcast.tools.ffmpeg import assemble

    ch0 = tmp_path / "ch_0.mp3"
    ch1 = tmp_path / "ch_1.mp3"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([ch0, ch1], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-i" in cmd
    assert str(ch0) in cmd
    assert str(ch1) in cmd


def test_assemble_output_path_in_ffmpeg_command(tmp_path):
    """The output path appears as the last argument in the ffmpeg command."""
    from briefcast.tools.ffmpeg import assemble

    output_path = tmp_path / "output.m4a"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], output_path)

    cmd = mock_run.call_args.args[0]
    assert cmd[-1] == str(output_path)


def test_assemble_encodes_aac_lc_128k(tmp_path):
    """ffmpeg command must specify AAC codec at 128 kbps."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-c:a" in cmd
    idx = cmd.index("-c:a")
    assert cmd[idx + 1] == "aac"
    assert "-b:a" in cmd
    idx = cmd.index("-b:a")
    assert cmd[idx + 1] == "128k"


def test_assemble_sets_sample_rate_44100(tmp_path):
    """ffmpeg command must set sample rate to 44100 Hz."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-ar" in cmd
    idx = cmd.index("-ar")
    assert cmd[idx + 1] == "44100"


def test_assemble_applies_loudnorm_filter(tmp_path):
    """filter_complex must include loudnorm=I=-16 to normalise output loudness."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "loudnorm" in filter_str
    assert "I=-16" in filter_str


def test_assemble_multi_chapter_includes_silence(tmp_path):
    """With multiple chapters, the filter_complex references silence (anullsrc)."""
    from briefcast.tools.ffmpeg import assemble

    ch_paths = [tmp_path / f"ch_{i}.mp3" for i in range(3)]

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble(ch_paths, tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "anullsrc" in filter_str


def test_assemble_single_chapter_no_silence(tmp_path):
    """With a single chapter, no silence padding is needed."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "anullsrc" not in filter_str


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


def test_assemble_raises_assemble_failed_on_nonzero_exit(tmp_path):
    """Any non-zero ffmpeg exit code raises AssembleFailed (non-retryable)."""
    from briefcast.tools.ffmpeg import assemble

    failed = MagicMock()
    failed.returncode = 1
    failed.stderr = "Invalid option: -bad"

    with patch(PATCH_SUBPROCESS, return_value=failed):
        with pytest.raises(AssembleFailed, match="ffmpeg exited 1"):
            assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")


def test_assemble_error_message_includes_stderr(tmp_path):
    """AssembleFailed message includes ffmpeg stderr for diagnosis."""
    from briefcast.tools.ffmpeg import assemble

    failed = MagicMock()
    failed.returncode = 2
    failed.stderr = "No such filter: badfilter"

    with patch(PATCH_SUBPROCESS, return_value=failed):
        with pytest.raises(AssembleFailed, match="badfilter"):
            assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")


def test_assemble_raises_when_no_audio_paths(tmp_path):
    """Empty audio_paths raises AssembleFailed immediately, before calling ffmpeg."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        with pytest.raises(AssembleFailed, match="No chapter audio paths"):
            assemble([], tmp_path / "output.m4a")

    mock_run.assert_not_called()
