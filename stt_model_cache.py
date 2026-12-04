"""
STT model catalog and local model cache.

Shared by the model management scripts: the catalog of selectable
Whisper models with their HuggingFace IDs, the resolution of a model to
its cache directory, the download state and the removal of broken downloads.
"""

import shutil

from stt_common import get_hf_cache_dir, is_path_within

# Modell-Definitionen mit korrekten HuggingFace IDs
MODELS = {
    "tiny": {
        "hf_id": "tiny",
        "size_mb": 75,
        "description": "Schnellstes, Basis-Qualitaet"
    },
    "base": {
        "hf_id": "base",
        "size_mb": 142,
        "description": "Gute Balance"
    },
    "small": {
        "hf_id": "small",
        "size_mb": 466,
        "description": "Bessere Qualitaet"
    },
    "medium": {
        "hf_id": "medium",
        "size_mb": 1500,
        "description": "Hohe Qualitaet"
    },
    "large-v3": {
        "hf_id": "large-v3",
        "size_mb": 3100,
        "description": "Beste Qualitaet (langsam auf CPU)"
    },
    "distil-de": {
        "hf_id": "large-v3-turbo",
        "size_mb": 1600,
        "description": "EMPFOHLEN fuer Deutsch! Turbo-optimiert",
        "recommended": True
    },
    "distil-en": {
        "hf_id": "distil-large-v3",
        "size_mb": 1500,
        "description": "Beste Wahl fuer Englisch"
    },
    "turbo": {
        "hf_id": "large-v3-turbo",
        "size_mb": 1600,
        "description": "Alias fuer distil-de"
    }
}

HF_CACHE_DIR = get_hf_cache_dir()


def get_model_cache_dir(model_key):
    """Gibt den Cache-Pfad fuer ein Modell zurueck."""
    if model_key not in MODELS:
        return None

    hf_id = MODELS[model_key]["hf_id"]

    # Standard-Modelle werden von Systran gehostet
    short_names = [
        "tiny", "base", "small", "medium", "large-v3", "large-v3-turbo", "distil-large-v3"
    ]
    if "/" not in hf_id and hf_id in short_names:
        # faster-whisper verwendet verschiedene Repos
        possible_dirs = [
            HF_CACHE_DIR / f"models--Systran--faster-whisper-{hf_id}",
            HF_CACHE_DIR / f"models--mobiuslabsgmbh--faster-whisper-{hf_id}",
            HF_CACHE_DIR / f"models--openai--whisper-{hf_id}",
        ]
        if hf_id == "distil-large-v3":
            # faster-whisper downloads this model from a differently named repo
            distil_dir = HF_CACHE_DIR / "models--Systran--faster-distil-whisper-large-v3"
            possible_dirs.insert(0, distil_dir)
        for d in possible_dirs:
            if d.exists():
                return d
        # Default
        return HF_CACHE_DIR / f"models--Systran--faster-whisper-{hf_id}"
    else:
        return HF_CACHE_DIR / f"models--{hf_id.replace('/', '--')}"


def is_model_downloaded(model_key):
    """Prueft ob ein Modell vollstaendig heruntergeladen ist."""
    cache_dir = get_model_cache_dir(model_key)
    if not cache_dir or not cache_dir.exists():
        return False

    # Pruefe ob snapshots existieren und model.bin vorhanden ist
    snapshots_dir = cache_dir / "snapshots"
    if not snapshots_dir.exists():
        return False

    for snapshot in snapshots_dir.iterdir():
        if snapshot.is_dir():
            # Pruefe auf model.bin (CTranslate2); pytorch_model.bin kann
            # faster-whisper nicht laden
            model_files = list(snapshot.glob("model*.bin"))
            if model_files:
                return True

    return False


def clean_model_cache(model_key):
    """Entfernt korrupten/unvollstaendigen Cache fuer ein Modell."""
    cache_dir = get_model_cache_dir(model_key)
    if cache_dir and cache_dir.exists():
        if not is_path_within(cache_dir, HF_CACHE_DIR):
            raise ValueError(f"Refusing to delete path outside HF_CACHE_DIR: {cache_dir}")
        shutil.rmtree(cache_dir)
        return True
    return False
