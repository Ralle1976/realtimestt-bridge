"""The JSON output of stt_cloud.py's main().

Recording is replaced by a stub and the OpenAI client by the fake of
test_stt_cloud_openai.py: these tests are about the decisions main() takes
before and around them.
"""

import json
import sys
import types

import pytest
from test_stt_cloud_openai import AUDIO, FAKE_KEY, _fake_openai

import stt_cloud


def _stub_recorder(monkeypatch, audio_data=AUDIO, error=None):
    """Replace record_audio; returns the keyword arguments it was called with."""
    calls = []

    def record_audio(**kwargs):
        calls.append(kwargs)
        if error is not None:
            raise error
        return audio_data

    monkeypatch.setattr(stt_cloud, "record_audio", record_audio)
    return calls


def _dependencies_present(monkeypatch):
    """Make check_dependencies pass; returns what the OpenAI stub received."""
    module = types.ModuleType("pyaudio")
    module.paInt16 = 8
    monkeypatch.setitem(sys.modules, "pyaudio", module)
    return _fake_openai(monkeypatch)


def _main_json(capsys):
    """Run main() and return the JSON it printed."""
    stt_cloud.main()
    return json.loads(capsys.readouterr().out)


def test_main_reports_missing_dependencies(monkeypatch, capsys):
    """Dependency problems are reported before any recording is attempted."""
    _fake_openai(monkeypatch)
    monkeypatch.setitem(sys.modules, "pyaudio", None)
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert out["error"] == "missing_dependencies"
    assert "pyaudio" in out["message"]
    assert calls == []


def test_main_needs_api_key_before_recording(monkeypatch, capsys):
    """Without a key the recording could not be used: refuse before it is taken.

    The user used to speak a sentence, wait, and then read that the key is
    missing.
    """
    _dependencies_present(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "   ")
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert out["error"] == "auth"
    assert "OPENAI_API_KEY" in out["message"]
    assert out["retryable"] is False
    assert calls == []


def test_main_rejects_short_audio(monkeypatch, capsys):
    """Less than 1000 bytes counts as silence; nothing is sent to OpenAI."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    seen = _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch, audio_data=b"\0" * 999)

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "no_speech"
    assert "No speech" in out["message"]
    assert seen.calls == []


def test_main_sends_audio_from_1000_bytes(monkeypatch, capsys):
    """The size check is exclusive: exactly 1000 bytes are still transcribed."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    seen = _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch, audio_data=b"\0" * 1000)

    out = _main_json(capsys)

    assert out["success"] is True
    assert seen.calls[0]["content"] == b"\0" * 1000


def test_main_reports_audio_error(monkeypatch, capsys):
    """A RuntimeError from the recorder is reported as audio_error."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch, error=RuntimeError("No audio input device found"))

    out = _main_json(capsys)

    assert out == {
        "success": False,
        "error": "audio_error",
        "message": "No audio input device found",
    }


def test_main_reports_microphone_open_failure(monkeypatch, capsys):
    """PortAudio refusing the device is an audio_error, not an unexpected error."""
    message = "Could not open the input device 'Mic': [Errno -9997] Invalid sample rate"
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch, error=OSError(message))

    out = _main_json(capsys)

    assert out == {"success": False, "error": "audio_error", "message": message}


def test_main_reports_unexpected_error(monkeypatch, capsys):
    """Any other exception still ends in JSON instead of a traceback."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch, error=ValueError("bad sample rate"))

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "error"
    assert "bad sample rate" in out["message"]


def test_main_passes_environment(monkeypatch, capsys):
    """STT_* variables reach the recorder and the transcription."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("STT_LANGUAGE", "de")
    monkeypatch.setenv("STT_MAX_SECONDS", "5")
    monkeypatch.setenv("STT_SILENCE_THRESHOLD", "1.5")
    seen = _dependencies_present(monkeypatch)
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert calls == [{"max_seconds": 5.0, "silence_threshold": 1.5}]
    assert seen.calls[0]["language"] == "de"
    assert out["success"] is True


@pytest.mark.parametrize(
    ("variable", "value", "fragment"),
    [
        ("STT_LANGUAGE", "not a language", "Invalid language code"),
        ("STT_MAX_SECONDS", "not-a-number", "Invalid numeric value for STT_MAX_SECONDS"),
        ("STT_MAX_SECONDS", "99999", "between 0.1 and 3600.0"),
        ("STT_SILENCE_THRESHOLD", "0", "between 0.05 and 300.0"),
    ],
)
def test_main_rejects_invalid_configuration(monkeypatch, capsys, variable, value, fragment):
    """A broken STT_* setting is reported as invalid_config before recording."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.setenv(variable, value)
    seen = _dependencies_present(monkeypatch)
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "invalid_config"
    assert out["retryable"] is False
    assert fragment in out["message"]
    assert calls == []
    assert seen.calls == []


def test_main_lets_openai_detect_language(monkeypatch, capsys):
    """Without STT_LANGUAGE no language is sent, so OpenAI detects it."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    seen = _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch)

    _main_json(capsys)

    assert "language" not in seen.calls[0]
