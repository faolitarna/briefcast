"""The Hypothesis settings for all property tests.

Every test uses the default limit of 20 examples. A test of an important algorithm or a numerical calculation
selects the limit of 100 with a decorator:

    @important_algorithm
    @given(...)
    def test_property(...) -> None:

The same examples run each time, and no result of an earlier run is saved, so a check gives the same result on
every computer.
"""

from hypothesis import settings

settings.register_profile("code-checks", max_examples=20, derandomize=True, database=None)
settings.load_profile("code-checks")

important_algorithm = settings(max_examples=100)
