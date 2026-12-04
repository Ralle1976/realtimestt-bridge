"""The model lists must agree with each other and with the measurements.

Four places name the models and what they cost a user: the plugin manifest,
the Node command, the catalog and the documentation. Before this test they
drifted: `tiny` was listed with 39 MB while the file is 75 MB, `distil-de`
was announced with 0.5-1 s while the measured time is ~16 s, and the
recommendation pointed at the 1.6 GB model while every entry point defaulted
to `tiny`. A buyer sees these numbers before the first purchase; a wrong one
is a refund waiting to happen.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import stt_model_catalog

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_MANIFEST = REPO_ROOT / ".claude-plugin" / "plugin.json"

# Aliases that share a repository with another entry: a list may show them
# once, so the manifest is allowed to leave them out.
ALIASES = {"turbo", "distil-large"}


def _manifest():
    return json.loads(PLUGIN_MANIFEST.read_text(encoding="utf-8"))


def test_plugin_manifest_matches_the_catalog():
    """Every model the manifest offers carries the size and speed of the catalog."""
    available = {entry["id"]: entry for entry in _manifest()["models"]["available"]}

    for name, entry in available.items():
        assert name in stt_model_catalog.MODELS, f"{name} is not in the catalog"
        info = stt_model_catalog.MODELS[name]
        assert entry["size"] == info["size"], name
        assert entry["speed"] == info["speed"], name

    # Nothing but aliases may be missing from the manifest.
    assert set(stt_model_catalog.MODELS) - set(available) == ALIASES


def test_recommendation_is_the_default_model():
    """One recommended model, and it is the one every entry point defaults to."""
    recommended = [
        name for name, info in stt_model_catalog.MODELS.items() if info.get("recommended")
    ]

    assert recommended == ["tiny"]
    assert _manifest()["models"]["recommended"] == recommended[0]
    assert stt_model_catalog.DEFAULT_MODEL == recommended[0]


def test_distil_de_is_not_announced_as_a_fast_german_model():
    """The measured value is ~16 s per 10 s of audio on a CPU, not 0.5-1 s.

    The key is historical: it points at the multilingual large-v3-turbo.
    """
    info = stt_model_catalog.MODELS["distil-de"]

    assert info["hf_id"] == "large-v3-turbo"
    assert info["speed"] == "~16s (CPU)"
    assert "0.5-1s" not in info["speed"]
    assert "BEST for German" not in info["description"]
    assert "nur Deutsch" not in info["description"].lower()


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_node_catalog_matches_the_python_catalog():
    """The Node command and stt_model_catalog.py must tell the same numbers."""
    script = (
        "const m = require(process.argv[1]);"
        "process.stdout.write(JSON.stringify(m.MODELS));"
    )
    proc = subprocess.run(
        ["node", "-e", script, str(REPO_ROOT / "commands" / "stt-models.cjs")],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    node_models = json.loads(proc.stdout)

    assert set(node_models) == set(stt_model_catalog.MODELS) - {"turbo"}

    for name, entry in node_models.items():
        info = stt_model_catalog.MODELS[name]
        assert entry["size"] == info["size"], name
        assert entry["speed"] == info["speed"], name
        assert bool(entry.get("recommended")) is bool(info.get("recommended")), name
