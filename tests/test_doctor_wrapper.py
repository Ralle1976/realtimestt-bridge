"""The /stt-doctor wrapper: what it hands to stt_doctor.py and what it answers.

The python on PATH is a fake that builds its report from the environment, so
these tests cover the wrapper alone: the input it refuses, the environment it
sets, its error answers and the exit code.
"""

import json
import re
import subprocess

import pytest
from wrapper_tools import REPO_ROOT, requires_node

import stt_doctor

PROVIDER = "STT_DOCTOR_PROVIDER"
SECONDS = "STT_DOCTOR_LEVEL_SECONDS"

# The shim on PATH runs this instead of FAKE_PYTHON. "fast" is its only ready
# provider, so a report can fail without a package being missing for real.
FAKE_DOCTOR = '''\
"""Fake python3 that answers like stt_doctor.py: a report built from the environment."""
import json
import os
import sys

mode = os.environ.get("FAKE_PYTHON_MODE", "echo")
log = os.environ.get("FAKE_PYTHON_LOG")
if log:
    settings = {k: v for k, v in os.environ.items() if k.startswith("STT_")}
    with open(log, "a") as handle:
        handle.write(json.dumps({"argv": sys.argv[1:], "stt_env": settings}) + "\\n")

if mode == "fail":
    print("SyntaxError: invalid syntax", file=sys.stderr)
    sys.exit(1)
elif mode == "garbage":
    print("Traceback: not JSON at all")
elif mode == "script-error":
    print(json.dumps({"success": False, "error": "invalid_input", "message": "unknown provider"}))
else:
    provider = os.environ.get("STT_DOCTOR_PROVIDER", "fast")
    ready = provider == "fast"
    print(json.dumps({
        "success": ready,
        "provider": provider,
        "ready": {name: name == "fast" for name in ("fast", "local", "cloud", "hotkey")},
        "checks": [{"id": "python", "status": "ok", "message": "Python 9.9"}],
        "fixes": [] if ready else ['"python" -m pip install openai'],
    }))
    # Like the real script: it answers with JSON and leaves with 0, the wrapper sets the exit code
'''


def use_fake_doctor(node, mode="echo"):
    """The python on PATH answers like stt_doctor.py; `mode` picks how it fails."""
    node.use_fake_python(mode)
    (node.bin / "fake_python.py").write_text(FAKE_DOCTOR)


def doctor(node, payload=None):
    """Run /stt-doctor with a JSON payload; returns the process and its answer."""
    proc = node.run("stt-doctor.cjs", payload)
    return proc, json.loads(proc.stdout)


@requires_node
def test_doctor_passes_the_report_on(node):
    use_fake_doctor(node)

    proc, report = doctor(node)

    assert proc.returncode == 0
    assert report["success"] is True
    assert report["provider"] == "fast"
    assert report["checks"] == [{"id": "python", "status": "ok", "message": "Python 9.9"}]
    assert node.calls[-1]["argv"] == [str(REPO_ROOT / "stt_doctor.py")]
    assert node.calls[-1]["stt_env"][PROVIDER] == "fast"


@requires_node
def test_doctor_leaves_with_the_answer(node):
    use_fake_doctor(node)

    proc, report = doctor(node, {"provider": " Cloud "})

    assert report["success"] is False
    assert report["provider"] == "cloud"
    assert report["fixes"] == ['"python" -m pip install openai']
    assert node.calls[-1]["stt_env"][PROVIDER] == "cloud"
    assert proc.returncode == 1


@requires_node
@pytest.mark.parametrize(
    "payload, seconds",
    [
        ({}, "0"),
        ({"seconds": 5}, None),
        ({"microphone": False}, "0"),
        ({"microphone": False, "seconds": 5}, None),
        ({"microphone": True}, "3"),
        ({"microphone": True, "seconds": 7}, "7"),
    ],
)
def test_doctor_measures_only_when_asked_for(node, payload, seconds):
    use_fake_doctor(node)

    proc, report = doctor(node, payload)

    if seconds is None:
        # Seconds without the microphone: the caller meant to measure, so
        # saying nothing and measuring nothing would mislead.
        assert report["error_type"] == "invalid_input"
        assert proc.returncode == 1
        assert node.calls == []
    else:
        assert proc.returncode == 0
        assert node.calls[-1]["stt_env"][SECONDS] == seconds


@requires_node
@pytest.mark.parametrize(
    "stdin, error_type",
    [
        ("{not json", "invalid_json"),
        ("[]", "invalid_json"),
        (json.dumps({"provider": "constructor"}), "invalid_provider"),
        (json.dumps({"provider": 5}), "invalid_provider"),
        (json.dumps({"microphone": "yes"}), "invalid_input"),
        (json.dumps({"microphone": True, "seconds": 0}), "invalid_input"),
        (json.dumps({"microphone": True, "seconds": 11}), "invalid_input"),
    ],
)
def test_doctor_refuses_bad_input_before_anything_runs(node, stdin, error_type):
    use_fake_doctor(node)

    proc = subprocess.run(
        ["node", str(REPO_ROOT / "commands" / "stt-doctor.cjs")],
        input=stdin.encode(),
        capture_output=True,
        timeout=20,
        env=node.env(),
        cwd=node.workdir,
        check=False,
    )

    assert proc.returncode == 1
    assert json.loads(proc.stdout)["error_type"] == error_type
    assert node.calls == []


@requires_node
def test_doctor_names_a_missing_python(node):
    node.use_path_without_python()

    proc, report = doctor(node)

    assert proc.returncode == 1
    assert report["error_type"] == "missing"
    assert "STT_PYTHON" in report["message"]
    assert node.calls == []


@requires_node
@pytest.mark.parametrize(
    "mode, error_type, part",
    [
        ("fail", "error", "SyntaxError"),
        ("garbage", "parse_error", "not JSON at all"),
        ("script-error", "invalid_input", "unknown provider"),
    ],
)
def test_doctor_reports_a_check_that_did_not_answer(node, mode, error_type, part):
    """The check that diagnoses everything else has to survive its own failure."""
    use_fake_doctor(node, mode)

    proc, report = doctor(node)

    assert proc.returncode == 1
    assert report["success"] is False
    assert report["error_type"] == error_type
    assert part in report["message"]
    if error_type == "error":
        assert "STT_PYTHON" in report["message"]


def test_the_wrapper_validates_what_the_script_validates():
    """Both sides check the input; a drift would refuse what the other one accepts."""
    wrapper = (REPO_ROOT / "commands" / "stt-doctor.cjs").read_text(encoding="utf-8")

    providers = re.search(r"const PROVIDERS = \[(.*?)\]", wrapper).group(1)
    assert re.findall(r'"(\w+)"', providers) == list(stt_doctor.PROVIDERS)
    limit = re.search(r"const MAX_LEVEL_SECONDS = (\d+)", wrapper).group(1)
    assert float(limit) == stt_doctor.MAX_LEVEL_SECONDS
