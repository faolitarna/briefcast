"""Property tests: rules that must hold for many inputs. tests/conftest.py sets the default limit."""

import json
import re
import tempfile
from pathlib import Path
from unittest.mock import patch

from hypothesis import given, settings
from hypothesis import strategies as st

from briefcast.models import Chapter, ExtractionResult, LLMResult
from briefcast.tools.highlight_extractor import extract_highlights

_ANSWER = {
    "overview": "Overview.",
    "closing": "Closing.",
    "chapters": [{"title": "Title", "script": "Script.", "quotes": [], "reasoning": "Reason."}],
}


def _requested_script_words(duration_secs: float) -> int:
    """Return the length that the prompt asks for."""
    llm_result = LLMResult(content=json.dumps(_ANSWER), cost=0.0)
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("briefcast.tools.highlight_extractor.call_llm", return_value=llm_result) as call_llm,
    ):
        extract_highlights("transcript", Path(folder) / "chapters.json", duration_secs)
    match = re.search(r"All scripts together have about (-?\d+) words", call_llm.call_args.args[0])
    assert match
    return int(match[1])


_DURATIONS = st.floats(min_value=1, max_value=12 * 60 * 60)


@settings(max_examples=100)
@given(_DURATIONS, _DURATIONS)
def test_longer_podcast_never_asks_for_a_shorter_summary(first: float, second: float) -> None:
    """The summary is a fixed share of the podcast, up to five minutes, so it can only grow or stay the same."""
    shorter, longer = sorted((first, second))

    # 75 and 685 words are the limits for a very short podcast and for a summary of five minutes.
    assert 75 <= _requested_script_words(shorter) <= _requested_script_words(longer) <= 685


_CHAPTERS = st.builds(Chapter, title=st.text(), script=st.text(), quotes=st.lists(st.text()), reasoning=st.text())


@given(st.builds(ExtractionResult, overview=st.text(), closing=st.text(), chapters=st.lists(_CHAPTERS, max_size=5)))
def test_saved_summary_loads_unchanged(summary: ExtractionResult) -> None:
    """A second run reads the saved summary instead of calling the LLM, so it must get the same content."""
    saved = json.dumps(summary.to_dict(), ensure_ascii=False)

    assert ExtractionResult.from_dict(json.loads(saved)) == summary
