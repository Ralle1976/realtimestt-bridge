"""The OpenAI transcription: the request, its errors and the uploaded WAV."""

import os
import sys
import types
from types import SimpleNamespace

import pytest

import stt_cloud

AUDIO = b"RIFF" + b"\0" * 2000  # longer than the 1000 bytes main() demands
# Assembled at runtime so that no key-like literal is ever written to disk.
FAKE_KEY = "not" + "-a" + "-real" + "-key"


class _APIError(Exception):
    """Base of the error hierarchy, mirroring openai.APIError."""


class _AuthenticationError(_APIError):
    """Like openai.AuthenticationError a subclass of APIError."""


class _RateLimitError(_APIError):
    """Like openai.RateLimitError a subclass of APIError."""


def _fake_openai(monkeypatch, reply="Hallo Welt", error=None):
    """Replace the openai package with a stub; returns what the client received."""
    seen = SimpleNamespace(calls=[], keys=[], timeouts=[])

    def create(**kwargs):
        # The script closes the file right after the call: keep what was sent.
        kwargs["content"] = kwargs["file"].read()
        kwargs["path"] = kwargs["file"].name
        seen.calls.append(kwargs)
        if error is not None:
            raise error
        return reply

    class Client:
        # The client is built with a timeout; accept any keyword it is given.
        def __init__(self, api_key=None, **kwargs):
            seen.keys.append(api_key)
            seen.timeouts.append(kwargs.get("timeout"))
            self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=create))

    module = types.ModuleType("openai")
    module.OpenAI = Client
    module.APIError = _APIError
    module.AuthenticationError = _AuthenticationError
    module.RateLimitError = _RateLimitError
    monkeypatch.setitem(sys.modules, "openai", module)
    return seen


def test_missing_api_key_is_auth_error(monkeypatch):
    """Without OPENAI_API_KEY nothing is uploaded; the user gets an auth hint."""
    seen = _fake_openai(monkeypatch)

    result = stt_cloud.transcribe_with_openai(AUDIO)

    assert result["success"] is False
    assert result["error"] == "auth"
    assert result["retryable"] is False
    assert "OPENAI_API_KEY" in result["message"]
    assert seen.calls == []


def test_transcript_is_returned(monkeypatch):
    """A successful upload yields the transcript; key and timeout reach the client."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    seen = _fake_openai(monkeypatch, reply="  Hallo Welt \n")

    result = stt_cloud.transcribe_with_openai(AUDIO)

    assert result["success"] is True
    assert result["transcript"] == "Hallo Welt"
    assert result["processing_time"] >= 0
    assert seen.keys == [FAKE_KEY]
    assert seen.timeouts == [60.0]


def test_whisper_request_fields(monkeypatch):
    """Whisper-1 gets the audio as an open file and is asked for plain text."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    seen = _fake_openai(monkeypatch)

    stt_cloud.transcribe_with_openai(AUDIO)

    (call,) = seen.calls
    assert call["model"] == "whisper-1"
    assert call["response_format"] == "text"
    assert call["file"].mode == "rb"
    assert call["content"] == AUDIO
    assert "language" not in call


@pytest.mark.parametrize(
    ("language", "expected"), [("de", "de"), ("de-DE", "de-DE"), (None, None)]
)
def test_language_reaches_the_request(monkeypatch, language, expected):
    """A language skips auto-detection; without one the API decides."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    seen = _fake_openai(monkeypatch)

    stt_cloud.transcribe_with_openai(AUDIO, language)

    assert seen.calls[0].get("language") is expected


def test_invalid_language_is_rejected(monkeypatch):
    """An invalid language code is refused before anything is uploaded."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    seen = _fake_openai(monkeypatch)

    result = stt_cloud.transcribe_with_openai(AUDIO, "not a language")

    assert result["success"] is False
    assert result["error"] == "invalid_input"
    assert result["retryable"] is False
    assert "not a language" in result["message"]
    assert seen.calls == []
    assert seen.keys == []


@pytest.mark.parametrize(
    ("error", "code", "fragment"),
    [
        (_AuthenticationError("bad key"), "auth", "authentication failed"),
        (_RateLimitError("slow down"), "limit", "rate limit"),
        (_APIError("server error"), "api_error", "server error"),
        (OSError("connection reset"), "error", "connection reset"),
    ],
    ids=["authentication", "rate-limit", "api", "other"],
)
def test_errors_are_mapped(monkeypatch, error, code, fragment):
    """Every failure becomes JSON with its error code and retryable=False."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    _fake_openai(monkeypatch, error=error)

    result = stt_cloud.transcribe_with_openai(AUDIO)

    assert result["success"] is False
    assert result["error"] == code
    assert result["retryable"] is False
    assert fragment in result["message"]


@pytest.mark.parametrize(
    "error", [None, _AuthenticationError("bad key"), OSError("broken")],
    ids=["success", "api-error", "failure"],
)
def test_temp_wav_is_removed(monkeypatch, sandbox, error):
    """The uploaded WAV is deleted afterwards, whatever the outcome."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    seen = _fake_openai(monkeypatch, error=error)

    stt_cloud.transcribe_with_openai(AUDIO)

    assert seen.calls[0]["path"].endswith(".wav")
    assert seen.calls[0]["content"] == AUDIO
    assert not os.path.exists(seen.calls[0]["path"])
    assert list(sandbox.root.glob("tmp*.wav")) == []
