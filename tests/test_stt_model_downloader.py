"""Behavior tests for the download logic in stt_model_downloader.py.

faster-whisper is replaced by a fake whose WhisperModel only writes files into
the sandbox cache. The sandbox blocks the network, so tests that may reach the
internet check use the `online` fixture, and every disk space check reads a
patched value instead of the real free space.
"""

import sys
from types import SimpleNamespace

import pytest

import stt_model_downloader

# Models of the vanilla Systran repositories with their catalog size in MB.
_SYSTRAN_SIZES = [("tiny", 75), ("base", 142), ("large-v3", 3100)]

# One entry per repository: turbo is a second name for distil-de and
# distil-large one for distil-en, so neither is fetched on its own.
_WITHOUT_TURBO = [
    "tiny", "base", "small", "medium", "large-v3", "distil-de", "distil-en",
]


@pytest.fixture(autouse=True)
def _no_real_faster_whisper(monkeypatch):
    """Keep the real faster-whisper out; a test installs its own fake or none."""
    monkeypatch.setitem(sys.modules, "faster_whisper", None)


@pytest.fixture
def online(monkeypatch):
    """Internet is available and 1 TB is free, unless a test overrides the space."""
    monkeypatch.setattr(stt_model_downloader, "check_internet_connection", lambda timeout=5: True)
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: 10**6)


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
    """Fake WhisperModel that stores every requested model like a download."""

    def download(hf_id):
        _store_model(sandbox.HF_CACHE_DIR, f"Systran/faster-whisper-{hf_id}")

    return _fake_faster_whisper(monkeypatch, download)


def _must_not_load(hf_id):
    pytest.fail(f"faster-whisper must not load {hf_id}")


def test_download_unknown_model(online):
    """The error names the rejected model and lists what is available."""
    result = stt_model_downloader.download_model("nope")

    assert result["success"] is False
    assert result["error"] == "invalid_model"
    assert "nope" in result["message"]
    assert all(model in result["message"] for model in stt_model_downloader.MODELS)


def test_download_skips_cached_model(sandbox, monkeypatch):
    """A complete model is not downloaded again, online or not."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    calls = _fake_faster_whisper(monkeypatch, _must_not_load)

    result = stt_model_downloader.download_model("tiny")

    assert result == {
        "success": True,
        "message": "Modell 'tiny' ist bereits vollstaendig heruntergeladen.",
        "already_exists": True,
    }
    assert calls == []


def test_download_stores_model(sandbox, online, monkeypatch):
    """The model is loaded with cpu/int8 and found in the cache afterwards."""
    calls = _fake_download(monkeypatch, sandbox)

    result = stt_model_downloader.download_model("base")

    assert result == {
        "success": True,
        "message": "Modell 'base' erfolgreich heruntergeladen!",
        "model": "base",
        "size_mb": 142,
    }
    assert calls == [("base", "cpu", "int8")]
    assert stt_model_downloader.is_model_downloaded("base") is True
    assert _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base").is_dir()


def test_download_clears_partial_cache(sandbox, online, monkeypatch, capsys):
    """A leftover partial download is deleted before the new attempt starts."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small", "config.json")
    found = []

    def download(hf_id):
        repo = f"Systran/faster-whisper-{hf_id}"
        found.append(_cache_dir(sandbox.HF_CACHE_DIR, repo).exists())
        _store_model(sandbox.HF_CACHE_DIR, repo)

    _fake_faster_whisper(monkeypatch, download)

    result = stt_model_downloader.download_model("small")

    assert result["success"] is True, result
    assert found == [False]
    assert "Bereinige unvollstaendigen Download" in capsys.readouterr().err


def test_download_without_internet(sandbox, monkeypatch):
    """Without a connection nothing is loaded; the user can simply retry."""
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: 10**6)
    calls = _fake_faster_whisper(monkeypatch, _must_not_load)

    result = stt_model_downloader.download_model("base")

    assert result["success"] is False
    assert result["error"] == "no_internet"
    assert calls == []


@pytest.mark.parametrize(("model", "size_mb"), _SYSTRAN_SIZES)
def test_download_needs_twice_the_size(sandbox, online, monkeypatch, model, size_mb):
    """A model needs twice its size: room for the download and the unpacked copy."""
    free_mb = 2 * size_mb - 1
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: free_mb)
    calls = _fake_faster_whisper(monkeypatch, _must_not_load)

    result = stt_model_downloader.download_model(model)

    assert result["success"] is False
    assert result["error"] == "insufficient_space"
    assert f"Benoetigt: {2 * size_mb} MB" in result["message"]
    assert f"Verfuegbar: {free_mb} MB" in result["message"]
    assert calls == []


@pytest.mark.parametrize(("model", "size_mb"), _SYSTRAN_SIZES)
def test_download_with_exact_space(sandbox, online, monkeypatch, model, size_mb):
    """Exactly the required space is enough; the check is not off by one."""
    monkeypatch.setattr(stt_model_downloader, "get_free_disk_space_mb", lambda: 2 * size_mb)
    _fake_download(monkeypatch, sandbox)

    assert stt_model_downloader.download_model(model)["success"] is True


def test_download_needs_faster_whisper(sandbox, online):
    """Without faster-whisper the result is an error dict, not a traceback."""
    result = stt_model_downloader.download_model("base")

    assert result["success"] is False
    assert result["error"] == "missing_dependency"
    assert "pip install faster-whisper" in result["message"]


@pytest.mark.parametrize("with_config", [False, True], ids=["no files", "config only"])
def test_download_incomplete(sandbox, online, monkeypatch, with_config):
    """A load that leaves no model weights behind is not a success."""

    def download(hf_id):
        if with_config:
            _store_model(sandbox.HF_CACHE_DIR, f"Systran/faster-whisper-{hf_id}", "config.json")

    _fake_faster_whisper(monkeypatch, download)

    result = stt_model_downloader.download_model("base")

    assert result["success"] is False
    assert result["error"] == "download_incomplete"


@pytest.mark.parametrize(
    ("cause", "error", "detail"),
    [
        ("Unable to open file 'model.bin'", "download_failed", "unvollstaendig"),
        ("ConnectionError: connection refused", "connection_error", "Verbindungsfehler"),
        ("ReadTimeout: TIMEOUT while connecting", "connection_error", "Verbindungsfehler"),
        ("disk full", "download_error", "Download fehlgeschlagen: disk full"),
    ],
)
def test_download_reports_load_errors(sandbox, online, monkeypatch, cause, error, detail):
    """Every load failure maps to an error code and removes the partial cache.

    Leftover files of a failed attempt would make the next attempt start from
    a broken cache.
    """

    def broken(hf_id):
        _store_model(sandbox.HF_CACHE_DIR, f"Systran/faster-whisper-{hf_id}", "config.json")
        raise RuntimeError(cause)

    _fake_faster_whisper(monkeypatch, broken)

    result = stt_model_downloader.download_model("base")

    assert result["success"] is False
    assert result["error"] == error
    assert detail in result["message"]
    assert not _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base").exists()


def test_download_all_fetches_every_model(sandbox, online, monkeypatch):
    """Every model that is not cached is fetched; the aliases are left out.

    turbo is a second name for distil-de and distil-large one for distil-en,
    so fetching them would download the same files twice.
    """
    calls = _fake_download(monkeypatch, sandbox)

    result = stt_model_downloader.download_all_models()

    assert result["success"] is True
    assert result["total"] == len(_WITHOUT_TURBO)
    assert result["success_count"] == len(_WITHOUT_TURBO)
    assert result["skipped_count"] == 0
    assert result["failed_count"] == 0
    assert [entry["model"] for entry in result["results"]] == _WITHOUT_TURBO
    assert all(entry["status"] == "success" for entry in result["results"])
    assert len(calls) == len(_WITHOUT_TURBO)
    assert [call[0] for call in calls].count("large-v3-turbo") == 1
    assert [call[0] for call in calls].count("distil-large-v3") == 1
    assert all(stt_model_downloader.is_model_downloaded(model) for model in _WITHOUT_TURBO)


def test_download_all_skips_cached_models(sandbox, online, monkeypatch, capsys):
    """Models already in the cache are reported as skipped and not fetched."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    calls = _fake_download(monkeypatch, sandbox)

    result = stt_model_downloader.download_all_models()

    assert result["total"] == len(_WITHOUT_TURBO)
    assert result["skipped_count"] == 1
    assert result["success_count"] == len(_WITHOUT_TURBO) - 1
    assert result["failed_count"] == 0
    assert {"model": "tiny", "status": "skipped"} in result["results"]
    assert "tiny" not in [call[0] for call in calls]
    assert "Zu laden: 8308 MB total" in capsys.readouterr().err


def test_download_all_reports_failures(sandbox, online, monkeypatch):
    """A failing model does not stop the others; it is listed as failed."""

    def download(hf_id):
        if hf_id == "base":
            raise RuntimeError("disk full")
        _store_model(sandbox.HF_CACHE_DIR, f"Systran/faster-whisper-{hf_id}")

    calls = _fake_faster_whisper(monkeypatch, download)

    result = stt_model_downloader.download_all_models()

    assert result["success"] is True
    assert result["total"] == len(_WITHOUT_TURBO)
    assert result["success_count"] == len(_WITHOUT_TURBO) - 1
    assert result["skipped_count"] == 0
    assert result["failed_count"] == 1
    assert result["results"][1] == {"model": "base", "status": "failed", "error": "download_error"}
    assert result["message"] == (
        "Download abgeschlossen: 6 erfolgreich, 0 uebersprungen, 1 fehlgeschlagen"
    )
    assert len(calls) == len(_WITHOUT_TURBO)
