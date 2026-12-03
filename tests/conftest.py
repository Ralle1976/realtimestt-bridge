"""Shared fixtures for the Linux test suite.

Every test runs inside a sandbox: HOME points to a temporary directory, the
working directory is switched into it, the STT_* / API-key environment is
cleared, network access is disabled and the path constants of the scripts are
rebound. A test therefore cannot touch the real user state that these scripts
manage by default: ~/.config/claude-stt, the HuggingFace model cache,
~/.claude/stt_* and the /tmp/stt_* daemon files.
"""

import importlib
import os
import pathlib
import socket
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

# Ensure the repository root is importable when running bare `pytest`.
REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import pytest  # noqa: E402
import wrapper_tools  # noqa: E402

# Script modules and the path constants they compute at import time,
# each relative to the sandbox HOME.
_PATH_CONSTANTS = {
    "stt_models": {
        "HF_CACHE_DIR": ".cache/huggingface/hub",
        "CONFIG_DIR": ".config/claude-stt",
        "SELECTED_MODEL_FILE": ".config/claude-stt/selected_model",
    },
    "stt_model_downloader": {
        "HF_CACHE_DIR": ".cache/huggingface/hub",
        "CONFIG_DIR": ".config/claude-stt",
        "SELECTED_MODEL_FILE": ".config/claude-stt/selected_model",
    },
    "stt_model_cache": {
        "HF_CACHE_DIR": ".cache/huggingface/hub",
    },
    "stt_hotkey_daemon": {
        "RUNTIME_DIR": "run",
        "PID_FILE": "run/stt_daemon.pid",
        "STATUS_FILE": "run/stt_status",
        "TRANSCRIPT_FILE": "run/stt_transcript.txt",
        "START_TRIGGER": "run/stt_start",
        "STOP_TRIGGER": "run/stt_stop",
        "EVENTS_FILE": ".claude/stt_events.jsonl",
        "LOG_FILE": ".claude/stt_hotkey.log",
    },
}

_INHERITED_ENV = ("OPENAI_API_KEY", "HF_HOME", "HUGGINGFACE_HUB_CACHE", "XDG_RUNTIME_DIR")


class NetworkBlockedError(OSError):
    """Raised instead of opening a connection.

    An OSError, because that is what the scripts handle as a failed connection.
    """


def _no_network(*_args, **_kwargs):
    raise NetworkBlockedError("network access is not allowed in tests")


class _NoNetworkSocket:
    """Stand-in for socket.socket so that direct socket creation fails too."""

    def __init__(self, *_args, **_kwargs):
        raise NetworkBlockedError("network access is not allowed in tests")


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Isolate a test from the real HOME, network and STT environment."""
    home = tmp_path / "home"
    home.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(pathlib.Path, "home", staticmethod(lambda: home))
    monkeypatch.chdir(tmp_path)

    for name in list(os.environ):
        if name.startswith("STT_") or name in _INHERITED_ENV:
            monkeypatch.delenv(name)

    monkeypatch.setattr(socket, "create_connection", _no_network)
    monkeypatch.setattr(socket, "socket", _NoNetworkSocket)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    paths = {"home": home, "root": tmp_path}
    for module_name, constants in _PATH_CONSTANTS.items():
        module = importlib.import_module(module_name)
        for constant, relative in constants.items():
            target = home / relative
            monkeypatch.setattr(module, constant, target)
            paths[constant] = target

    # The daemon writes its files without creating the directory, /tmp exists
    paths["PID_FILE"].parent.mkdir(parents=True, exist_ok=True)

    return SimpleNamespace(**paths)


@pytest.fixture
def node(sandbox):
    """Harness for the Node wrappers, see wrapper_tools.NodeHarness."""
    return wrapper_tools.NodeHarness(sandbox.home, sandbox.root)


@pytest.fixture(scope="session", autouse=True)
def checkout_untouched():
    """The suite must not change the files of the checkout it runs in.

    A script that rewrites a tracked file makes every later test run against a
    different program, and the failure surfaces in the wrong place.
    """
    root = Path(REPO_ROOT)
    tracked = (
        sorted(root.glob("*.py"))
        + sorted(root.glob("*.sh"))
        + sorted((root / "commands").glob("*.cjs"))
        + sorted((root / "lib").glob("*.cjs"))
    )
    before = {path: path.read_bytes() for path in tracked}

    yield

    changed = []
    for path, data in before.items():
        try:
            if path.read_bytes() != data:
                changed.append(path.name)
        except OSError:
            changed.append(path.name)
    backups = [path.name for path in (root / "commands").glob("backup-*")]
    assert not changed, f"the tests changed files of the checkout: {', '.join(changed)}"
    assert not backups, f"the tests left backups in the checkout: {', '.join(backups)}"
