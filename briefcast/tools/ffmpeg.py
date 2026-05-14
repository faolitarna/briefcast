import subprocess
from pathlib import Path

from briefcast.errors import AssembleFailed


def concat_to_m4a(audio_paths: list[Path], output_path: Path) -> Path:
    """Concatenate chapter MP3s into a single .m4a highlight reel.

    Inserts 1.5s of silence between chapters, normalises to -16 LUFS,
    encodes as AAC-LC 128 kbps 44.1 kHz.
    """
    if not audio_paths:
        raise AssembleFailed("No chapter audio paths provided")

    n = len(audio_paths)
    filter_complex = _build_filter(n)

    input_flags: list[str] = []
    for p in audio_paths:
        input_flags += ["-i", str(p)]

    cmd = [
        "ffmpeg", "-y",
        *input_flags,
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-c:a", "aac",
        "-b:a", "128k",
        "-ar", "44100",
        str(output_path),
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired as e:
        raise AssembleFailed("ffmpeg timed out after 300s") from e
    if result.returncode != 0:
        raise AssembleFailed(
            f"ffmpeg exited {result.returncode}: {result.stderr[-500:]}"
        )

    return output_path


def _build_filter(n: int) -> str:
    """Build a filter_complex string for N chapter inputs.

    Single chapter: apply loudnorm directly.
    Multiple chapters: interleave 1.5s silence between each, concat, then loudnorm.
    """
    # I=-16: target integrated loudness (-16 LUFS, iPhone-native spec)
    # TP=-1.5: true peak ceiling (prevents clipping on lossy codecs like AAC)
    # LRA=11: loudness range — default; controls how much dynamic compression is applied
    if n == 1:
        return "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[out]"

    parts: list[str] = []
    for i in range(n - 1):
        # asetpts=PTS-STARTPTS resets timestamps after atrim; without it, concat produces gaps.
        parts.append(
            f"anullsrc=r=44100:cl=stereo,atrim=duration=1.5,asetpts=PTS-STARTPTS[sil{i}]"
        )

    concat_inputs = "".join(
        f"[{i}:a][sil{i}]" if i < n - 1 else f"[{i}:a]"
        for i in range(n)
    )
    # N chapters interleaved with N-1 silence gaps = 2N-1 total segments for concat.
    n_segments = 2 * n - 1
    parts.append(f"{concat_inputs}concat=n={n_segments}:v=0:a=1[acat]")
    parts.append("[acat]loudnorm=I=-16:TP=-1.5:LRA=11[out]")

    return ";".join(parts)
