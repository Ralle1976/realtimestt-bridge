"""The `status` command of stt_hotkey_daemon.py with leftover files.

The daemon keeps its PID and status file in /tmp, where other users can
create, alter or own files with the same name. The command has to answer
every time instead of ending in a traceback.
"""

import json
import os
import sys

import pytest

import stt_hotkey_daemon


def _eperm(*_args, **_kwargs):
    raise PermissionError(1, "Operation not permitted")


def _run_status(monkeypatch, capsys):
    """Run `stt_hotkey_daemon.py status` and return the JSON it prints."""
    monkeypatch.setattr(sys, "argv", ["stt_hotkey_daemon.py", "status"])
    stt_hotkey_daemon.main()
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("content", ["[]", "null", '"ready"'])
def test_broken_status_file(sandbox, monkeypatch, capsys, content):
    """`status` ended in a TypeError when the status file held no JSON object."""
    sandbox.STATUS_FILE.write_text(content)

    result = _run_status(monkeypatch, capsys)
    assert result["status"] == "not_running"
    assert result["running"] is False


def test_pid_of_another_user(sandbox, monkeypatch, capsys):
    """A stale PID file naming a process of another user ended in a traceback.

    os.kill answers EPERM for such a process. It is not our daemon, so the
    file is a leftover and the daemon counts as not running.
    """
    monkeypatch.setattr(os, "kill", _eperm)
    sandbox.PID_FILE.write_text("4242")

    assert _run_status(monkeypatch, capsys)["running"] is False
    assert not sandbox.PID_FILE.exists()


def test_pid_file_of_another_user(sandbox, monkeypatch, capsys):
    """A leftover in /tmp that cannot be removed must not break the answer."""
    monkeypatch.setattr(os, "kill", _eperm)
    monkeypatch.setattr(type(sandbox.PID_FILE), "unlink", _eperm)
    sandbox.PID_FILE.write_text("4242")

    assert _run_status(monkeypatch, capsys)["running"] is False


def test_non_positive_pid(sandbox, monkeypatch, capsys):
    """PID 0 or a negative one made os.kill address a whole process group."""
    signals = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: signals.append(pid))
    sandbox.PID_FILE.write_text("0")

    assert _run_status(monkeypatch, capsys)["running"] is False
    assert signals == []
    assert not sandbox.PID_FILE.exists()
