"""Regressions in the model managers found by the test review of 2026-12-02.

The three scripts share one cache but keep two catalogs: stt_models.py on the
one side, stt_model_cache.py and stt_model_downloader.py on the other. These
tests pin down that both sides resolve a model key to the same repository and
that the command line answers unusable input with its JSON errors.
"""

import io
import json
import sys

import pytest

import stt_model_cache
import stt_model_downloader
import stt_models

SHARED_KEYS = ["tiny", "base", "small", "medium", "large-v3", "distil-de", "distil-en"]
DISTIL_REPO = "Systran/faster-distil-whisper-large-v3"


@pytest.fixture(autouse=True)
def _no_real_faster_whisper(monkeypatch):
    """Keep the real faster-whisper out; no test here loads a model."""
    monkeypatch.setitem(sys.modules, "faster_whisper", None)


def _store_model(hf_cache_dir, repo, filename="model.bin"):
    """Create the cache layout of a download; return its directory."""
    cache_dir = hf_cache_dir / f"models--{repo.replace('/', '--')}"
    snapshot = cache_dir / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / filename).write_bytes(b"\0" * 8)
    return cache_dir


def _run_models_json(monkeypatch, capsys, *args, stdin=""):
    """Call stt_models.main() with the given arguments; return the JSON it prints."""
    monkeypatch.setattr(sys, "argv", ["stt_models.py", *args])
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    stt_models.main()
    return json.loads(capsys.readouterr().out)


def _run_downloader_json(monkeypatch, capsys, *args):
    """Call stt_model_downloader.main() with the given arguments; return its JSON."""
    monkeypatch.setattr(sys, "argv", ["stt_model_downloader.py", *args])
    stt_model_downloader.main()
    return json.loads(capsys.readouterr().out)


def test_partial_snapshot_is_not_downloaded(sandbox):
    """A snapshot without weights is an interrupted download, not a model.

    select_model and the status would otherwise offer a model that
    faster-whisper cannot load.
    """
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base", filename="config.json")

    assert stt_models.is_model_downloaded("base") is False
    assert stt_models.select_model("base")["error"] == "not_downloaded"
    assert stt_models.get_all_model_status()["base"]["downloaded"] is False


@pytest.mark.parametrize("argument", ["[]", '"list"', "null", "42"])
def test_non_object_json_lists_models(monkeypatch, capsys, argument):
    """Valid JSON that is not an object cannot carry an action: show the list."""
    monkeypatch.setattr(sys, "argv", ["stt_models.py", argument])

    stt_models.main()

    assert "STT-MODELLE" in capsys.readouterr().out


@pytest.mark.parametrize("action", ["download", "select", "remove"])
def test_non_string_model_is_missing_model(monkeypatch, capsys, action):
    """A model that is not a string names nothing: the same answer as no model."""
    result = _run_models_json(
        monkeypatch, capsys, json.dumps({"action": action, "model": ["tiny"]})
    )

    assert result["success"] is False
    assert result["error"] == "missing_model"


@pytest.mark.parametrize("key", SHARED_KEYS)
def test_catalogs_resolve_same_repository(sandbox, key):
    """A model downloaded by stt_models is found by the downloader and the cache.

    stt_models.download_model stores the repository of its own catalog. The
    other two scripts look the key up in theirs, so both have to name the same
    repository for every key they share.
    """
    cache_dir = _store_model(sandbox.HF_CACHE_DIR, stt_models.MODELS[key]["hf_id"])

    assert stt_model_cache.get_model_cache_dir(key) == cache_dir
    assert stt_model_downloader.is_model_downloaded(key) is True


def test_remove_resets_shared_selection(sandbox):
    """distil-en and distil-large share one directory: removing one empties the other."""
    _store_model(sandbox.HF_CACHE_DIR, DISTIL_REPO)
    stt_models.set_selected_model("distil-large")

    assert stt_models.remove_model("distil-en")["success"] is True

    assert stt_models.is_model_downloaded("distil-large") is False
    assert stt_models.get_selected_model() == "tiny"


def test_remove_keeps_unrelated_selection(sandbox):
    """The selection is only reset when the active model shares the removed directory."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")
    stt_models.set_selected_model("base")

    assert stt_models.remove_model("small")["success"] is True

    assert stt_models.get_selected_model() == "base"


def test_clean_unknown_model_is_invalid(monkeypatch, capsys):
    """clean with an unknown key is refused, not reported as 'no cache'."""
    result = _run_downloader_json(monkeypatch, capsys, "clean", "nope")

    assert result["success"] is False
    assert result["error"] == "invalid_model"
    assert "nope" in result["message"]
