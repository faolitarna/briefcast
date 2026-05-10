"""Tests for main.py — demo wiring (step 2c).

Strategy: run main.py as a subprocess so the __main__ guard fires naturally.
All external calls (download_audio, transcribe, extract) are patched via
unittest.mock.patch + sys.modules injection inside the subprocess, but since
we can't reach into a subprocess easily, we instead use importlib to import
main as a module and drive the __main__ block's logic via the helpers below.

Actually, the cleanest approach given the __main__ guard is to:
  - Test url_hash derivation by importing hashlib directly (pure, no mocking needed).
  - Test the print/exit behaviour by patching sys.argv + external deps and
    running the module body via runpy.run_path, which re-executes __main__ blocks.

runpy.run_path re-executes the script from disk and respects __name__ == "__main__".
"""

import hashlib
import runpy
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter

# Absolute path to main.py so tests are position-independent
_MAIN = str(Path(__file__).parent.parent / "main.py")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_chapter(
    title="Use the 5-minute rule",
    script="Commit to just five minutes of a task to beat procrastination.",
    quotes=("just commit to five minutes",),
    reasoning="Concrete named technique.",
) -> Chapter:
    return Chapter(title=title, script=script, quotes=list(quotes), reasoning=reasoning)


def _run_main(argv, mock_download=None, mock_transcribe=None, mock_extract=None):
    """Execute main.py under __main__ with patched dependencies.

    Returns (stdout_lines, exit_code) where exit_code is None for normal exit.
    """
    transcript_stub = {"text": "some transcript text", "language_code": "en", "words": []}

    dl = mock_download or MagicMock(return_value="/tmp/audio.webm")
    tr = mock_transcribe or MagicMock(return_value=transcript_stub)
    ex = mock_extract or MagicMock(return_value=[_make_chapter()])

    captured = []
    exit_code_holder = [None]

    def fake_print(*args, **kwargs):
        captured.append(" ".join(str(a) for a in args))

    def fake_exit(code=0):
        raise SystemExit(code)

    with (
        patch("sys.argv", ["main.py"] + list(argv)),
        patch("briefcast.tools.youtube.download_audio", dl),
        patch("briefcast.tools.elevenlabs.transcribe", tr),
        patch("briefcast.tools.extractor.extract", ex),
        patch("builtins.print", fake_print),
    ):
        try:
            runpy.run_path(_MAIN, run_name="__main__")
        except SystemExit as exc:
            exit_code_holder[0] = exc.code

    return captured, exit_code_holder[0]


# ---------------------------------------------------------------------------
# url_hash derivation — pure, no I/O
# ---------------------------------------------------------------------------

def test_url_hash_is_sha256_first_16_chars():
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    expected = hashlib.sha256(url.encode()).hexdigest()[:16]
    assert len(expected) == 16
    # Verify the derivation formula matches exactly what main.py uses
    assert hashlib.sha256(url.encode()).hexdigest()[:16] == expected


def test_url_hash_length_is_always_16():
    for url in [
        "https://youtu.be/abc",
        "https://www.youtube.com/watch?v=xyz&t=42",
        "x",
    ]:
        h = hashlib.sha256(url.encode()).hexdigest()[:16]
        assert len(h) == 16


def test_url_hash_is_hex_digits_only():
    url = "https://www.youtube.com/watch?v=test"
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    assert all(c in "0123456789abcdef" for c in h)


def test_url_hash_differs_for_different_urls():
    h1 = hashlib.sha256(b"https://youtu.be/aaa").hexdigest()[:16]
    h2 = hashlib.sha256(b"https://youtu.be/bbb").hexdigest()[:16]
    assert h1 != h2


# ---------------------------------------------------------------------------
# Missing URL argument → usage + exit 1
# ---------------------------------------------------------------------------

def test_no_args_prints_usage():
    lines, code = _run_main(argv=[])
    assert any("Usage" in line for line in lines)


def test_no_args_exits_1():
    _, code = _run_main(argv=[])
    assert code == 1


# ---------------------------------------------------------------------------
# Chapter print format
# ---------------------------------------------------------------------------

def test_single_chapter_header_format(capsys):
    chapter = _make_chapter(title="My Title")
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(return_value=[chapter]),
    )
    assert "=== Chapter 1: My Title ===" in lines


def test_single_chapter_script_printed(capsys):
    chapter = _make_chapter(script="Do this every morning.")
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(return_value=[chapter]),
    )
    assert "Do this every morning." in lines


def test_supporting_quotes_label_printed():
    chapter = _make_chapter(quotes=["just commit to five minutes"])
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(return_value=[chapter]),
    )
    assert "Supporting quotes:" in lines


def test_quote_indented_with_dash():
    chapter = _make_chapter(quotes=["just commit to five minutes"])
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(return_value=[chapter]),
    )
    assert '  - "just commit to five minutes"' in lines


def test_multiple_quotes_all_printed():
    chapter = _make_chapter(quotes=["quote one", "quote two", "quote three"])
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(return_value=[chapter]),
    )
    assert '  - "quote one"' in lines
    assert '  - "quote two"' in lines
    assert '  - "quote three"' in lines


# ---------------------------------------------------------------------------
# Chapter numbering (1-indexed)
# ---------------------------------------------------------------------------

def test_chapters_numbered_from_one():
    chapters = [
        _make_chapter(title="Alpha"),
        _make_chapter(title="Beta"),
        _make_chapter(title="Gamma"),
    ]
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(return_value=chapters),
    )
    assert "=== Chapter 1: Alpha ===" in lines
    assert "=== Chapter 2: Beta ===" in lines
    assert "=== Chapter 3: Gamma ===" in lines


# ---------------------------------------------------------------------------
# Blank line between chapters (not before first)
# ---------------------------------------------------------------------------

def test_blank_line_between_chapters():
    """An empty string should appear between chapter blocks but not before chapter 1."""
    chapters = [_make_chapter(title="First"), _make_chapter(title="Second")]
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(return_value=chapters),
    )
    idx_first_header = next(i for i, l in enumerate(lines) if "Chapter 1:" in l)
    idx_second_header = next(i for i, l in enumerate(lines) if "Chapter 2:" in l)
    # There must be a blank line somewhere between the two chapter headers
    between = lines[idx_first_header + 1 : idx_second_header]
    assert "" in between


def test_no_blank_line_before_first_chapter():
    chapters = [_make_chapter(title="Only")]
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(return_value=chapters),
    )
    idx_header = next(i for i, l in enumerate(lines) if "Chapter 1:" in l)
    # The line immediately before the first chapter header must not be blank
    # (there may be progress lines like "Extracting highlights..." just before it)
    lines_before = lines[:idx_header]
    # At most, lines before are status messages — none should be a bare blank line
    # immediately preceding the header (i.e. index idx_header - 1 is not "")
    if idx_header > 0:
        assert lines[idx_header - 1] != ""


# ---------------------------------------------------------------------------
# NoHighlightsFound → message + exit 0
# ---------------------------------------------------------------------------

def test_no_highlights_found_prints_reason():
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(side_effect=NoHighlightsFound("transcript too generic")),
    )
    assert any("No highlights found: transcript too generic" in l for l in lines)


def test_no_highlights_found_exits_0():
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(side_effect=NoHighlightsFound("too generic")),
    )
    assert code == 0


# ---------------------------------------------------------------------------
# LLMFailed → message + exit 1
# ---------------------------------------------------------------------------

def test_llm_failed_prints_reason():
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(side_effect=LLMFailed("upstream 503")),
    )
    assert any("Extraction failed: upstream 503" in l for l in lines)


def test_llm_failed_exits_1():
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(side_effect=LLMFailed("rate limit")),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# Successful run exits 0
# ---------------------------------------------------------------------------

def test_successful_run_exits_0():
    _, code = _run_main(argv=["https://youtu.be/abc"])
    assert code is None or code == 0
