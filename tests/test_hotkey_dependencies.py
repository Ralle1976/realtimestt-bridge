"""The startup status of stt_hotkey_daemon.py.

The daemon loads its packages lazily, at the first recording. It used to report
itself as "ready" right after the start, whatever was installed. A buyer then
saw a daemon that said it was ready and produced no recording.
"""

import importlib.util
import json

import stt_common
import stt_hotkey_daemon


def _store_model(cache_dir, repo):
    """Lay out a HuggingFace cache entry with the weights, as a download leaves it."""
    snapshot = cache_dir / f"models--{repo.replace('/', '--')}" / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.bin").write_bytes(b"weights")


def _status(sandbox):
    """The status the daemon wrote for itself."""
    return json.loads(sandbox.STATUS_FILE.read_text(encoding="utf-8"))


def _hide(monkeypatch, module_name):
    """Make the import of module_name fail."""
    real_find_spec = importlib.util.find_spec

    def fake_find_spec(name, *args, **kwargs):
        if name == module_name:
            raise ImportError(name)
        return real_find_spec(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", fake_find_spec)


def test_ready_when_the_packages_are_there(monkeypatch, sandbox):
    """With every recording package installed and the model in the cache: ready."""
    monkeypatch.setattr(stt_common, "RECORDING_PACKAGES", (("json", "json"),))
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")

    stt_hotkey_daemon.write_startup_status()

    assert _status(sandbox)["status"] == "ready"


def test_error_names_the_missing_package(monkeypatch, sandbox):
    """A missing package is reported instead of a ready that promises a recording."""
    monkeypatch.setattr(
        stt_common,
        "RECORDING_PACKAGES",
        (("json", "json"), ("sounddevice", "sounddevice")),
    )
    _hide(monkeypatch, "sounddevice")

    stt_hotkey_daemon.write_startup_status()

    status = _status(sandbox)
    assert status["status"] == "error"
    assert "sounddevice" in status["message"]


def test_missing_recording_packages_lists_the_package(monkeypatch):
    """The helper reports the package to install, not the module name."""
    monkeypatch.setattr(
        stt_common,
        "RECORDING_PACKAGES",
        (("json", "json"), ("sounddevice", "sounddevice")),
    )
    _hide(monkeypatch, "sounddevice")

    assert stt_common.missing_recording_packages() == ["sounddevice"]
