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


def test_stop_without_daemon(node):
    """Without a PID file nothing is signaled and the command still succeeds."""
    result = node.run_json("stt-hotkey-stop.cjs")

    assert result["success"] is True
    assert "laeuft nicht" in result["message"]
