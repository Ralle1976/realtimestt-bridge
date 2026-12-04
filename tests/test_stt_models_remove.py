"""Behavior tests for remove_model in stt_models.py.

Removing a model deletes its HuggingFace cache directory and has to keep the
active model consistent: an active model that is removed is replaced.
"""

import shutil

import stt_models


def _store_model(hf_cache_dir, repo):
    """Create the cache layout of a downloaded model; return its directory."""
    cache_dir = hf_cache_dir / f"models--{repo.replace('/', '--')}"
    snapshot = cache_dir / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.bin").write_bytes(b"\0" * 8)
    return cache_dir


def test_remove_unknown_model():
    result = stt_models.remove_model("nope")

    assert result["success"] is False
    assert result["error"] == "invalid_model"
    assert "nope" in result["message"]


def test_remove_requires_download(sandbox):
    result = stt_models.remove_model("base")

    assert result["success"] is False
    assert result["error"] == "not_downloaded"
    assert not sandbox.SELECTED_MODEL_FILE.exists()


def test_remove_deletes_cache(sandbox):
    """The cache directory of the model is gone afterwards."""
    cache_dir = _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")

    result = stt_models.remove_model("base")

    assert result == {
        "success": True,
        "message": "Modell 'base' wurde entfernt.",
        "model": "base",
    }
    assert not cache_dir.exists()
    assert stt_models.is_model_downloaded("base") is False


def test_remove_keeps_other_models(sandbox):
    """Only the named model is removed; other downloads survive."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    small = _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")

    assert stt_models.remove_model("base")["success"] is True
    assert small.is_dir()
    assert stt_models.is_model_downloaded("small") is True


def test_remove_keeps_other_selection(sandbox):
    """Removing a model that is not active leaves the active choice alone."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    stt_models.set_selected_model("base")

    assert stt_models.remove_model("tiny")["success"] is True
    assert stt_models.get_selected_model() == "base"


def test_remove_active_picks_other(sandbox):
    """After removing the active model another downloaded one becomes active."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")
    stt_models.set_selected_model("base")

    assert stt_models.remove_model("base")["success"] is True
    assert stt_models.get_selected_model() == "small"
    assert stt_models.is_model_downloaded("small") is True


def test_remove_active_resets_to_tiny(sandbox):
    """With no other download left the default becomes active again."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    stt_models.set_selected_model("base")

    assert stt_models.remove_model("base")["success"] is True
    assert sandbox.SELECTED_MODEL_FILE.read_text() == "tiny"


def test_remove_active_default_without_file(sandbox):
    """The default model is active without a selection file.

    Removing it must not leave a selection that points at the removed model.
    """
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")

    assert stt_models.remove_model("tiny")["success"] is True
    assert stt_models.get_selected_model() == "tiny"


def test_remove_reports_failure(sandbox, monkeypatch):
    """When the directory cannot be deleted, the active choice is kept."""

    def refuse(_path):
        raise PermissionError("read-only file system")

    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    stt_models.set_selected_model("tiny")
    monkeypatch.setattr(shutil, "rmtree", refuse)

    result = stt_models.remove_model("tiny")

    assert result["success"] is False
    assert result["error"] == "remove_error"
    assert "read-only file system" in result["message"]
    assert stt_models.get_selected_model() == "tiny"
