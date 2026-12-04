"""Behavior tests for the model manager functions in stt_models.py.

A model counts as downloaded for stt_models when its HuggingFace cache
directory holds a snapshot directory with the model weights (model*.bin); the
helpers write the layout faster-whisper leaves behind. faster-whisper is never imported for
real: a test installs a fake, otherwise it counts as not installed.
Removing models is covered in test_stt_models_remove.py.
"""

import sys
from types import SimpleNamespace

import pytest

import stt_models

MODEL_KEYS = [
    "tiny", "base", "small", "medium", "large-v3", "distil-de", "distil-en",
    "distil-large", "turbo",
]


@pytest.fixture(autouse=True)
def _no_real_faster_whisper(monkeypatch):
    """Keep the real faster-whisper out; a test installs its own fake or none."""
    monkeypatch.setitem(sys.modules, "faster_whisper", None)


def _cache_dir(hf_cache_dir, repo):
    """Return the HuggingFace cache directory of a repository (not created)."""
    return hf_cache_dir / f"models--{repo.replace('/', '--')}"


def _store_model(hf_cache_dir, repo, filename="model.bin"):
    """Write one file into the repository's snapshot; return the cache directory."""
    cache_dir = _cache_dir(hf_cache_dir, repo)
    snapshot = cache_dir / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / filename).write_bytes(b"\0" * 8)
    return cache_dir


def _fake_faster_whisper(monkeypatch, on_load):
    """Replace faster_whisper.WhisperModel; return the list of load calls."""
    calls = []

    class FakeWhisperModel:
        def __init__(self, hf_id, device, compute_type):
            calls.append((hf_id, device, compute_type))
            on_load(hf_id)

    fake_module = SimpleNamespace(WhisperModel=FakeWhisperModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_module)
    return calls


def _fake_download(monkeypatch, sandbox):
    """Fake WhisperModel that stores every requested repository in the cache."""

    def download(hf_id):
        _store_model(sandbox.HF_CACHE_DIR, hf_id)

    return _fake_faster_whisper(monkeypatch, download)


def _must_not_load(hf_id):
    pytest.fail(f"faster-whisper must not load {hf_id}")


def test_default_selection_is_tiny(sandbox):
    """Without a persisted choice the smallest model is the active one."""
    assert not sandbox.SELECTED_MODEL_FILE.exists()

    assert stt_models.get_selected_model() == "tiny"


def test_selection_read_back_stripped(sandbox):
    """A trailing newline in the file must not leak into the model name."""
    sandbox.CONFIG_DIR.mkdir(parents=True)
    sandbox.SELECTED_MODEL_FILE.write_text("base\n\n")

    assert stt_models.get_selected_model() == "base"


def test_set_selection_persists_choice(sandbox):
    """The choice is written to the config dir, downloaded or not, and replaces the old one."""
    assert stt_models.set_selected_model("base") is True
    assert stt_models.set_selected_model("large-v3") is True

    assert sandbox.SELECTED_MODEL_FILE.read_text() == "large-v3"
    assert stt_models.get_selected_model() == "large-v3"


def test_set_selection_rejects_unknown(sandbox):
    """An unknown name is refused and the previous choice stays untouched."""
    assert stt_models.set_selected_model("base") is True

    assert stt_models.set_selected_model("nope") is False
    assert stt_models.get_selected_model() == "base"


def test_not_downloaded_unknown_model():
    assert stt_models.is_model_downloaded("nope") is False


def test_not_downloaded_on_fresh_home(sandbox):
    assert not sandbox.HF_CACHE_DIR.exists()

    assert stt_models.is_model_downloaded("base") is False


def test_not_downloaded_without_snapshot(sandbox):
    """A directory that holds no snapshot is a download that never finished."""
    (_cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base") / "blobs").mkdir(parents=True)

    assert stt_models.is_model_downloaded("base") is False


def test_not_downloaded_empty_snapshot(sandbox):
    snapshot = _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base") / "snapshots" / "rev"
    snapshot.mkdir(parents=True)

    assert stt_models.is_model_downloaded("base") is False


def test_downloaded_file_in_snapshot(sandbox):
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")

    assert stt_models.is_model_downloaded("base") is True


def test_status_covers_every_model(sandbox):
    """The status names every catalog model with the same set of fields."""
    status = stt_models.get_all_model_status()

    assert list(status) == MODEL_KEYS
    assert set(status["tiny"]) == {
        "downloaded",
        "selected",
        "size",
        "speed",
        "quality",
        "description",
        "recommended",
        "language",
    }
    assert [name for name, info in status.items() if info["selected"]] == ["tiny"]
    assert not any(info["downloaded"] for info in status.values())


def test_status_marks_active_model(sandbox):
    """Downloaded and active are reported separately for each model."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    stt_models.set_selected_model("base")

    status = stt_models.get_all_model_status()

    assert status["base"]["downloaded"] is True
    assert status["base"]["selected"] is True
    assert status["base"]["size"] == "142 MB"
    assert status["tiny"]["selected"] is False
    assert status["tiny"]["downloaded"] is False


def test_status_flags_recommendation(sandbox):
    """The default model is the recommendation; languages are listed.

    distil-de was recommended before, although it is the multilingual
    large-v3-turbo: 1.6 GB download and ~16 s per 10 s of audio on a CPU
    while the default of every entry point is tiny.
    """
    status = stt_models.get_all_model_status()

    assert [name for name, info in status.items() if info["recommended"]] == ["tiny"]
    assert status["distil-de"]["language"] == "de"
    assert status["distil-en"]["language"] == "en"
    assert status["tiny"]["language"] is None


def test_download_unknown_model():
    """The error names the rejected model and lists what is available."""
    result = stt_models.download_model("nope")

    assert result["success"] is False
    assert result["error"] == "invalid_model"
    assert "nope" in result["message"]
    assert all(model in result["message"] for model in MODEL_KEYS)


def test_download_skips_cached_model(sandbox, monkeypatch):
    """A cached model is not loaded again."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    calls = _fake_faster_whisper(monkeypatch, _must_not_load)

    result = stt_models.download_model("tiny")

    assert result == {
        "success": True,
        "message": "Modell 'tiny' ist bereits heruntergeladen.",
        "already_exists": True,
    }
    assert calls == []


@pytest.mark.parametrize("model", MODEL_KEYS)
def test_download_makes_model_usable(sandbox, monkeypatch, model):
    """Whatever repository is loaded, the model is then found and selectable.

    download_model, is_model_downloaded and select_model must agree on the
    cache location, otherwise a successful download is answered with
    "nicht heruntergeladen" right afterwards.
    """
    calls = _fake_download(monkeypatch, sandbox)

    result = stt_models.download_model(model)

    assert result["success"] is True, result
    assert result["model"] == model
    assert calls == [(stt_models.MODELS[model]["hf_id"], "cpu", "int8")]
    assert stt_models.is_model_downloaded(model) is True
    assert stt_models.select_model(model)["success"] is True


def test_download_needs_faster_whisper(sandbox):
    """Without faster-whisper the result is an error dict, not a traceback."""
    result = stt_models.download_model("base")

    assert result["success"] is False
    assert result["error"] == "missing_dependency"
    assert "pip install faster-whisper" in result["message"]
    assert not sandbox.HF_CACHE_DIR.exists()


def test_download_reports_load_failure(sandbox, monkeypatch):
    """A failing load is reported together with its original error text."""

    def crash(_hf_id):
        raise RuntimeError("disk full")

    _fake_faster_whisper(monkeypatch, crash)

    result = stt_models.download_model("base")

    assert result == {
        "success": False,
        "error": "download_error",
        "message": "Download fehlgeschlagen: disk full",
    }


def test_select_unknown_model():
    result = stt_models.select_model("nope")

    assert result["success"] is False
    assert result["error"] == "invalid_model"
    assert all(model in result["message"] for model in MODEL_KEYS)


def test_select_requires_download(sandbox):
    """Selecting a missing model fails and points at the download command."""
    result = stt_models.select_model("base")

    assert result["success"] is False
    assert result["error"] == "not_downloaded"
    assert "action='download', model='base'" in result["message"]
    assert not sandbox.SELECTED_MODEL_FILE.exists()


def test_select_downloaded_model(sandbox):
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")

    result = stt_models.select_model("tiny")

    assert result["success"] is True
    assert result["model"] == "tiny"
    assert result["info"]["hf_id"] == "Systran/faster-whisper-tiny"
    assert sandbox.SELECTED_MODEL_FILE.read_text() == "tiny"
