"""Behavior of commands/stt-hotkey-start.cjs and stt-hotkey-stop.cjs.

The real daemon is never started: python3 is a fake that starts a sleeping
child and writes its PID, inside the sandbox runtime directory.
"""

import json

import pytest
from wrapper_tools import requires_node

pytestmark = [pytest.mark.node, requires_node]


def test_start_returns_while_pipes_stay_open(node):
    """The wrapper exits although the daemon holds the inherited pipes.

    Before the fix the wrapper waited for the pipes to close and never
    returned. It also reports success now: the child is alive and its PID
    file exists, so a failure answer here would be wrong.
    """
    node.use_fake_python("daemon-hangs")

    proc = node.run("stt-hotkey-start.cjs", timeout=10)
    result = json.loads(proc.stdout)

    assert result["success"] is True, result
    assert proc.returncode == 0, proc.stderr


def test_start_reports_daemon_failure(node):
    node.use_fake_python("fail")

    proc = node.run("stt-hotkey-start.cjs")
    result = json.loads(proc.stdout)

    assert result["success"] is False
    assert result["error"] == "daemon_start_failed"
    assert "boom" in result["stderr"]
    # The exit code follows the success field; it used to stay 0.
    assert proc.returncode == 1


def test_start_surfaces_a_degraded_daemon(node):
    """A daemon that runs but cannot record names its reason at start.

    Before this, the start answer was a bare success while the reason was
    only in the status file: the user saw a working start and a dead hotkey.
    """
    node.use_fake_python("daemon-degraded")

    proc = node.run("stt-hotkey-start.cjs")
    result = json.loads(proc.stdout)

    assert result["success"] is True
    assert proc.returncode == 0
    assert result["status"] == "error"
    assert result["ready"] is False
    assert "sounddevice" in result["status_message"]
    assert result["model"] == "tiny"


def test_second_start_keeps_the_reason(node):
    """Starting an already running daemon repeats its readiness, not a blank success."""
    node.use_fake_python("daemon-degraded")
    node.run_json("stt-hotkey-start.cjs")

    result = node.run_json("stt-hotkey-start.cjs")

    assert result["already_running"] is True
    assert result["ready"] is False
    assert "sounddevice" in result["status_message"]


def test_start_reports_a_ready_daemon(node):
    node.use_fake_python("daemon-ready")

    result = node.run_json("stt-hotkey-start.cjs")

    assert result["success"] is True
    assert result["status"] == "ready"
    assert result["ready"] is True
    assert "status_message" not in result


def test_stop_without_daemon(node):
    """Without a PID file nothing is signaled and the command still succeeds."""
    result = node.run_json("stt-hotkey-stop.cjs")

    assert result["success"] is True
    assert "laeuft nicht" in result["message"]
