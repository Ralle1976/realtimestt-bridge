"""Behavior tests for the model catalog and cache handling in stt_model_cache.py.

The cache layout on disk is the one faster-whisper writes:
models--<org>--<name>/snapshots/<revision>/model.bin
"""

import pytest

import stt_model_cache

# Key -> Systran repository of the vanilla Whisper models.
_SYSTRAN_REPO = {
    "tiny": "faster-whisper-tiny",
    "base": "faster-whisper-base",
    "small": "faster-whisper-small",
    "medium": "faster-whisper-medium",
    "large-v3": "faster-whisper-large-v3",
}

# Further key/repository pairs whose cache directory is recognized.
_ALT_REPO = [
    ("medium", "mobiuslabsgmbh/faster-whisper-medium"),
    ("medium", "openai/whisper-medium"),
    ("large-v3", "openai/whisper-large-v3"),
    ("distil-de", "Systran/faster-whisper-large-v3-turbo"),
    ("turbo", "mobiuslabsgmbh/faster-whisper-large-v3-turbo"),
    ("distil-en", "Systran/faster-whisper-distil-large-v3"),
]


def _cache_dir(hf_cache_dir, repo):
    """Return the cache directory of a repository without creating it."""
    return hf_cache_dir / f"models--{repo.replace('/', '--')}"


def _snapshot(hf_cache_dir, repo):
    """Create an empty snapshot directory of a repository and return it."""
    snapshot = _cache_dir(hf_cache_dir, repo) / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    return snapshot


@pytest.mark.parametrize("key", sorted(stt_model_cache.MODELS))
def test_cache_dir_inside_hf_cache(sandbox, key):
    """Every catalog key resolves into the HF cache, even with nothing cached.

    Callers delete this path, so it must never be None for a known key and
    never point outside the cache.
    """
    cache_dir = stt_model_cache.get_model_cache_dir(key)

    assert cache_dir is not None
    assert cache_dir.parent == sandbox.HF_CACHE_DIR
    assert not cache_dir.exists()


@pytest.mark.parametrize(("key", "repo"), sorted(_SYSTRAN_REPO.items()))
def test_cache_dir_default_repo(sandbox, key, repo):
    """With nothing cached the model resolves to its Systran directory.

    The directory name mirrors the repository the download is fetched from;
    a fresh download is never found if the two drift apart.
    """
    expected = _cache_dir(sandbox.HF_CACHE_DIR, f"Systran/{repo}")

    assert stt_model_cache.get_model_cache_dir(key) == expected


@pytest.mark.parametrize("key", ["nope", "", "TINY"])
def test_cache_dir_unknown_key_is_none(key):
    """Unknown names are not catalog keys; callers turn None into an error."""
    assert stt_model_cache.get_model_cache_dir(key) is None


@pytest.mark.parametrize(("key", "repo"), _ALT_REPO)
def test_cache_dir_finds_cached_repo(sandbox, key, repo):
    """A model cached from another known repository is found.

    The directory only has to exist: an interrupted download leaves no
    model.bin, and status/download/clean must still be able to find it.
    """
    cache_dir = _cache_dir(sandbox.HF_CACHE_DIR, repo)
    cache_dir.mkdir(parents=True)

    assert stt_model_cache.get_model_cache_dir(key) == cache_dir


def test_cache_dir_prefers_faster_distil(sandbox):
    """With two distil-en candidates the faster-distil repository wins.

    That is where faster-whisper downloads the model from, so its content
    must decide whether distil-en counts as downloaded.
    """
    _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-distil-large-v3").mkdir(parents=True)
    faster_distil = _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-distil-whisper-large-v3")
    faster_distil.mkdir()

    assert stt_model_cache.get_model_cache_dir("distil-en") == faster_distil


def test_not_downloaded_unknown_key():
    assert stt_model_cache.is_model_downloaded("nope") is False


def test_not_downloaded_without_cache_dir(sandbox):
    assert not sandbox.HF_CACHE_DIR.exists()

    assert stt_model_cache.is_model_downloaded("tiny") is False


def test_not_downloaded_without_snapshots(sandbox):
    """A directory without snapshots is a download that never got going."""
    _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny").mkdir(parents=True)

    assert stt_model_cache.is_model_downloaded("tiny") is False


def test_not_downloaded_empty_snapshot(sandbox):
    _snapshot(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")

    assert stt_model_cache.is_model_downloaded("tiny") is False


def test_not_downloaded_without_weights(sandbox):
    """Small files without the weights are not a usable model.

    A download that is interrupted after the small files leaves exactly
    this layout; it must not pass as complete.
    """
    snapshot = _snapshot(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")
    (snapshot / "config.json").write_text("{}")
    (snapshot / "tokenizer.json").write_text("{}")

    assert stt_model_cache.is_model_downloaded("small") is False


def test_not_downloaded_file_as_snapshot(sandbox):
    """Only snapshot directories count; a loose file in snapshots is no model."""
    snapshots = _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base") / "snapshots"
    snapshots.mkdir(parents=True)
    (snapshots / "rev").write_bytes(b"")

    assert stt_model_cache.is_model_downloaded("base") is False


def test_downloaded_model_bin_present(sandbox):
    snapshot = _snapshot(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-small")
    (snapshot / "model.bin").write_bytes(b"\0" * 8)

    assert stt_model_cache.is_model_downloaded("small") is True


def test_downloaded_in_any_snapshot(sandbox):
    """The weights may sit in any snapshot of the cache directory."""
    snapshots = _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-medium") / "snapshots"
    (snapshots / "old").mkdir(parents=True)
    latest = snapshots / "new"
    latest.mkdir()
    (latest / "model.bin").write_bytes(b"\0" * 8)

    assert stt_model_cache.is_model_downloaded("medium") is True


def test_clean_removes_incomplete_cache(sandbox):
    """An interrupted download is deleted so the next attempt starts fresh."""
    cache_dir = _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-medium")
    partial = cache_dir / "snapshots" / "rev"
    partial.mkdir(parents=True)
    (cache_dir / "blobs").mkdir()
    (partial / "config.json").write_text("{}")

    assert stt_model_cache.clean_model_cache("medium") is True
    assert not cache_dir.exists()


def test_clean_removes_complete_cache(sandbox):
    """Cleaning drops a complete model as well; the model is then gone."""
    snapshot = _snapshot(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-large-v3")
    (snapshot / "model.bin").write_bytes(b"\0" * 8)

    assert stt_model_cache.clean_model_cache("large-v3") is True
    assert not _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-large-v3").exists()
    assert stt_model_cache.is_model_downloaded("large-v3") is False


def test_clean_without_cache_is_false(sandbox):
    """Nothing to clean is reported as False and creates no directories."""
    assert stt_model_cache.clean_model_cache("tiny") is False
    assert not sandbox.HF_CACHE_DIR.exists()


def test_clean_unknown_key_is_false():
    assert stt_model_cache.clean_model_cache("nope") is False


def test_clean_keeps_other_models(sandbox):
    """Cleaning is limited to the named model; other downloads survive."""
    _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base").mkdir(parents=True)
    tiny = _snapshot(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    (tiny / "config.json").write_text("{}")

    assert stt_model_cache.clean_model_cache("tiny") is True
    assert not _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny").exists()
    assert _cache_dir(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-base").is_dir()
