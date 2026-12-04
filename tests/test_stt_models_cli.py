"""Behavior tests for the command line of stt_models.py.

The command is a JSON object, passed as the first argument or - when there is
no argument and stdin is not a terminal - read from stdin. Every action except
"list" answers with one JSON document on stdout; progress text goes to stderr.
"""

import io
import json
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


def _store_model(hf_cache_dir, repo):
    """Create the cache layout of a downloaded model; return its directory."""
    cache_dir = hf_cache_dir / f"models--{repo.replace('/', '--')}"
    snapshot = cache_dir / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.bin").write_bytes(b"\0" * 8)
    return cache_dir


def _fake_download(monkeypatch, sandbox):
    """Fake WhisperModel that stores the model in the cache like a download."""

    def download(hf_id):
        _store_model(sandbox.HF_CACHE_DIR, hf_id)

    fake_module = SimpleNamespace(
        WhisperModel=lambda hf_id, device, compute_type: download(hf_id)
    )
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_module)


def _run(monkeypatch, *args, stdin=""):
    """Call main() with the given arguments and a non-tty stdin holding `stdin`."""
    monkeypatch.setattr(sys, "argv", ["stt_models.py", *args])
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    stt_models.main()


def _output(capsys):
    """Return what main() printed to stdout and stderr."""
    captured = capsys.readouterr()
    return captured.out, captured.err


def _json(capsys):
    """Parse the JSON document main() printed; return it together with stderr."""
    out, err = _output(capsys)
    return json.loads(out), err


def _row(text, model):
    """Return the table row of a model in a formatted model list."""
    return next(line for line in text.splitlines() if line.startswith((model, f"*{model}")))


def test_list_marks_every_model(sandbox):
    """On a fresh install every model is listed as not downloaded."""
    text = stt_models.format_model_list()

    assert "STT-MODELLE - Speech-to-Text Model Manager" in text.splitlines()
    assert all("[-]" in _row(text, model) for model in MODEL_KEYS)
    assert _row(text, "tiny").startswith("*tiny"), "recommended model is marked"
    assert _row(text, "distil-de").startswith("distil-de")


def test_list_marks_active_model(sandbox):
    """Rows tell apart active, downloaded and missing models."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    stt_models.set_selected_model("tiny")

    text = stt_models.format_model_list()

    assert "[AKTIV]" in _row(text, "tiny")
    assert "[OK]" in _row(text, "base")
    assert "[-]" in _row(text, "small")


def test_list_truncates_descriptions(sandbox):
    """Long descriptions are cut so that the table fits a narrow terminal."""
    row = _row(stt_models.format_model_list(), "base")

    assert "Gute Balance aus Geschwindigke..." in row
    assert "und Qualitat" not in row


def test_list_action_prints_table(monkeypatch, capsys):
    """list is the human-readable view, not JSON."""
    _run(monkeypatch, '{"action": "list"}')

    out, _ = _output(capsys)
    assert "STT-MODELLE" in out
    assert not out.lstrip().startswith("{")


def test_status_action_prints_json(monkeypatch, capsys, sandbox):
    """status is the machine-readable view: one JSON document with every model."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    stt_models.set_selected_model("base")

    _run(monkeypatch, '{"action": "status"}')

    status, _ = _json(capsys)
    assert status["success"] is True
    assert status["selected_model"] == "base"
    assert list(status["models"]) == MODEL_KEYS
    assert status["models"]["base"]["downloaded"] is True


def test_download_action_prints_json(monkeypatch, capsys, sandbox):
    """Progress goes to stderr; stdout stays one parseable JSON document."""
    _fake_download(monkeypatch, sandbox)

    _run(monkeypatch, '{"action": "download", "model": "tiny"}')

    result, err = _json(capsys)
    assert result["success"] is True
    assert result["model"] == "tiny"
    assert "Lade Modell 'tiny'" in err
    assert (sandbox.HF_CACHE_DIR / "models--Systran--faster-whisper-tiny" / "snapshots").is_dir()


def test_download_unknown_model(monkeypatch, capsys):
    _run(monkeypatch, '{"action": "download", "model": "nope"}')

    result, _ = _json(capsys)
    assert result["error"] == "invalid_model"


def test_download_without_faster_whisper(monkeypatch, capsys):
    """A missing faster-whisper answers with JSON; the command does not crash."""
    _run(monkeypatch, '{"action": "download", "model": "tiny"}')

    result, _ = _json(capsys)
    assert result["success"] is False
    assert result["error"] == "missing_dependency"


@pytest.mark.parametrize("action", ["download", "select", "remove"])
def test_model_action_needs_model(monkeypatch, capsys, action):
    """A model action without a model fails and shows the correct call."""
    _run(monkeypatch, json.dumps({"action": action}))

    result, _ = _json(capsys)

    assert result["success"] is False
    assert result["error"] == "missing_model"
    assert f'"action": "{action}", "model": "<name>"' in result["message"]


def test_select_action_writes_selection(monkeypatch, capsys, sandbox):
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")

    _run(monkeypatch, '{"action": "select", "model": "small"}')

    result, _ = _json(capsys)
    assert result["success"] is True
    assert sandbox.SELECTED_MODEL_FILE.read_text() == "small"


def test_select_not_downloaded(monkeypatch, capsys, sandbox):
    _run(monkeypatch, '{"action": "select", "model": "small"}')

    result, _ = _json(capsys)
    assert result["error"] == "not_downloaded"
    assert not sandbox.SELECTED_MODEL_FILE.exists()


def test_remove_action_deletes_cache(monkeypatch, capsys, sandbox):
    cache_dir = _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")

    _run(monkeypatch, '{"action": "remove", "model": "base"}')

    result, _ = _json(capsys)
    assert result["success"] is True
    assert not cache_dir.exists()


def test_unknown_action(monkeypatch, capsys):
    """An unknown action is rejected; the message names the valid ones."""
    _run(monkeypatch, '{"action": "train"}')

    result, _ = _json(capsys)

    assert result["success"] is False
    assert result["error"] == "invalid_action"
    assert "train" in result["message"]
    for action in ("list", "status", "download", "select", "remove"):
        assert action in result["message"]


@pytest.mark.parametrize("argument", ["{action: list}", "not json", ""])
def test_invalid_json_argument_lists(monkeypatch, capsys, argument):
    """An unparsable argument falls back to the list instead of crashing."""
    _run(monkeypatch, argument)

    out, _ = _output(capsys)
    assert "STT-MODELLE" in out


def test_json_from_stdin(monkeypatch, capsys, sandbox):
    """Without an argument the command is read from a piped stdin."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")

    _run(monkeypatch, stdin='{"action": "select", "model": "small"}')

    result, _ = _json(capsys)
    assert result["success"] is True
    assert sandbox.SELECTED_MODEL_FILE.read_text() == "small"


@pytest.mark.parametrize("stdin", ["", "action=status", "{broken"])
def test_unusable_stdin_lists_models(monkeypatch, capsys, stdin):
    """Empty or unparsable stdin falls back to the list."""
    _run(monkeypatch, stdin=stdin)

    out, _ = _output(capsys)
    assert "STT-MODELLE" in out


def test_tty_stdin_is_not_read(monkeypatch, capsys):
    """An interactive terminal is not read; the list is shown at once.

    Reading a terminal would block the command until the user types
    end-of-file.
    """

    def read_terminal():
        pytest.fail("a terminal stdin must not be read")

    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True, read=read_terminal))
    monkeypatch.setattr(sys, "argv", ["stt_models.py"])

    stt_models.main()

    assert "STT-MODELLE" in capsys.readouterr().out


def test_argument_wins_over_stdin(monkeypatch, capsys):
    """With an argument, stdin is ignored even when it holds another command."""
    _run(monkeypatch, '{"action": "status"}', stdin='{"action": "train"}')

    result, _ = _json(capsys)
    assert result["success"] is True
    assert "models" in result


def test_missing_action_defaults_to_list(monkeypatch, capsys):
    """Without an action the list is printed."""
    _run(monkeypatch, '{"model": "tiny"}')

    out, _ = _output(capsys)
    assert "STT-MODELLE" in out
