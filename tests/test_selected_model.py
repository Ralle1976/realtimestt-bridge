"""The model selected with /stt-models, and what happens when it is missing.

/stt-models wrote a selection file that no transcribing script read: every
entry point carried its own hardcoded default. A model that was not in the
cache was downloaded inside the call, after the recording, and the wrapper
killed the process after three minutes without a word.
"""

import json
import sys
import types

import pytest

import stt_common
import stt_fast_local
import stt_hotkey_daemon
import stt_model_cache
import stt_model_downloader
import stt_models


def _store_model(cache_dir, repo):
    """Lay out a HuggingFace cache entry with the weights, as a download leaves it."""
    snapshot = cache_dir / f"models--{repo.replace('/', '--')}" / "snapshots" / "rev"
    snapshot.mkdir(parents=True, exist_ok=True)
    (snapshot / "model.bin").write_bytes(b"weights")


def _select(sandbox, model):
    """Write the selection the way /stt-models does."""
    path = sandbox.home / ".config" / "claude-stt" / "selected_model"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(model, encoding="utf-8")
    return path


def _dependencies_present(monkeypatch):
    """Make check_dependencies pass with importable package stubs."""
    pyaudio = types.ModuleType("pyaudio")
    pyaudio.paInt16 = 8
    monkeypatch.setitem(sys.modules, "pyaudio", pyaudio)
    whisper = types.ModuleType("faster_whisper")
    whisper.WhisperModel = object
    monkeypatch.setitem(sys.modules, "faster_whisper", whisper)


def _stub_recorder(monkeypatch):
    """Replace record_audio; returns the list of calls."""
    calls = []

    def record_audio(**kwargs):
        calls.append(kwargs)
        return b"RIFF" + b"\0" * 2000

    monkeypatch.setattr(stt_fast_local, "record_audio", record_audio)
    return calls


def _stub_transcriber(monkeypatch):
    """Replace transcribe_local; returns the list of (audio, language, model)."""
    calls = []

    def transcribe_local(audio_data, language=None, model_size="tiny"):
        calls.append((audio_data, language, model_size))
        return {"success": True, "transcript": "Hallo Welt", "model": model_size}

    monkeypatch.setattr(stt_fast_local, "transcribe_local", transcribe_local)
    return calls


# --- the reader ------------------------------------------------------------


def test_no_selection_file_is_no_selection(sandbox):
    assert stt_model_cache.read_selected_model(stt_model_cache.MODELS) is None


def test_selection_is_read(sandbox):
    _select(sandbox, "small")

    assert stt_model_cache.read_selected_model(stt_model_cache.MODELS) == "small"


def test_surrounding_whitespace_is_ignored(sandbox):
    _select(sandbox, "small\n")

    assert stt_model_cache.read_selected_model(stt_model_cache.MODELS) == "small"


def test_unknown_name_is_no_selection(sandbox):
    """The file is user input: a name outside the catalog never reaches a model."""
    _select(sandbox, "../../etc/passwd")

    assert stt_model_cache.read_selected_model(stt_model_cache.MODELS) is None


def test_symlinked_selection_is_no_selection(sandbox, tmp_path):
    """A symlink could point the model choice at a file someone else writes."""
    outside = tmp_path / "outside"
    outside.write_text("small", encoding="utf-8")
    config = sandbox.home / ".config" / "claude-stt"
    config.mkdir(parents=True)
    try:
        (config / "selected_model").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are not available here")

    assert stt_model_cache.read_selected_model(stt_model_cache.MODELS) is None


def test_config_dir_override(sandbox, monkeypatch, tmp_path):
    """STT_CONFIG_DIR moves the selection, as the writers already honour it."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "selected_model").write_text("base", encoding="utf-8")
    monkeypatch.setenv("STT_CONFIG_DIR", str(elsewhere))

    assert stt_model_cache.read_selected_model(stt_model_cache.MODELS) == "base"


def test_reader_agrees_with_the_manager(sandbox):
    """What stt_models writes, the reader of the transcription path sees."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")

    assert stt_models.set_selected_model("small") is True

    assert stt_model_cache.read_selected_model(stt_model_cache.MODELS) == "small"


def test_reader_agrees_with_the_downloader(sandbox):
    """Same contract for the second writer of the selection."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")

    assert stt_model_downloader.set_selected_model("small") is True

    assert stt_model_cache.read_selected_model(stt_model_cache.MODELS) == "small"


# --- the resolution --------------------------------------------------------


def test_explicit_model_wins_over_the_selection(sandbox, monkeypatch):
    _select(sandbox, "small")
    monkeypatch.setenv("STT_MODEL", "base")

    assert stt_model_cache.resolve_model(stt_model_cache.MODELS, "tiny") == "base"


def test_selection_wins_over_the_default(sandbox):
    _select(sandbox, "small")

    assert stt_model_cache.resolve_model(stt_model_cache.MODELS, "tiny") == "small"


def test_default_without_anything(sandbox):
    assert stt_model_cache.resolve_model(stt_model_cache.MODELS, "tiny") == "tiny"


def test_unknown_selection_falls_back_to_the_default(sandbox):
    _select(sandbox, "nonexistent")

    assert stt_model_cache.resolve_model(stt_model_cache.MODELS, "tiny") == "tiny"


# --- the check before the microphone ---------------------------------------


def test_model_in_the_cache_passes(sandbox):
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")

    assert stt_model_cache.check_model_downloaded("tiny") is None


def test_missing_model_is_reported_with_the_download_command(sandbox):
    result = stt_model_cache.check_model_downloaded("distil-de")

    assert result["success"] is False
    assert result["error"] == "model_not_downloaded"
    assert result["model"] == "distil-de"
    assert result["retryable"] is True
    assert "1600 MB" in result["message"]
    assert '"action": "download", "model": "distil-de"' in result["message"]


def test_interrupted_download_is_not_a_model(sandbox):
    """A cache directory without the weights is an interrupted download."""
    snapshots = sandbox.HF_CACHE_DIR / "models--Systran--faster-whisper-tiny" / "snapshots"
    (snapshots / "rev").mkdir(parents=True)

    assert stt_model_cache.check_model_downloaded("tiny") is not None


# --- the transcription path ------------------------------------------------


def test_main_uses_the_selected_model(monkeypatch, capsys, sandbox):
    """The selection reaches the transcription: this is what was broken."""
    _select(sandbox, "small")
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")
    _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch)
    transcriptions = _stub_transcriber(monkeypatch)

    stt_fast_local.main()
    out = json.loads(capsys.readouterr().out)

    assert transcriptions == [(b"RIFF" + b"\0" * 2000, None, "small")]
    assert out["model"] == "small"


def test_main_reports_a_missing_model_before_recording(monkeypatch, capsys, sandbox):
    """No speech is wasted on a model that would be downloaded afterwards."""
    _select(sandbox, "distil-de")
    _dependencies_present(monkeypatch)
    recordings = _stub_recorder(monkeypatch)
    transcriptions = _stub_transcriber(monkeypatch)

    stt_fast_local.main()
    out = json.loads(capsys.readouterr().out)

    assert out["success"] is False
    assert out["error"] == "model_not_downloaded"
    assert out["model"] == "distil-de"
    assert recordings == []
    assert transcriptions == []


def test_main_prefers_the_explicit_model_over_the_selection(monkeypatch, capsys, sandbox):
    _select(sandbox, "small")
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base")
    monkeypatch.setenv("STT_MODEL", "base")
    _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch)
    transcriptions = _stub_transcriber(monkeypatch)

    stt_fast_local.main()
    out = json.loads(capsys.readouterr().out)

    assert out["model"] == "base"
    assert transcriptions[0][2] == "base"


def test_main_ignores_a_selection_outside_the_catalog(monkeypatch, capsys, sandbox):
    """The file is user input: an unknown name never reaches the downloader."""
    _select(sandbox, "not-a-model")
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    _dependencies_present(monkeypatch)
    _stub_recorder(monkeypatch)
    transcriptions = _stub_transcriber(monkeypatch)

    stt_fast_local.main()
    out = json.loads(capsys.readouterr().out)

    assert out["model"] == "tiny"
    assert transcriptions[0][2] == "tiny"


# --- the daemon ------------------------------------------------------------


def _status(sandbox):
    return json.loads(sandbox.STATUS_FILE.read_text(encoding="utf-8"))


def test_daemon_reports_a_missing_model(monkeypatch, sandbox):
    """The daemon used to announce a 1.6 GB model it could not record with."""
    monkeypatch.setattr(stt_common, "RECORDING_PACKAGES", (("json", "json"),))
    monkeypatch.setattr(stt_hotkey_daemon, "MODEL", "distil-de")

    stt_hotkey_daemon.write_startup_status()

    status = _status(sandbox)
    assert status["status"] == "error"
    assert "distil-de" in status["message"]


def test_daemon_is_ready_with_the_model_in_the_cache(monkeypatch, sandbox):
    monkeypatch.setattr(stt_common, "RECORDING_PACKAGES", (("json", "json"),))
    monkeypatch.setattr(stt_hotkey_daemon, "MODEL", "tiny")
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")

    stt_hotkey_daemon.write_startup_status()

    assert _status(sandbox)["status"] == "ready"


# --- the catalogs ----------------------------------------------------------


def test_every_transcribable_model_has_a_download_state():
    """The check before the microphone answers for every name main() accepts.

    distil-large was missing from the catalog of the cache module, so a
    downloaded distil-large would have been refused as not downloaded.
    """
    assert set(stt_fast_local.MODEL_MAPPING) == set(stt_model_cache.MODELS)


def test_both_catalogs_agree_on_the_download_state(sandbox):
    """stt_models and the cache module name the same repositories differently.

    What has to hold is that both call a model downloaded when it is: a
    selection that stt_models accepts must not be refused before the
    microphone.
    """
    for name, info in stt_models.MODELS.items():
        _store_model(sandbox.HF_CACHE_DIR, info["hf_id"])

        assert stt_models.is_model_downloaded(name) is True, name
        assert stt_model_cache.is_model_downloaded(name) is True, name
