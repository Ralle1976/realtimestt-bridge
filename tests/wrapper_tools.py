"""Tools for the Node wrapper tests.

The wrappers are run for real in an isolated environment: HOME and the
HuggingFace cache point into the sandbox and python3 resolves to a fake that
behaves as FAKE_PYTHON_MODE says. That keeps the tests off the real model
cache, the real Python scripts (which record audio) and the daemon.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

requires_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# Variables that point at a directory; a test may only set them inside the sandbox.
PATH_VARIABLES = ("HOME", "HF_HOME", "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "XDG_CACHE_HOME")

FAKE_PYTHON = '''\
"""Fake python3 for the wrapper tests; FAKE_PYTHON_MODE selects the behavior."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# Repositories that hold a CTranslate2 model, as faster-whisper expects them.
# Anything else is a transformers-only repository: faster-whisper downloads the
# small files and then fails because there is no model.bin.
CTRANSLATE2_PREFIXES = (
    "Systran/faster-whisper-",
    "Systran/faster-distil-whisper-",
    "mobiuslabsgmbh/faster-whisper-",
)
SHORT_NAMES = {
    "distil-large-v3": "Systran/faster-distil-whisper-large-v3",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}


def hub_dir():
    """The cache directory, resolved like huggingface_hub does."""
    for name in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        if os.environ.get(name):
            return Path(os.environ[name])
    root = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface")
    return root / "hub"


def download(code):
    hf_id = re.search(r'WhisperModel\\("([^"]+)"', code).group(1)
    repo = SHORT_NAMES.get(hf_id, hf_id)
    if "/" not in repo:
        repo = f"Systran/faster-whisper-{repo}"
    model_dir = hub_dir() / f"models--{repo.replace('/', '--')}" / "snapshots" / "rev"
    model_dir.mkdir(parents=True)
    if repo.startswith(CTRANSLATE2_PREFIXES) and os.environ["FAKE_PYTHON_MODE"] == "download":
        (model_dir / "model.bin").write_bytes(b"\\0")
        print("Download complete!")
    else:
        print(f"Error: Unable to open file 'model.bin' in model '{repo}'", file=sys.stderr)
        sys.exit(1)


def start_daemon():
    """Start a sleeping child and write its PID, like the real daemon start.

    The child keeps the inherited stdout/stderr open, which is what made the
    wrapper hang. It also has to be a real running process with a PID file:
    the wrapper only reports success when it finds one.
    """
    runtime = Path(os.environ.get("STT_RUNTIME_DIR") or ".")
    runtime.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        # No fork on Windows: start a second interpreter that inherits the pipes.
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(15)"])
        pid = child.pid
    else:
        pid = os.fork()
        if pid == 0:
            os.setsid()
            time.sleep(15)
            os._exit(0)
    (runtime / "stt_daemon.pid").write_text(str(pid))
    print(json.dumps({"success": True, "message": "STT Hotkey Daemon gestartet"}))
    return pid


def write_status(pid, status, message=None, model="tiny"):
    """Write the status file the real daemon leaves for the wrappers."""
    runtime = Path(os.environ.get("STT_RUNTIME_DIR") or ".")
    data = {"status": status, "pid": pid, "model": model}
    if message:
        data["message"] = message
    (runtime / "stt_status").write_text(json.dumps(data))


def main():
    argv = sys.argv[1:]
    log = os.environ.get("FAKE_PYTHON_LOG")
    if log:
        settings = {k: v for k, v in os.environ.items() if k.startswith("STT_")}
        with open(log, "a") as handle:
            handle.write(json.dumps({"argv": argv, "stt_env": settings}) + "\\n")

    mode = os.environ.get("FAKE_PYTHON_MODE", "echo")
    if argv[-1:] == ["--check"]:
        # /stt-arm asks the daemon which package is missing before it starts it.
        if mode == "missing-arm-package":
            print(json.dumps({
                "ready": False,
                "missing": ["RealtimeSTT"],
                "message": (
                    "Fehlende Pakete: RealtimeSTT. "
                    "Installieren mit: pip install RealtimeSTT"
                ),
            }))
            sys.exit(1)
        print(json.dumps({"ready": True, "missing": [], "message": ""}))
    elif "-c" in argv:
        download(argv[argv.index("-c") + 1])
    elif argv == ["-"]:
        # The program arrives on stdin, the way a shell-safe interpreter gets it.
        download(sys.stdin.read())
    elif mode == "daemon-hangs" and argv[1:] == ["start"]:
        start_daemon()
    elif mode == "daemon-degraded" and argv[1:] == ["start"]:
        # Runs, but cannot record: the real daemon reports that in its status.
        pid = start_daemon()
        write_status(pid, "error", "Fehlende Pakete: sounddevice")
    elif mode == "daemon-ready" and argv[1:] == ["start"]:
        write_status(start_daemon(), "ready")
    elif mode == "daemon-runs":
        time.sleep(30)
    elif mode == "fail":
        print("boom", file=sys.stderr)
        sys.exit(1)
    elif mode == "garbage":
        print("Traceback: not JSON at all")
    elif mode == "script-error":
        failure = {"success": False, "error": "missing_dependency", "message": "not installed"}
        print(json.dumps(failure))
    else:
        print(json.dumps({
            "success": True,
            "transcript": "hello from the shim",
            "provider": "shim",
            "processing_time": 0.2,
            "model": "shim-model",
        }))


main()
'''

SHIM = '#!/bin/sh\nexec "{python}" "{script}" "$@"\n'

# Windows needs a few OS variables to start a child process at all (SYSTEMROOT
# for the crypto API, TEMP for temporary files). They carry no user state.
WINDOWS_ENV = (
    "SYSTEMROOT",
    "SystemRoot",
    "WINDIR",
    "windir",
    "ComSpec",
    "PATHEXT",
    "TEMP",
    "TMP",
)

# Windows resolves an interpreter through PATHEXT, so a shim needs a .cmd name.
WINDOWS_SHIM = '@echo off\r\n"{python}" "{script}" %*\r\n'

# A command that forwards to another program, used where a symlink would do.
WINDOWS_FORWARD = '@echo off\r\n"{program}" %*\r\n'


class NodeHarness:
    """Runs a wrapper with HOME, the model cache and python3 under the sandbox."""

    def __init__(self, home, workdir):
        self.home = home
        self.workdir = workdir
        self.hub = home / ".cache" / "huggingface" / "hub"
        self.bin = workdir / "bin"
        self._path = os.environ.get("PATH", os.defpath)
        self._mode = None

    def use_fake_python(self, mode="echo"):
        """Put a python3 on PATH that logs each call and follows mode."""
        self.bin.mkdir(exist_ok=True)
        (self.bin / "fake_python.py").write_text(FAKE_PYTHON)
        if os.name == "nt":
            # Windows resolves the interpreter through PATHEXT, so the shim
            # needs a .cmd extension to be found at all.
            shim = self.bin / "python.cmd"
            shim.write_text(
                WINDOWS_SHIM.format(
                    python=sys.executable, script=self.bin / "fake_python.py"
                )
            )
        else:
            shim = self.bin / "python3"
            shim.write_text(SHIM.format(python=sys.executable, script=self.bin / "fake_python.py"))
            shim.chmod(0o755)
        self._mode = mode

    def use_path_without_python(self):
        """Restrict PATH to node, so that python3 cannot be found."""
        node_only = self.workdir / "node-only"
        node_only.mkdir(exist_ok=True)
        if os.name == "nt":
            # Symlinks need privileges on Windows; a forwarding .cmd does not.
            (node_only / "node.cmd").write_text(
                WINDOWS_FORWARD.format(program=shutil.which("node"))
            )
        else:
            (node_only / "node").symlink_to(shutil.which("node"))
        self._path = str(node_only)

    def env(self, **overrides):
        """Environment for a wrapper run."""
        env = {}
        if os.name == "nt":
            env.update({name: os.environ[name] for name in WINDOWS_ENV if name in os.environ})
        env["HOME"] = str(self.home)
        if os.name == "nt":
            # Node and Python resolve the home directory from USERPROFILE on
            # Windows, not from HOME. Without this the wrapper would read and
            # write the real profile of the user running the tests.
            env["USERPROFILE"] = str(self.home)
        env["PATH"] = os.pathsep.join([str(self.bin), self._path])
        # Without this the wrappers use the real per-user temp directory for
        # their PID and trigger files, and one test run leaks into the next.
        env["STT_RUNTIME_DIR"] = str(self.workdir / "runtime")
        if self._mode:
            env["FAKE_PYTHON_MODE"] = self._mode
            env["FAKE_PYTHON_LOG"] = str(self.workdir / "python_calls.jsonl")
        for name, value in overrides.items():
            if name in PATH_VARIABLES:
                assert Path(value).resolve().is_relative_to(self.workdir), value
            env[name] = value
        return env

    def run(self, script, payload=None, timeout=20, **env):
        """Run commands/<script>, or a wrapper given by absolute path, with JSON on stdin."""
        path = script if os.path.isabs(script) else REPO_ROOT / "commands" / script
        return subprocess.run(
            ["node", str(path)],
            input=json.dumps(payload or {}).encode(),
            capture_output=True,
            timeout=timeout,
            env=self.env(**env),
            cwd=self.workdir,
            check=False,
        )

    def run_json(self, script, payload=None, timeout=20, **env):
        """Run a wrapper that prints its result as JSON on stdout."""
        proc = self.run(script, payload, timeout, **env)
        try:
            return json.loads(proc.stdout)
        except ValueError:
            raise AssertionError(
                f"stdout is not JSON:\n{proc.stdout.decode()}\n{proc.stderr.decode()}"
            ) from None

    @property
    def calls(self):
        """What the fake python3 was asked to do so far."""
        log = self.workdir / "python_calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text().splitlines()]

    def model_dir(self, repo, hub=None):
        """Cache directory of a model, whether it exists or not."""
        hub = hub or self.hub
        assert hub.resolve().is_relative_to(self.workdir), hub
        return hub / f"models--{repo.replace('/', '--')}"

    def cache_model(self, repo, hub=None, complete=True):
        """Create the cache layout faster-whisper leaves behind for a model."""
        model_dir = self.model_dir(repo, hub)
        if complete:
            snapshot = model_dir / "snapshots" / "rev"
            snapshot.mkdir(parents=True)
            (snapshot / "model.bin").write_bytes(b"\0")
        else:
            model_dir.mkdir(parents=True)
        return model_dir
