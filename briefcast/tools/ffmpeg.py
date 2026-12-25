import logging
import subprocess
from pathlib import Path

from briefcast.errors import AssembleFailed, BriefcastError, CompressFailed, TrimFailed

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_SILENCE_DURATION_SECS = 1.5
_SAMPLE_RATE = 44100
_CODEC = "aac"
_BITRATE = "128k"
_FFMPEG_TIMEOUT_SECS = 300

# Whisper works on 16 kHz mono audio, so a higher quality only makes the upload larger.
_SPEECH_SAMPLE_RATE = 16000
_SPEECH_BITRATE = "48k"

# I=-16: target integrated loudness (-16 LUFS, iPhone-native spec)
# TP=-1.5: true peak ceiling (prevents clipping on lossy codecs like AAC)
# LRA=11: loudness range — default; controls how much dynamic compression is applied
_LOUDNORM_FILTER = "loudnorm=I=-16:TP=-1.5:LRA=11"

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _build_filter(num_inputs: int) -> str:
    """Build a filter_complex string for N audio inputs.

    Single input: apply loudnorm directly.
    Multiple inputs: interleave silence between each, concat, then loudnorm.
    """
    if num_inputs == 1:
        return f"[0:a]{_LOUDNORM_FILTER}[out]"

    filter_parts: list[str] = []
    for i in range(num_inputs - 1):
        # asetpts=PTS-STARTPTS resets timestamps after atrim; without it, concat produces gaps.
        filter_parts.append(
            f"anullsrc=r={_SAMPLE_RATE}:cl=stereo,atrim=duration={_SILENCE_DURATION_SECS},asetpts=PTS-STARTPTS[sil{i}]"
        )

    concat_inputs = ""
    for i in range(num_inputs):
        concat_inputs += f"[{i}:a]"
        if i < num_inputs - 1:
            concat_inputs += f"[sil{i}]"

    # N inputs interleaved with N-1 silence gaps = 2N-1 total segments for concat.
    num_segments = 2 * num_inputs - 1
    filter_parts.append(f"{concat_inputs}concat=n={num_segments}:v=0:a=1[acat]")
    filter_parts.append(f"[acat]{_LOUDNORM_FILTER}[out]")

    return ";".join(filter_parts)


def _run_ffmpeg(args: list[str], error_cls: type[BriefcastError]) -> None:
    """Run ffmpeg with args. Raise error_cls if it fails or takes too long."""
    cmd = ["ffmpeg", "-y", *args]
    logger.debug("ffmpeg command: %s", " ".join(cmd))

    try:
        # S603: safe, because no shell runs, so a video title in a path cannot act as a command.
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=_FFMPEG_TIMEOUT_SECS)  # noqa: S603
    except FileNotFoundError as e:
        message = "ffmpeg is not installed, or its folder is not in PATH"
        raise error_cls(message, solution="Install ffmpeg: https://ffmpeg.org/download.html") from e
    except subprocess.TimeoutExpired as e:
        raise error_cls(f"ffmpeg timed out after {_FFMPEG_TIMEOUT_SECS}s") from e
    if result.returncode != 0:
        raise error_cls(f"ffmpeg exited {result.returncode}: {result.stderr[-500:]}")

    logger.debug("ffmpeg completed successfully")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def concat_to_m4a(audio_paths: list[Path], output_path: Path) -> Path:
    """Concatenate audio segments into a single .m4a file.

    Inserts silence between segments, normalises loudness, encodes as AAC-LC.
    """
    if not audio_paths:
        raise AssembleFailed("No audio paths provided")

    input_flags = [flag for p in audio_paths for flag in ("-i", str(p))]

    args = [
        *input_flags,
        "-filter_complex",
        _build_filter(len(audio_paths)),
        "-map",
        "[out]",
        "-c:a",
        _CODEC,
        "-b:a",
        _BITRATE,
        "-ar",
        str(_SAMPLE_RATE),
        str(output_path),
    ]
    _run_ffmpeg(args, AssembleFailed)
    return output_path


def compress_speech(source_path: Path, output_path: Path) -> None:
    """Write a small mono MP3 copy of source_path, for upload to a transcription service."""
    args = [
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(_SPEECH_SAMPLE_RATE),
        "-b:a",
        _SPEECH_BITRATE,
        str(output_path),
    ]
    _run_ffmpeg(args, CompressFailed)


def trim_audio(source_path: Path, duration_secs: int) -> Path:
    """Return a copy of the first duration_secs of source_path, next to it. Reuses the copy on a re-run."""
    output_path = source_path.with_stem(f"{source_path.stem}.trim{duration_secs}")
    if output_path.exists():
        return output_path

    args = ["-i", str(source_path), "-t", str(duration_secs), "-c", "copy", str(output_path)]
    try:
        _run_ffmpeg(args, TrimFailed)
    except TrimFailed:
        # A stopped ffmpeg leaves a partial file, and the next run would use it as its cache.
        output_path.unlink(missing_ok=True)
        raise
    return output_path
