"""Tests for briefcast/retry.py — shared retry utility."""

from unittest.mock import MagicMock, call, patch

import pytest

from briefcast.retry import retry_call


def test_returns_result_on_first_attempt() -> None:
    fn = MagicMock(return_value="ok")
    result = retry_call(fn, (RuntimeError,))
    assert result == "ok"
    fn.assert_called_once()


def test_retries_on_retryable_exception_and_succeeds() -> None:
    fn = MagicMock(side_effect=[RuntimeError("fail"), RuntimeError("fail"), "ok"])
    result = retry_call(fn, (RuntimeError,), waits=[0, 0])
    assert result == "ok"
    assert fn.call_count == 3


def test_raises_after_exhausting_attempts() -> None:
    fn = MagicMock(side_effect=RuntimeError("persistent"))
    with pytest.raises(RuntimeError, match="persistent"):
        retry_call(fn, (RuntimeError,), waits=[0, 0, 0])
    assert fn.call_count == 4


def test_non_retryable_exception_propagates_immediately() -> None:
    fn = MagicMock(side_effect=ValueError("bad input"))
    with pytest.raises(ValueError, match="bad input"):
        retry_call(fn, (RuntimeError,), waits=[0, 0, 0])
    fn.assert_called_once()


def test_on_retry_callback_called_with_correct_args() -> None:
    error = RuntimeError("err")
    fn = MagicMock(side_effect=[error, "ok"])
    on_retry = MagicMock()
    with patch("briefcast.retry.time.sleep"):
        retry_call(fn, (RuntimeError,), waits=[10], on_retry=on_retry)
    on_retry.assert_called_once()
    args = on_retry.call_args[0]
    assert args[0] == 2  # attempt number
    assert args[1] == 10  # wait seconds
    assert isinstance(args[2], RuntimeError)


def test_sleeps_correct_durations() -> None:
    fn = MagicMock(side_effect=RuntimeError("fail"))
    with patch("briefcast.retry.time.sleep") as mock_sleep:
        with pytest.raises(RuntimeError):
            retry_call(fn, (RuntimeError,), waits=[5, 15, 30])
    assert mock_sleep.call_args_list == [call(5), call(15), call(30)]


def test_no_sleep_on_first_attempt() -> None:
    fn = MagicMock(return_value="ok")
    with patch("briefcast.retry.time.sleep") as mock_sleep:
        retry_call(fn, (RuntimeError,))
    mock_sleep.assert_not_called()
