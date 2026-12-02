"""Behavior of stt_once.py (one-shot recognition with RealtimeSTT).

RealtimeSTT is replaced by a stub recorder: each text() call feeds the next
scripted utterances to the callback and advances a fake clock by one second,
so the wait loop ends deterministically without real time.
"""

import json
import sys
import types
from types import SimpleNamespace

import pytest

import stt_once

NO_SPEECH = {
    "success": False,
    "error": "no_speech",
    "message": "No speech detected within the configured time window.",
}


class _WaitDidNotEnd(BaseException):
    """The wait loop ignored its time limit.

    Not an Exception on purpose: the loop swallows every Exception.
    """


class _Clock:
    """Time source of the wait loop; only the fake recorder and sleep let time pass."""

    def __init__(self):
        self.now = 1_000_000.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def _fake_recorder(monkeypatch, steps=()):
    """Install a RealtimeSTT stub; returns the recorders, calls and clock.

    Each text() call runs one step and lets one second pass. A step is a list
    of utterances fed to the callback, or an exception to raise.
    """
    seen = SimpleNamespace(recorders=[], calls=[], clock=_Clock())
    monkeypatch.setattr(stt_once, "time", seen.clock)

    class AudioToTextRecorder:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            seen.recorders.append(self)

        def text(self, callback, **options):
            if len(seen.calls) > 1000:
                raise _WaitDidNotEnd
            step = steps[len(seen.calls)] if len(seen.calls) < len(steps) else []
            seen.calls.append(options)
            seen.clock.now += 1.0
            if isinstance(step, BaseException):
                raise step
            for utterance in step:
                callback(utterance)

    module = types.ModuleType("RealtimeSTT")
    module.AudioToTextRecorder = AudioToTextRecorder
    monkeypatch.setitem(sys.modules, "RealtimeSTT", module)
    return seen


def _main_json(capsys):
    """Run main() and return the JSON it printed."""
    stt_once.main()
    return json.loads(capsys.readouterr().out)


def test_missing_realtimestt_is_reported(monkeypatch, capsys):
    """Without RealtimeSTT the command prints JSON instead of a traceback."""
    monkeypatch.setitem(sys.modules, "RealtimeSTT", None)

    out = _main_json(capsys)

    assert out["success"] is False
    assert out["error"] == "import_failed"
    assert "RealtimeSTT" in out["message"]
    assert out["details"]


def test_transcript_is_returned(monkeypatch, capsys):
    """The first utterance ends the wait and is printed stripped."""
    seen = _fake_recorder(monkeypatch, steps=[["  Hallo Welt  "]])

    out = _main_json(capsys)

    assert out == {"success": True, "transcript": "Hallo Welt"}
    assert seen.calls == [{"timeout": 0.1}]


def test_utterances_of_one_call_are_joined(monkeypatch, capsys):
    """Several texts from one recorder call form one transcript."""
    seen = _fake_recorder(monkeypatch, steps=[["Eins", "Zwei"]])

    out = _main_json(capsys)

    assert out == {"success": True, "transcript": "Eins Zwei"}
    assert len(seen.calls) == 1


def test_blank_utterances_are_ignored(monkeypatch, capsys):
    """Whitespace-only callbacks neither count as speech nor end the wait."""
    seen = _fake_recorder(monkeypatch, steps=[["   "], [""], ["  Hallo  "]])

    out = _main_json(capsys)

    assert out == {"success": True, "transcript": "Hallo"}
    assert len(seen.calls) == 3


def test_no_speech_after_max_seconds(monkeypatch, capsys):
    """Without any recognized text the wait ends after STT_MAX_SECONDS."""
    monkeypatch.setenv("STT_MAX_SECONDS", "3")
    seen = _fake_recorder(monkeypatch)

    start = seen.clock.now
    out = _main_json(capsys)

    assert out == NO_SPEECH
    assert 3 < seen.clock.now - start <= 4


def test_default_time_window_is_two_minutes(monkeypatch, capsys):
    """Without STT_MAX_SECONDS the wait lasts 120 seconds, as documented."""
    seen = _fake_recorder(monkeypatch)

    start = seen.clock.now
    out = _main_json(capsys)

    assert out == NO_SPEECH
    assert 120 < seen.clock.now - start <= 121


@pytest.mark.parametrize("language", ["de", None])
def test_recorder_gets_language_from_env(monkeypatch, language):
    """STT_LANGUAGE is passed to the recorder; without it the defaults are used."""
    if language is None:
        monkeypatch.delenv("STT_LANGUAGE", raising=False)
    else:
        monkeypatch.setenv("STT_LANGUAGE", language)
    seen = _fake_recorder(monkeypatch, steps=[["Hallo"]])

    stt_once.main()

    expected = {"language": language} if language else {}
    assert seen.recorders[0].kwargs == expected


def test_recorder_error_does_not_crash(monkeypatch, capsys):
    """A failing recorder yields a JSON answer instead of a traceback."""
    monkeypatch.setenv("STT_MAX_SECONDS", "2")
    _fake_recorder(monkeypatch, steps=[OSError("device busy")])

    out = _main_json(capsys)

    assert out["success"] is False
    assert "error" in out


def test_recorder_error_waits_before_retry(monkeypatch, capsys):
    """A recorder that keeps failing was retried in a tight loop for up to two minutes."""
    monkeypatch.setenv("STT_MAX_SECONDS", "2")
    seen = _fake_recorder(monkeypatch, steps=[OSError("device busy")] * 100)

    _main_json(capsys)

    assert len(seen.calls) > 1
    assert seen.clock.sleeps == [0.1] * len(seen.calls)
