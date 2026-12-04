"""Regression tests for defects found during the portfolio QA.

Every test pins the observable behavior that was broken; the docstring names
the defect. The cache layout is the one faster-whisper writes:
models--<org>--<name>/snapshots/<revision>/model.bin
"""

import json
import subprocess
import sys
from types import SimpleNamespace

import stt_hotkey_daemon
import stt_model_cache
import stt_model_downloader


def _cached_model(hf_cache_dir, repo):
    """Create the cache layout of a downloaded model and return its directory."""
    cache_dir = hf_cache_dir / f"models--{repo.replace('/', '--')}"
    snapshot = cache_dir / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.bin").write_bytes(b"\0" * 8)
    return cache_dir


def _stub_download(monkeypatch, sandbox, repos):
    """Make faster_whisper.WhisperModel place the model files instead of downloading."""
    downloaded = []

    class FakeWhisperModel:
        def __init__(self, hf_id, device, compute_type):
            downloaded.append(hf_id)
            _cached_model(sandbox.HF_CACHE_DIR, repos[hf_id])

    fake_module = SimpleNamespace(WhisperModel=FakeWhisperModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_module)
    monkeypatch.setattr(stt_model_downloader, "check_internet_connection", lambda timeout=5: True)
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: 10**6)
    return downloaded


def test_distil_en_found_in_cache(sandbox):
    """distil-en resolved to a directory faster-whisper never creates.

    faster-whisper downloads distil-large-v3 from
    Systran/faster-distil-whisper-large-v3, so the model was never reported
    as downloaded.
    """
    cache_dir = _cached_model(sandbox.HF_CACHE_DIR, "Systran/faster-distil-whisper-large-v3")

    assert stt_model_cache.get_model_cache_dir("distil-en") == cache_dir
    assert stt_model_cache.is_model_downloaded("distil-en") is True


def test_distil_en_download_succeeds(sandbox, monkeypatch):
    """`download distil-en` always ended with download_incomplete."""
    _stub_download(
        monkeypatch,
        sandbox,
        {"distil-large-v3": "Systran/faster-distil-whisper-large-v3"},
    )

    result = stt_model_downloader.download_model("distil-en")

    assert result["success"] is True, result


def test_failed_distil_en_download_is_removed(sandbox, monkeypatch):
    """A broken distil-en download stayed on disk because cleanup used the wrong dir."""

    class BrokenWhisperModel:
        def __init__(self, hf_id, device, compute_type):
            partial = sandbox.HF_CACHE_DIR / "models--Systran--faster-distil-whisper-large-v3"
            partial.mkdir(parents=True)
            (partial / "blobs").mkdir()
            raise RuntimeError("download interrupted")

    fake_module = SimpleNamespace(WhisperModel=BrokenWhisperModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_module)
    monkeypatch.setattr(stt_model_downloader, "check_internet_connection", lambda timeout=5: True)
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: 10**6)

    result = stt_model_downloader.download_model("distil-en")

    assert result["success"] is False
    assert not (sandbox.HF_CACHE_DIR / "models--Systran--faster-distil-whisper-large-v3").exists()


def test_distil_de_found_in_cache(sandbox):
    """Guard for the recommended model: distil-de resolves to the mobiuslabsgmbh repo."""
    cache_dir = _cached_model(
        sandbox.HF_CACHE_DIR, "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
    )

    assert stt_model_cache.get_model_cache_dir("distil-de") == cache_dir
    assert stt_model_cache.is_model_downloaded("distil-de") is True


def test_free_disk_space_on_a_fresh_home(sandbox):
    """get_free_disk_space_mb() raised FileNotFoundError.

    os.statvfs() was called on ~/.cache/huggingface, which does not exist
    before the first model download.
    """
    assert not sandbox.HF_CACHE_DIR.parent.exists()

    assert stt_model_downloader.get_free_disk_space_mb() > 0


def test_free_disk_space_partial_cache_path(sandbox):
    sandbox.HF_CACHE_DIR.parent.mkdir(parents=True)

    assert stt_model_downloader.get_free_disk_space_mb() > 0


def test_default_action_on_fresh_home(sandbox, monkeypatch, capsys):
    """`python3 stt_model_downloader.py` aborted with a traceback on a new machine."""
    monkeypatch.setattr(sys, "argv", ["stt_model_downloader.py"])

    stt_model_downloader.main()

    assert "STT-MODELLE" in capsys.readouterr().out


def test_status_action_on_a_fresh_home(sandbox, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stt_model_downloader.py", "status"])

    stt_model_downloader.main()

    status = json.loads(capsys.readouterr().out)
    assert status["success"] is True
    assert status["free_space_mb"] > 0
    assert status["internet_available"] is False
    assert status["selected_model"] == "tiny"


def _fake_whisper(monkeypatch, loaded):
    """Make faster_whisper.WhisperModel only record the model it is given."""
    fake_module = SimpleNamespace(
        WhisperModel=lambda name, device, compute_type: loaded.append(name)
    )
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_module)


def test_daemon_loads_default_model(sandbox, monkeypatch):
    """The daemon asked for Systran/faster-distil-de-whisper-large-v3.

    No such repository exists, so the daemon could never load its default model.
    """
    loaded = []
    _fake_whisper(monkeypatch, loaded)
    monkeypatch.setattr(stt_hotkey_daemon, "MODEL", "distil-de")

    assert stt_hotkey_daemon.STTHotkeyDaemon().load_model() is True
    assert loaded == ["large-v3-turbo"]


def test_daemon_start_detaches_child(sandbox, monkeypatch, capsys):
    """The daemon must not keep the pipes of the caller open.

    stt-hotkey-start.cjs waits for the pipes to close, so /stt-hotkey-start
    never returned while the daemon was running. The daemon runs as its own
    process with its own stdio, so the caller keeps its pipes.
    """
    spawns = []

    def fake_popen(command, **kwargs):
        spawns.append((command, kwargs))
        return SimpleNamespace(pid=4711)

    monkeypatch.setattr(stt_hotkey_daemon.subprocess, "Popen", fake_popen)
    # Not running before the start, running afterwards.
    pids = iter([None, 4711])
    monkeypatch.setattr(stt_hotkey_daemon, "is_running", lambda: next(pids))
    monkeypatch.setattr(sys, "argv", ["stt_hotkey_daemon.py", "start"])

    stt_hotkey_daemon.main()

    result = json.loads(capsys.readouterr().out)
    assert result["success"] is True, result
    assert result["pid"] == 4711

    (command, kwargs), = spawns
    assert command[0] == sys.executable
    assert command[-1] == "run"
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.DEVNULL


def test_daemon_start_reports_dead_child(sandbox, monkeypatch, capsys):
    """start answered success although no daemon was left running."""

    def fake_popen(command, **kwargs):
        return SimpleNamespace(pid=4711)

    monkeypatch.setattr(stt_hotkey_daemon.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(stt_hotkey_daemon, "is_running", lambda: None)
    monkeypatch.setattr(sys, "argv", ["stt_hotkey_daemon.py", "start"])

    stt_hotkey_daemon.main()

    result = json.loads(capsys.readouterr().out)
    assert result["success"] is False
