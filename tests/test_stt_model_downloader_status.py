"""Behavior tests for the reported state in stt_model_downloader.py.

Covers the persisted selection, the status and the human-readable list, and
the environment checks they are built on: internet reachability and free
space. The sandbox blocks the network, so "offline" is the default.
"""

import shutil
import socket
from pathlib import Path
from types import SimpleNamespace

import stt_model_downloader

MODEL_KEYS = [
    "tiny", "base", "small", "medium", "large-v3", "distil-de", "distil-en",
    "distil-large", "turbo",
]


class _FakeSocket:
    """Stand-in for an open socket; records that the context was left again."""

    def __init__(self):
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_exc_info):
        self.closed = True
        return False


def _store_model(hf_cache_dir, repo):
    """Create the cache layout of a downloaded model; return its directory."""
    cache_dir = hf_cache_dir / f"models--{repo.replace('/', '--')}"
    snapshot = cache_dir / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.bin").write_bytes(b"\0" * 8)
    return cache_dir


def _row(text, model):
    """Return the table row of a model in a printed model list."""
    return next(line for line in text.splitlines() if line.startswith(model))


def test_internet_check_offline():
    """A connection that cannot be opened means offline."""
    assert stt_model_downloader.check_internet_connection() is False


def test_internet_check_connects_to_hf(monkeypatch):
    """The check tries to reach the model host with the timeout it was given."""
    attempts = []
    sockets = []

    def connect(address, timeout):
        attempts.append((address, timeout))
        opened = _FakeSocket()
        sockets.append(opened)
        return opened

    monkeypatch.setattr(socket, "create_connection", connect)

    assert stt_model_downloader.check_internet_connection(timeout=3) is True
    assert attempts == [(("huggingface.co", 443), 3)]
    assert sockets[0].closed is True


def test_internet_check_survives_timeout(monkeypatch):
    """A socket timeout means offline instead of an unhandled exception."""
    def connect(_address, timeout):
        raise socket.timeout("timed out")

    monkeypatch.setattr(socket, "create_connection", connect)

    assert stt_model_downloader.check_internet_connection(timeout=1) is False


def test_free_space_reported_in_mb(monkeypatch):
    """The value is the free space of the cache filesystem in MB.

    The cache directory may not exist yet, so the closest existing parent is
    measured; os.statvfs is not available on Windows, shutil.disk_usage is.
    """
    measured = []

    def disk_usage(path):
        measured.append(Path(path))
        return SimpleNamespace(total=10 * 1024**3, used=7 * 1024**3, free=3 * 1024**3)

    monkeypatch.setattr(shutil, "disk_usage", disk_usage)

    assert stt_model_downloader.get_free_disk_space_mb() == 3072
    (directory,) = measured
    assert directory.is_dir()
    assert directory in Path(stt_model_downloader.HF_CACHE_DIR).parents


def test_default_selection_is_tiny(sandbox):
    """Without a persisted choice the smallest model is the active one."""
    assert not sandbox.SELECTED_MODEL_FILE.exists()

    assert stt_model_downloader.get_selected_model() == "tiny"


def test_selection_read_back_stripped(sandbox):
    """A trailing newline in the file must not leak into the model name."""
    sandbox.CONFIG_DIR.mkdir(parents=True)
    sandbox.SELECTED_MODEL_FILE.write_text("base\n\n")

    assert stt_model_downloader.get_selected_model() == "base"


def test_set_selection_rejects_unknown(sandbox):
    assert stt_model_downloader.set_selected_model("nope") is False
    assert not sandbox.SELECTED_MODEL_FILE.exists()


def test_set_selection_requires_download(sandbox):
    """Only a complete model can become the active one.

    Unlike the setter in stt_models.py this one checks the cache first, so
    nothing can be activated that would fail on the next start.
    """
    assert stt_model_downloader.set_selected_model("base") is False
    assert not sandbox.SELECTED_MODEL_FILE.exists()
    assert not sandbox.CONFIG_DIR.exists()


def test_set_selection_persists_choice(sandbox):
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")

    assert stt_model_downloader.set_selected_model("base") is True
    assert sandbox.SELECTED_MODEL_FILE.read_text() == "base"
    assert stt_model_downloader.get_selected_model() == "base"


def test_status_on_fresh_install(sandbox, monkeypatch):
    """Nothing is downloaded, the default is active, and the machine is offline."""
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: 512)

    status = stt_model_downloader.get_status()

    assert status["success"] is True
    assert status["selected_model"] == "tiny"
    assert status["internet_available"] is False
    assert status["free_space_mb"] == 512
    assert list(status["models"]) == MODEL_KEYS
    assert set(status["models"]["tiny"]) == {
        "downloaded",
        "selected",
        "size_mb",
        "description",
        "recommended",
    }
    assert [model for model, info in status["models"].items() if info["selected"]] == ["tiny"]
    assert not any(info["downloaded"] for info in status["models"].values())


def test_status_reflects_cache_and_selection(sandbox, monkeypatch):
    """Download, active model and internet state are reported per model."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")
    assert stt_model_downloader.set_selected_model("small") is True
    monkeypatch.setattr(stt_model_downloader, "check_internet_connection", lambda timeout=5: True)

    status = stt_model_downloader.get_status()

    assert status["internet_available"] is True
    assert status["selected_model"] == "small"
    assert status["models"]["small"] == {
        "downloaded": True,
        "selected": True,
        "size_mb": 466,
        "description": "Bessere Qualitat, langsamer",
        "recommended": False,
    }
    assert status["models"]["tiny"]["selected"] is False
    assert [model for model, info in status["models"].items() if info["recommended"]] == [
        "tiny"
    ]


def test_select_unknown_model():
    result = stt_model_downloader.select_model("nope")

    assert result["success"] is False
    assert result["error"] == "invalid_model"
    assert "nope" in result["message"]


def test_select_requires_download(sandbox):
    """Selecting a missing model fails and leaves the selection untouched."""
    result = stt_model_downloader.select_model("base")

    assert result["success"] is False
    assert result["error"] == "not_downloaded"
    assert not sandbox.SELECTED_MODEL_FILE.exists()


def test_select_downloaded_model(sandbox):
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")

    result = stt_model_downloader.select_model("small")

    assert result["success"] is True
    assert result["model"] == "small"
    assert sandbox.SELECTED_MODEL_FILE.read_text() == "small"


def test_list_marks_every_model(sandbox, capsys):
    """On a fresh install no model is downloaded and the machine is offline."""
    stt_model_downloader.list_models()

    text = capsys.readouterr().out
    assert "Internet: NICHT VERFUEGBAR" in text
    assert "Ausgewaehlt: tiny" in text
    assert " MB frei" in text
    assert all("[-]" in _row(text, model) for model in MODEL_KEYS)
    assert _row(text, "tiny").endswith("*"), "recommended model is marked"
    assert not _row(text, "distil-de").endswith("*")


def test_list_marks_active_model(sandbox, monkeypatch, capsys):
    """Rows tell apart active, downloaded and missing models."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")
    assert stt_model_downloader.set_selected_model("base") is True
    monkeypatch.setattr(stt_model_downloader, "check_internet_connection", lambda timeout=5: True)

    stt_model_downloader.list_models()

    text = capsys.readouterr().out
    assert "Internet: Verfuegbar" in text
    assert "Ausgewaehlt: base" in text
    assert "[AKTIV]" in _row(text, "base")
    assert "[OK]" in _row(text, "small")
    assert "[-]" in _row(text, "tiny")
