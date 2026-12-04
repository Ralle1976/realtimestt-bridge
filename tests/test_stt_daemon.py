"""Behavior of stt_daemon.py (continuous listening with RealtimeSTT).

RealtimeSTT is replaced by a stub recorder. Each text() call feeds scripted
utterances to the daemon's callback; every script ends with a KeyboardInterrupt
so the daemon loop stops without threads or real time.
"""

import json
import sys
import time
import types
from types import SimpleNamespace

import pytest

import stt_daemon


class _LoopDidNotEnd(BaseException):
    """The daemon loop went on after the script ended.

    Not an Exception on purpose: the loop swallows every Exception.
    """


def _fake_recorder(monkeypatch, steps):
    """Install the RealtimeSTT stub and fake time; returns what the daemon did.

    A step is a list of utterances fed to the callback, or an exception that
    the recorder raises instead.
    """
    seen = SimpleNamespace(recorders=[], calls=[], sleeps=[])
    fake_time = SimpleNamespace(strftime=time.strftime, sleep=seen.sleeps.append)
    monkeypatch.setattr(stt_daemon, "time", fake_time)

    class AudioToTextRecorder:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            seen.recorders.append(self)

        def text(self, callback, **options):
            if len(seen.calls) >= len(steps):
                raise _LoopDidNotEnd
            step = steps[len(seen.calls)]
            seen.calls.append(options)
            if isinstance(step, BaseException):
                raise step
            for utterance in step:
                callback(utterance)

    module = types.ModuleType("RealtimeSTT")
    module.AudioToTextRecorder = AudioToTextRecorder
    monkeypatch.setitem(sys.modules, "RealtimeSTT", module)
    return seen


def _events(sandbox):
    """Trigger events the daemon wrote to stt_triggers.jsonl."""
    path = sandbox.root / "stt_triggers.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _log(sandbox):
    """Content of the daemon log."""
    return (sandbox.root / "stt_daemon.log").read_text(encoding="utf-8")


def test_missing_realtimestt_is_logged(monkeypatch, sandbox, capsys):
    """Without RealtimeSTT the daemon logs the problem and exits non-zero."""
    monkeypatch.setitem(sys.modules, "RealtimeSTT", None)

    with pytest.raises(SystemExit) as excinfo:
        stt_daemon.main()

    assert excinfo.value.code == 1
    assert "Failed to import RealtimeSTT" in _log(sandbox)
    assert not (sandbox.root / "stt_triggers.jsonl").exists()
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("language", ["de", None])
def test_recorder_gets_language_from_env(monkeypatch, language):
    """STT_LANGUAGE is passed to the recorder; without it the defaults are used."""
    if language is None:
        monkeypatch.delenv("STT_LANGUAGE", raising=False)
    else:
        monkeypatch.setenv("STT_LANGUAGE", language)
    seen = _fake_recorder(monkeypatch, steps=[KeyboardInterrupt()])

    stt_daemon.main()

    expected = {"language": language} if language else {}
    assert seen.recorders[0].kwargs == expected


def test_trigger_sequence_is_logged(monkeypatch, sandbox):
    """Only the utterances between start and stop word become events."""
    steps = [
        ["Text vor dem Start"],
        ["Claude schreibe erstelle eine Datei"],
        ["mit Inhalt"],
        ["CLAUDE STOP"],
        ["wird nicht mehr aufgezeichnet"],
        KeyboardInterrupt(),
    ]
    _fake_recorder(monkeypatch, steps)

    stt_daemon.main()

    assert _events(sandbox) == [
        {
            "type": "start",
            "trigger_prefix": "claude schreibe",
            "raw_text": "Claude schreibe erstelle eine Datei",
            "command_text": "erstelle eine Datei",
        },
        {"type": "text", "raw_text": "mit Inhalt"},
        {"type": "stop", "stop_word": "claude stop", "raw_text": "CLAUDE STOP"},
    ]
    assert (
        "STT daemon started with trigger_prefix='claude schreibe', "
        "stop_word='claude stop'" in _log(sandbox)
    )


def test_trigger_words_come_from_env(monkeypatch, sandbox):
    """STT_TRIGGER_PREFIX and STT_STOP_WORD replace the default words."""
    monkeypatch.setenv("STT_TRIGGER_PREFIX", "Computer")
    monkeypatch.setenv("STT_STOP_WORD", "Danke")
    steps = [["computer mach das"], ["Danke"], KeyboardInterrupt()]
    _fake_recorder(monkeypatch, steps)

    stt_daemon.main()

    events = _events(sandbox)
    assert [event["type"] for event in events] == ["start", "stop"]
    assert events[0]["trigger_prefix"] == "computer"
    assert events[0]["command_text"] == "mach das"
    assert events[1]["stop_word"] == "danke"


@pytest.mark.parametrize("utterance", ["claude stop", "ganz normaler Text", "   "])
def test_harmless_utterances_write_nothing(monkeypatch, sandbox, utterance):
    """A stop word while idle, unrelated text and blanks produce no event file."""
    _fake_recorder(monkeypatch, steps=[[utterance], KeyboardInterrupt()])

    stt_daemon.main()

    assert not (sandbox.root / "stt_triggers.jsonl").exists()


def test_start_resets_after_each_stop(monkeypatch, sandbox):
    """A second start trigger after a stop word opens a new dictation."""
    steps = [
        ["claude schreibe erster Teil"],
        ["claude stop"],
        ["zweiter Teil"],
        ["claude schreibe dritter Teil"],
        ["vierter Teil"],
        KeyboardInterrupt(),
    ]
    _fake_recorder(monkeypatch, steps)

    stt_daemon.main()

    events = _events(sandbox)
    assert [event["type"] for event in events] == ["start", "stop", "start", "text"]
    assert events[3]["raw_text"] == "vierter Teil"


def test_recorder_error_keeps_daemon_alive(monkeypatch, sandbox):
    """A failing recorder call is logged; after a pause the loop goes on."""
    steps = [OSError("device busy"), ["claude schreibe weiter"], KeyboardInterrupt()]
    seen = _fake_recorder(monkeypatch, steps)

    stt_daemon.main()

    log = _log(sandbox)
    assert "Error in recorder loop: device busy" in log
    assert seen.sleeps == [1.0]
    assert [event["type"] for event in _events(sandbox)] == ["start"]
    assert "KeyboardInterrupt, exiting" in log


def test_keyboard_interrupt_stops_daemon(monkeypatch, sandbox):
    """Ctrl-C ends the loop; the recorder is not asked again."""
    seen = _fake_recorder(monkeypatch, steps=[KeyboardInterrupt()])

    stt_daemon.main()

    assert len(seen.calls) == 1
    assert "KeyboardInterrupt, exiting" in _log(sandbox)
