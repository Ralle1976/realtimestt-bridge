"""The one catalog of selectable Whisper models.

Every list the user sees is derived from this dictionary: the model manager
(`stt_models.py`), the cache helpers (`stt_model_cache.py`), the downloader and
the Node command (`commands/stt-models.cjs`, which reads the same facts from
its own table - a test keeps the two in sync).

`hf_id` is the name faster-whisper resolves itself (short names such as
"tiny"); `repo` is the HuggingFace repository the files come from. Both are
kept because faster-whisper uses the first and the manager the second.

Speed values are CPU measurements from `docs/visual-proof` where a number was
measured, and CPU estimates for the rest. A GPU is much faster.

`distil-de` is a historical name: it points at the multilingual
large-v3-turbo, not at a German-only distilled model. The measured time is
about 16 s for 10 s of audio on a CPU, so the description says so.
"""

MODELS = {
    "tiny": {
        "hf_id": "tiny",
        "repo": "Systran/faster-whisper-tiny",
        "size_mb": 75,
        "size": "75 MB",
        "speed": "~1-3s (CPU)",
        "quality": "Basic",
        "description": "Schnellstes Modell, Basis-Qualitat",
        "recommended": True,
    },
    "base": {
        "hf_id": "base",
        "repo": "Systran/faster-whisper-base",
        "size_mb": 142,
        "size": "142 MB",
        "speed": "~2-6s (CPU)",
        "quality": "Good",
        "description": "Gute Balance aus Geschwindigkeit und Qualitat",
    },
    "small": {
        "hf_id": "small",
        "repo": "Systran/faster-whisper-small",
        "size_mb": 466,
        "size": "466 MB",
        "speed": "~5-15s (CPU)",
        "quality": "Better",
        "description": "Bessere Qualitat, langsamer",
    },
    "medium": {
        "hf_id": "medium",
        "repo": "Systran/faster-whisper-medium",
        "size_mb": 1500,
        "size": "1.5 GB",
        "speed": "~15-30s (CPU)",
        "quality": "High",
        "description": "Hohe Qualitat, fur langere Texte",
    },
    "large-v3": {
        "hf_id": "large-v3",
        "repo": "Systran/faster-whisper-large-v3",
        "size_mb": 3100,
        "size": "3.1 GB",
        "speed": "~30-60s (CPU)",
        "quality": "Best",
        "description": "Beste Qualitat (langsam auf CPU)",
    },
    "distil-de": {
        "hf_id": "large-v3-turbo",
        "repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "size_mb": 1600,
        "size": "1.6 GB",
        "speed": "~16s (CPU)",
        "quality": "High",
        "description": "Multilingual large-v3-turbo, gute Deutsch-Qualitaet (CPU: langsam)",
        "language": "de",
    },
    "distil-en": {
        "hf_id": "distil-large-v3",
        "repo": "Systran/faster-distil-whisper-large-v3",
        "size_mb": 1500,
        "size": "1.5 GB",
        "speed": "~15s (CPU)",
        "quality": "High",
        "description": "Englisch (distilled large-v3, nur Englisch)",
        "language": "en",
    },
    "distil-large": {
        "hf_id": "distil-large-v3",
        "repo": "Systran/faster-distil-whisper-large-v3",
        "size_mb": 1500,
        "size": "1.5 GB",
        "speed": "~15s (CPU)",
        "quality": "High",
        "description": "Nur Englisch (gleicher Download wie distil-en)",
    },
    "turbo": {
        "hf_id": "large-v3-turbo",
        "repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "size_mb": 1600,
        "size": "1.6 GB",
        "speed": "~16s (CPU)",
        "quality": "High",
        "description": "Alias fuer distil-de",
        "language": "de",
    },
}

# The model the project starts with: fastest first use, smallest download.
DEFAULT_MODEL = "tiny"
