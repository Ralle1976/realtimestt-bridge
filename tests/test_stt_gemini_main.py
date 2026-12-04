"""The JSON output of stt_gemini.py's main().

Recording is replaced by a stub and the Gemini CLI by the fake of
test_stt_gemini_cli.py: these tests are about the decisions main() takes
before and around them.
"""

import json
import sys
import types

from test_stt_gemini_cli import AUDIO, PROBE, _fake_cli

import stt_gemini


def _pyaudio_present(monkeypatch):
    """Register an importable pyaudio stub."""
    module = types.ModuleType("pyaudio")
    module.paInt16 = 8
    monkeypatch.setitem(sys.modules, "pyaudio", module)


def _stub_recorder(monkeypatch, audio_data=AUDIO, error=None):
    """Replace record_audio; returns the keyword arguments it was called with."""
    calls = []

    def record_audio(**kwargs):
        calls.append(kwargs)
        if error is not None:
            raise error
        return audio_data

    monkeypatch.setattr(stt_gemini, "record_audio", record_audio)
    return calls


def _dependencies_present(monkeypatch, *more_outcomes):
    """Make check_dependencies pass; returns the CLI call records."""
    _pyaudio_present(monkeypatch)
    return _fake_cli(monkeypatch, (0, "", ""), *more_outcomes)


def _main_json(capsys):
    """Run main() and return the JSON it printed."""
    stt_gemini.main()
    return json.loads(capsys.readouterr().out)


def test_main_reports_missing_dependencies(monkeypatch, capsys):
    """An absent CLI is reported before any recording is attempted."""
    _pyaudio_present(monkeypatch)
    cli_calls = _fake_cli(monkeypatch, FileNotFoundError("gemini"))
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert out["error"] == "missing_dependencies"
    assert "gemini-cli (not installed)" in out["message"]
    assert calls == []
    assert [call.command for call in cli_calls] == [PROBE]


def test_main_rejects_short_audio(monkeypatch, capsys):
    """Less than 1000 bytes counts as silence; the CLI is not asked to transcribe."""
    cli_calls = _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch, audio_data=b"\0" * 999)

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "no_speech"
    assert "No speech" in out["message"]
    assert [call.command for call in cli_calls] == [PROBE]


def test_main_sends_audio_from_1000_bytes(monkeypatch, capsys):
    """The size check is exclusive: exactly 1000 bytes are still transcribed."""
    cli_calls = _dependencies_present(monkeypatch, (0, "Hallo Welt", ""))
    _stub_recorder(monkeypatch, audio_data=b"\0" * 1000)

    out = _main_json(capsys)

    assert out["success"] is True
    assert out["transcript"] == "Hallo Welt"
    assert len(cli_calls) == 2


def test_main_reports_audio_error(monkeypatch, capsys):
    """A RuntimeError from the recorder is reported as audio_error."""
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
    _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch, error=OSError(message))

    out = _main_json(capsys)

    assert out == {"success": False, "error": "audio_error", "message": message}


def test_main_rejects_invalid_model_before_recording(monkeypatch, capsys):
    """A typo in STT_GEMINI_MODEL is refused before the user has spoken."""
    monkeypatch.setenv("STT_GEMINI_MODEL", "bad;model")
    cli_calls = _dependencies_present(monkeypatch)
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "invalid_config"
    assert "bad;model" in out["message"]
    assert calls == []
    assert [call.command for call in cli_calls] == [PROBE]


def test_main_reports_unexpected_error(monkeypatch, capsys):
    """Any other exception still ends in JSON instead of a traceback."""
    _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch, error=ValueError("bad sample rate"))

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "error"
    assert "bad sample rate" in out["message"]


def test_main_passes_environment(monkeypatch, capsys):
    """STT_* variables reach the recorder and the prompt."""
    monkeypatch.setenv("STT_LANGUAGE", "de")
    monkeypatch.setenv("STT_MAX_SECONDS", "5")
    monkeypatch.setenv("STT_SILENCE_THRESHOLD", "1.5")
    cli_calls = _dependencies_present(monkeypatch, (0, "Hallo Welt", ""))
    calls = _stub_recorder(monkeypatch)

    out = _main_json(capsys)

    assert calls == [{"max_seconds": 5.0, "silence_threshold": 1.5}]
    assert " in de" in cli_calls[1].options["input"]
    assert out["success"] is True
