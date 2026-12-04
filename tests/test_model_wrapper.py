"""Behavior of commands/stt-models.cjs, run against a sandboxed model cache.

The cache layout is the one faster-whisper writes:
models--<org>--<name>/snapshots/<revision>/model.bin
"""

import pytest
from wrapper_tools import requires_node

pytestmark = [pytest.mark.node, requires_node]

TURBO = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
DISTIL = "Systran/faster-distil-whisper-large-v3"
TINY = "Systran/faster-whisper-tiny"


def test_distil_de_can_be_selected(node):
    """distil-de was looked up under Systran, faster-whisper uses mobiuslabsgmbh."""
    node.cache_model(TURBO)

    result = node.run_json("stt-models.cjs", {"action": "select", "model": "distil-de"})

    assert result["success"] is True, result
    selected = node.home / ".config" / "claude-stt" / "selected_model"
    assert selected.read_text() == "distil-de"


def test_distil_de_can_be_removed(node):
    """remove distil-de answered success without deleting anything."""
    model_dir = node.cache_model(TURBO)

    result = node.run_json("stt-models.cjs", {"action": "remove", "model": "distil-de"})

    assert not model_dir.exists()
    assert result["success"] is True, result


def test_distil_en_download(node):
    """distil-en was downloaded from distil-whisper/distil-large-v3.

    That repository holds a transformers model without model.bin, so the
    download could not succeed.
    """
    node.use_fake_python("download")

    result = node.run_json("stt-models.cjs", {"action": "download", "model": "distil-en"})

    assert result["success"] is True, result
    model_file = node.model_dir(DISTIL) / "snapshots" / "rev" / "model.bin"
    assert model_file.exists()


def test_download_output_is_json(node):
    """Progress messages of a download ended up on stdout, around the JSON."""
    node.use_fake_python("download")

    result = node.run_json("stt-models.cjs", {"action": "download", "model": "tiny"})

    assert result["success"] is True, result


def test_broken_download_is_cleaned(node):
    """A failed download left a partial directory that passed as downloaded."""
    node.use_fake_python("download-broken")

    result = node.run_json("stt-models.cjs", {"action": "download", "model": "tiny"})
    status = node.run_json("stt-models.cjs", {"action": "status"})["models"]["tiny"]

    assert result["error"] == "download_failed"
    assert status["downloaded"] is False


def test_partial_cache_is_not_listed(node):
    """status reported a model as soon as its cache directory existed."""
    node.cache_model(TURBO, complete=False)

    result = node.run_json("stt-models.cjs", {"action": "status"})

    assert result["models"]["distil-de"]["downloaded"] is False


def test_hf_home_is_the_root(node, sandbox):
    """HF_HOME was taken as the cache directory itself instead of its hub/ folder."""
    hf_home = sandbox.root / "hf-home"
    node.cache_model(TINY, hub=hf_home / "hub")

    result = node.run_json("stt-models.cjs", {"action": "status"}, HF_HOME=str(hf_home))

    assert result["models"]["tiny"]["downloaded"] is True


def test_hub_cache_wins_over_hf_home(node, sandbox):
    node.cache_model(TINY, hub=sandbox.root / "elsewhere")

    result = node.run_json(
        "stt-models.cjs",
        {"action": "status"},
        HF_HOME=str(sandbox.root / "hf-home"),
        HF_HUB_CACHE=str(sandbox.root / "elsewhere"),
    )

    assert result["models"]["tiny"]["downloaded"] is True


def test_default_status(node):
    result = node.run_json("stt-models.cjs", {"action": "status"})

    assert result["selectedModel"] == "tiny"
    assert result["downloadedModels"] == 0
    assert set(result["models"]) == {
        "tiny", "base", "small", "medium", "large-v3", "distil-de", "distil-en", "distil-large"
    }


def test_unknown_action(node):
    result = node.run_json("stt-models.cjs", {"action": "explode"})

    assert result["error"] == "invalid_action"


def test_model_required(node):
    result = node.run_json("stt-models.cjs", {"action": "select"})

    assert result["error"] == "missing_model"


def test_unknown_model(node):
    result = node.run_json("stt-models.cjs", {"action": "select", "model": "gpt"})

    assert result["error"] == "invalid_model"


def test_select_needs_download(node):
    result = node.run_json("stt-models.cjs", {"action": "select", "model": "tiny"})

    assert result["error"] == "not_downloaded"


def test_stt_shows_the_model_list(node):
    proc = node.run("stt.cjs")

    assert proc.returncode == 0, proc.stderr
    assert "STT-MODELLE" in proc.stdout.decode()
