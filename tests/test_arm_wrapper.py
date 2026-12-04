"""Behavior of commands/stt-arm.cjs.

The wrapper starts the daemon and its PID file next to its own directory, so
it runs from a copy of the plugin inside the sandbox. python3 is a fake that
either dies at once or only sleeps; the real daemon is never started.
"""

import json
import os
import shutil
import signal
import subprocess
import sys

import pytest
from wrapper_tools import REPO_ROOT, requires_node

import stt_common

pytestmark = [pytest.mark.node, requires_node]


@pytest.fixture
def arm(sandbox):
    """Path of the copied stt-arm.cjs; the PID file is written next to it."""
    root = sandbox.root / "plugin"
    shutil.copytree(REPO_ROOT / "commands", root / "commands")
    shutil.copytree(REPO_ROOT / "lib", root / "lib")
    for script in REPO_ROOT.glob("*.py"):
        shutil.copy(script, root)
    return root / "commands" / "stt-arm.cjs"


def pid_file(arm):
    return arm.parent.parent / "stt_daemon.pid"


def kill(pid):
    # Windows has no SIGKILL; SIGTERM ends the process there as well.
    sig = getattr(signal, "SIGKILL", signal.SIGTERM)
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        pass


def test_arm_reports_daemon_that_dies(node, arm):
    """Without RealtimeSTT the daemon exits at once and is not armed."""
    node.use_fake_python("fail")

    result = node.run_json(str(arm))

    assert result["success"] is False
    assert result["error"] == "daemon_start_failed"
    assert not pid_file(arm).exists()


def test_arm_names_the_missing_package(node, arm):
    """A missing RealtimeSTT is answered with its name, not with a log hint.

    Before the check the daemon died in the background, the wrapper said
    "exit code 0" and pointed at a log file the user had to find.
    """
    node.use_fake_python("missing-arm-package")

    proc = node.run(str(arm))
    result = json.loads(proc.stdout)

    assert result["success"] is False
    assert result["error_type"] == "missing_dependencies"
    assert "RealtimeSTT" in result["message"]
    assert "pip install RealtimeSTT" in result["message"]
    assert proc.returncode == 1
    assert not pid_file(arm).exists()


def test_arm_stores_daemon_pid(node, arm):
    node.use_fake_python("daemon-runs")

    result = node.run_json(str(arm))
    pid = int(pid_file(arm).read_text())
    try:
        assert result["success"] is True, result
        assert result["pid"] == pid
        # Signal 0 does not exist on Windows; the helper of the project asks
        # the operating system for the process instead.
        assert stt_common.is_process_running(pid)
    finally:
        kill(pid)


def test_arm_ignores_stale_pid_file(node, arm):
    """The PID file of a daemon that died must not block the next start."""
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    pid_file(arm).write_text(f"{dead.pid}\n")
    node.use_fake_python("daemon-runs")

    result = node.run_json(str(arm))
    pid = int(pid_file(arm).read_text())
    try:
        assert result["success"] is True, result
        assert pid != dead.pid
    finally:
        kill(pid)


def test_arm_refuses_second_daemon(node, arm):
    """While a daemon runs the command only reports it and starts nothing."""
    pid_file(arm).write_text(f"{os.getpid()}\n")

    result = node.run_json(str(arm))

    assert result["success"] is False
    assert "already armed" in result["message"]
    assert node.calls == []
