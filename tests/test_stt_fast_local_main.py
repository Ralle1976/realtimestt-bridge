"""The JSON output of stt_fast_local.py's main().

Recording and transcription are replaced by stubs: these tests are about the
decisions main() takes before and around them.
"""

import json
import sys
import types

import pytest

import stt_fast_local

AUDIO = b"RIFF" + b"\0" * 2000  # longer than the 1000 bytes main() demands


def _stub_recorder(monkeypatch, audio_data=AUDIO, error=None):
    """Replace record_audio; returns the keyword arguments it was called with."""
    calls = []

    def record_audio(**kwargs):
        calls.append(kwargs)
        if error is not None:
            raise error
        return audio_data

    monkeypatch.setattr(stt_fast_local, "record_audio", record_audio)
    return calls


def _stub_transcriber(monkeypatch, result=None):
    """Replace transcribe_local; returns the (audio, language, model) calls."""
    calls = []

    def transcribe_local(audio_data, language=None, model_size="tiny"):
        calls.append((audio_data, language, model_size))
        if result is None:
            return {"success": True, "transcript": "Hallo Welt", "model": model_size}
        return result

    monkeypatch.setattr(stt_fast_local, "transcribe_local", transcribe_local)
    return calls


def _dependencies_present(monkeypatch):
    """Make check_dependencies pass with importable package stubs."""
    pyaudio = types.ModuleType("pyaudio")
    pyaudio.paInt16 = 8
    monkeypatch.setitem(sys.modules, "pyaudio", pyaudio)
    whisper = types.ModuleType("faster_whisper")
    whisper.WhisperModel = object
    monkeypatch.setitem(sys.modules, "faster_whisper", whisper)


def _model_present(monkeypatch):
    """Let main() pass the check for a model that is in the cache.

    The check itself is covered by test_selected_model.py against real cache
    directories; these tests are about the decisions around it.
    """
    monkeypatch.setattr(stt_fast_local, "check_model_downloaded", lambda model: None)


def _main_json(capsys):
    """Run main() and return the JSON it printed."""
    stt_fast_local.main()
    return json.loads(capsys.readouterr().out)


def test_main_reports_missing_dependencies(monkeypatch, capsys):
    """Dependency problems are reported before any recording is attempted."""
    _dependencies_present(monkeypatch)
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert out["error"] == "missing_dependencies"
    assert "faster-whisper" in out["message"]
    assert calls == []


def test_main_rejects_unknown_model(monkeypatch, capsys):
    """A model outside MODEL_MAPPING is refused before the microphone is opened."""
    monkeypatch.setenv("STT_MODEL", "huge")
    _dependencies_present(monkeypatch)
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "invalid_model"
    assert "'huge'" in out["message"]
    assert all(name in out["message"] for name in stt_fast_local.MODEL_MAPPING)
    assert calls == []


@pytest.mark.parametrize("model", sorted(stt_fast_local.MODEL_MAPPING))
def test_main_accepts_every_mapped_model(monkeypatch, capsys, model):
    """Each name in MODEL_MAPPING passes validation and reaches the result."""
    monkeypatch.setenv("STT_MODEL", model)
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
    _stub_recorder(monkeypatch)
    transcriptions = _stub_transcriber(monkeypatch)

    out = _main_json(capsys)

    assert transcriptions == [(AUDIO, None, model)]
    assert out["success"] is True
    assert out["model"] == model


def test_main_defaults_to_tiny_model(monkeypatch, capsys):
    """Without STT_MODEL the tiny model is used, as the README documents."""
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
    _stub_recorder(monkeypatch)
    transcriptions = _stub_transcriber(monkeypatch)

    out = _main_json(capsys)

    assert transcriptions == [(AUDIO, None, "tiny")]
    assert out["model"] == "tiny"


def test_main_rejects_short_audio(monkeypatch, capsys):
    """Less than 1000 bytes counts as silence; nothing is transcribed."""
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
    _stub_recorder(monkeypatch, audio_data=b"\0" * 999)
    transcriptions = _stub_transcriber(monkeypatch)

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "no_speech"
    assert "No speech" in out["message"]
    assert transcriptions == []


def test_main_sends_audio_from_1000_bytes(monkeypatch, capsys):
    """The size check is exclusive: exactly 1000 bytes are still transcribed."""
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
    _stub_recorder(monkeypatch, audio_data=b"\0" * 1000)
    transcriptions = _stub_transcriber(monkeypatch)

    out = _main_json(capsys)

    assert transcriptions == [(b"\0" * 1000, None, "tiny")]
    assert out["success"] is True


def test_main_reports_audio_error(monkeypatch, capsys):
    """A RuntimeError from the recorder is reported as audio_error."""
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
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
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
    _stub_recorder(monkeypatch, error=OSError(message))

    out = _main_json(capsys)

    assert out == {"success": False, "error": "audio_error", "message": message}


def test_main_reports_unexpected_error(monkeypatch, capsys):
    """Any other exception still ends in JSON instead of a traceback."""
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
    _stub_recorder(monkeypatch, error=ValueError("bad sample rate"))

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "error"
    assert "bad sample rate" in out["message"]


def test_main_passes_environment(monkeypatch, capsys):
    """STT_* variables reach the recorder and the transcription."""
    monkeypatch.setenv("STT_LANGUAGE", "de")
    monkeypatch.setenv("STT_MODEL", "distil-en")
    monkeypatch.setenv("STT_MAX_SECONDS", "5")
    monkeypatch.setenv("STT_SILENCE_THRESHOLD", "1.5")
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
    recordings = _stub_recorder(monkeypatch)
    transcriptions = _stub_transcriber(monkeypatch)

    out = _main_json(capsys)

    assert recordings == [{"max_seconds": 5.0, "silence_threshold": 1.5}]
    assert transcriptions == [(AUDIO, "de", "distil-en")]
    assert out["success"] is True


def test_main_prints_result_unchanged(monkeypatch, capsys):
    """Whatever the transcription reports reaches the user unchanged."""
    _dependencies_present(monkeypatch)
    _model_present(monkeypatch)
    _stub_recorder(monkeypatch)
    failure = {"success": False, "error": "transcription_error", "message": "broken"}
    _stub_transcriber(monkeypatch, result=failure)

    assert _main_json(capsys) == failure
