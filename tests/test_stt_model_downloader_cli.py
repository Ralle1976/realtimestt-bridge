"""Behavior tests for the command line of stt_model_downloader.py.

The action is the first argument, the model the second. Every action except
"list" answers with one JSON document on stdout; progress text goes to stderr.
faster-whisper is faked, and internet and free disk space are patched wherever
a download may be attempted.
"""

import json
import sys
from types import SimpleNamespace

import pytest

import stt_model_downloader


@pytest.fixture(autouse=True)
def _no_real_faster_whisper(monkeypatch):
    """Keep the real faster-whisper out; a test installs its own fake or none."""
    monkeypatch.setitem(sys.modules, "faster_whisper", None)


@pytest.fixture
def online(monkeypatch):
    """Internet is available and 1 TB is free."""
    monkeypatch.setattr(stt_model_downloader, "check_internet_connection", lambda timeout=5: True)
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: 10**6)


def _store_model(hf_cache_dir, repo):
    """Create the cache layout of a downloaded model; return its directory."""
    cache_dir = hf_cache_dir / f"models--{repo.replace('/', '--')}"
    snapshot = cache_dir / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.bin").write_bytes(b"\0" * 8)
    return cache_dir


def _fake_download(monkeypatch, sandbox):
    """Fake WhisperModel that stores every requested model like a download."""

    def download(hf_id):
        _store_model(sandbox.HF_CACHE_DIR, f"Systran/faster-whisper-{hf_id}")

    fake_module = SimpleNamespace(WhisperModel=lambda hf_id, device, compute_type: download(hf_id))
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_module)


def _run(monkeypatch, capsys, *args):
    """Call main() with the given arguments; return what it printed to stdout/stderr."""
    monkeypatch.setattr(sys, "argv", ["stt_model_downloader.py", *args])
    stt_model_downloader.main()

    captured = capsys.readouterr()
    return captured.out, captured.err


def _run_json(monkeypatch, capsys, *args):
    """Call main() and parse the JSON document it printed."""
    out, _ = _run(monkeypatch, capsys, *args)
    return json.loads(out)


def test_actions_are_case_insensitive(monkeypatch, capsys):
    """The action is matched regardless of how it is typed."""
    status = _run_json(monkeypatch, capsys, "Status")

    assert status["success"] is True


def test_list_action_prints_table(monkeypatch, capsys):
    """list is the human-readable view, not JSON."""
    out, _ = _run(monkeypatch, capsys, "list")

    assert "STT-MODELLE - Speech-to-Text Model Manager" in out.splitlines()
    assert not out.lstrip().startswith("{")


def test_status_action_prints_json(sandbox, monkeypatch, capsys):
    """status answers with the full status as one JSON document."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")
    assert stt_model_downloader.set_selected_model("small") is True
    monkeypatch.setattr(stt_model_downloader, "check_internet_connection", lambda timeout=5: True)

    status = _run_json(monkeypatch, capsys, "status")

    assert status["success"] is True
    assert status["selected_model"] == "small"
    assert status["internet_available"] is True
    assert status["models"]["small"]["downloaded"] is True


def test_download_action_prints_json(sandbox, online, monkeypatch, capsys):
    """Progress goes to stderr; stdout stays one parseable JSON document."""
    _fake_download(monkeypatch, sandbox)

    out, err = _run(monkeypatch, capsys, "download", "base")

    result = json.loads(out)
    assert result["success"] is True
    assert result["model"] == "base"
    assert "Lade Modell 'base' herunter" in err
    assert stt_model_downloader.is_model_downloaded("base") is True


@pytest.mark.parametrize(
    ("model", "error"),
    [("nope", "invalid_model"), ("base", "no_internet")],
    ids=["unknown model", "offline"],
)
def test_download_action_reports_errors(monkeypatch, capsys, model, error):
    """Failures reach the caller as a JSON error instead of a traceback."""
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: 10**6)

    result = _run_json(monkeypatch, capsys, "download", model)

    assert result["success"] is False
    assert result["error"] == error


def test_download_all_action(sandbox, online, monkeypatch, capsys):
    """download-all answers with the summary of every model."""
    _fake_download(monkeypatch, sandbox)
    # One entry per repository; turbo and distil-large are aliases.
    without_turbo = [
        "tiny", "base", "small", "medium", "large-v3", "distil-de", "distil-en",
    ]

    result = _run_json(monkeypatch, capsys, "download-all")

    assert result["success"] is True
    assert result["total"] == len(without_turbo)
    assert result["success_count"] == len(without_turbo)
    assert result["failed_count"] == 0
    assert [entry["model"] for entry in result["results"]] == without_turbo


def test_select_action_writes_selection(sandbox, monkeypatch, capsys):
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")

    result = _run_json(monkeypatch, capsys, "select", "small")

    assert result["success"] is True
    assert sandbox.SELECTED_MODEL_FILE.read_text() == "small"


def test_select_not_downloaded(sandbox, monkeypatch, capsys):
    result = _run_json(monkeypatch, capsys, "select", "small")

    assert result["error"] == "not_downloaded"
    assert not sandbox.SELECTED_MODEL_FILE.exists()


def test_clean_action_removes_cache(sandbox, monkeypatch, capsys):
    cache_dir = _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")

    result = _run_json(monkeypatch, capsys, "clean", "base")

    assert result["success"] is True
    assert result["message"] == "Cache fuer 'base' bereinigt."
    assert not cache_dir.exists()


def test_clean_action_without_cache(sandbox, monkeypatch, capsys):
    """Cleaning a model that has no cache is reported, not treated as an error."""
    result = _run_json(monkeypatch, capsys, "clean", "base")

    assert result["success"] is True
    assert result["message"] == "Kein Cache fuer 'base' vorhanden."
    assert not sandbox.HF_CACHE_DIR.exists()


@pytest.mark.parametrize("action", ["download", "select", "clean"])
def test_model_action_needs_model(monkeypatch, capsys, action):
    """A model action without a model fails instead of doing anything."""
    result = _run_json(monkeypatch, capsys, action)

    assert result["success"] is False
    assert result["error"] == "missing_model"


def test_unknown_action(monkeypatch, capsys):
    """An unknown action is rejected; the message names the valid ones."""
    result = _run_json(monkeypatch, capsys, "train")

    assert result["success"] is False
    assert result["error"] == "invalid_action"
    assert "train" in result["message"]
    for action in ("list", "status", "download", "download-all", "select", "clean"):
        assert action in result["message"]
