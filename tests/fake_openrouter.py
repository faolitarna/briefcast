"""A stand-in for the OpenRouter server, used by the `openrouter` fixture."""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, override

import httpx


class _BodyStream(httpx.SyncByteStream):
    """A body that arrives after the headers, as from a real server."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    @override
    def __iter__(self) -> Iterator[bytes]:
        yield self._body


@dataclass
class FakeOpenRouter:
    """Stands in for the OpenRouter server: the real SDK runs against it.

    `answers` holds the next answers in order: (status, JSON or audio body), or an exception to raise.
    The last answer repeats. `requests` holds the JSON body of each request received.
    """

    answers: list[tuple[int, dict[str, Any] | bytes] | Exception] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)

    def answer_chat(self, content: str | None, cost: float | None = 0.0042) -> None:
        """Add a chat completion in the shape of the OpenRouter API reference."""
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        body = {
            "id": "gen-1",
            "object": "chat.completion",
            "created": 1,
            "model": "test/model",
            "system_fingerprint": None,
            "choices": [
                {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}},
            ],
            "usage": usage if cost is None else {**usage, "cost": cost},
        }
        self.answers.append((200, body))

    def answer_transcription(
        self, text: str, language: str = "Polish", cost: float | None = 0.021, duration: float | None = 1860.0
    ) -> None:
        """Add a `verbose_json` transcription in the shape of the OpenRouter API reference."""
        usage = {"seconds": 1860.0} if cost is None else {"seconds": 1860.0, "cost": cost}
        body = {"text": text, "task": "transcribe", "language": language, "duration": duration, "usage": usage}
        self.answers.append((200, body))

    def answer_speech(self, audio: bytes) -> None:
        """Add a speech answer: the audio is the whole body."""
        self.answers.append((200, audio))

    def answer_error(self, status: int, message: str) -> None:
        self.answers.append((status, {"error": {"code": status, "message": message}}))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.read()))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        status, body = answer
        if isinstance(body, bytes):
            headers = {"content-type": "audio/mpeg"}
            return httpx.Response(status, stream=_BodyStream(body), headers=headers, request=request)
        return httpx.Response(status, json=body, request=request)
