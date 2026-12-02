"""Behavior of commands/stt-hotkey-start.cjs and stt-hotkey-stop.cjs.

The real daemon is never started: python3 is a fake that only forks a
sleeping child, and no /tmp/stt_* file is written.
"""

import json
from pathlib import Path

import pytest
from wrapper_tools import requires_node

pytestmark = [pytest.mark.node, requires_node]


@pytest.fixture(autouse=True)
def leave_real_daemon_alone():
    """The wrapper reads the real PID file; a running daemon is not ours."""
    if Path("/tmp/stt_daemon.pid").exists():
        pytest.skip("an STT daemon is running on this machine")


def test_start_returns_while_pipes_stay_open(node):
    """The wrapper never exited while the daemon held the inherited pipes."""
    node.use_fake_python("daemon-hangs")

    proc = node.run("stt-hotkey-start.cjs", timeout=10)

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["error"] == "daemon_start_failed"


def test_start_reports_daemon_failure(node):
    node.use_fake_python("fail")

    result = node.run_json("stt-hotkey-start.cjs")

    assert result["success"] is False
    assert result["error"] == "daemon_start_failed"
    assert "boom" in result["stderr"]


def test_stop_without_daemon(node):
    """Without a PID file nothing is signaled and the command still succeeds."""
    result = node.run_json("stt-hotkey-stop.cjs")

    assert result["success"] is True
    assert "laeuft nicht" in result["message"]
