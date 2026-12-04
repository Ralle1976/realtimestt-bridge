#!/usr/bin/env python3
"""
Fast Local Speech-to-Text using faster-whisper with optimized models

Uses faster-whisper with CTranslate2 optimization for CPU performance.
Much faster than standard Whisper on CPU-only systems.

Model comparison (on CPU, 10 sec audio, measured; a GPU is much faster):
- tiny:        ~1-3 seconds (basic quality)
- base:        ~2-6 seconds (good quality)
- small:       ~5-15 seconds (better quality)
- distil-de:   ~16 seconds (multilingual large-v3-turbo; good German quality)

RECOMMENDED: Start with "tiny": smallest download, fastest first use. Pick a
larger model only when the transcripts need the quality.

Not a German-only model: "distil-de" is the historical name for
large-v3-turbo, which is multilingual.

Requirements:
- pip install faster-whisper

Usage:
  python3 stt_fast_local.py

Environment Variables:
  STT_LANGUAGE - Language code (e.g., "de", "en"), default: auto-detect
  STT_MAX_SECONDS - Maximum recording time in seconds, default: 60
  STT_SILENCE_THRESHOLD - Silence duration to stop recording, default: 2.0
  STT_MODEL - Whisper model: "tiny", "base", "small", "distil-de", "distil-en"
             default: the model selected with /stt-models, else "tiny"
"""

import io
import json
import os
import sys
import time
import wave

from stt_common import calculate_rms, parse_positive_float_env, validate_language
from stt_model_cache import check_model_downloaded, resolve_model

# Audio recording parameters
CHUNK = 1024
FORMAT_PYAUDIO = None
CHANNELS = 1
RATE = 16000


def check_dependencies():
    """Check if required packages are installed."""
    missing = []

    try:
        import pyaudio
        global FORMAT_PYAUDIO
        FORMAT_PYAUDIO = pyaudio.paInt16
    except ImportError:
        missing.append("pyaudio")

    try:
        from faster_whisper import WhisperModel  # noqa: F401 -- availability probe
    except ImportError:
        missing.append("faster-whisper")

    if missing:
        install_cmd = f"pip install {' '.join(missing)}"
        return {
            "success": False,
            "error": "missing_dependencies",
            "message": f"Missing packages: {', '.join(missing)}. Install with: {install_cmd}",
            "retryable": False
        }

    return None


def record_audio(max_seconds: float = 60.0, silence_threshold: float = 2.0) -> bytes:
    """Record audio from microphone until silence is detected."""
    import pyaudio

    p = pyaudio.PyAudio()
    stream = None
    frames = []

    try:
        try:
            default_device = p.get_default_input_device_info()
            device_index = default_device["index"]
        except OSError as exc:
            device_index = None
            for i in range(p.get_device_count()):
                dev = p.get_device_info_by_index(i)
                if dev["maxInputChannels"] > 0:
                    device_index = i
                    break

            if device_index is None:
                raise RuntimeError("No audio input device found") from exc

        audio_format = FORMAT_PYAUDIO if FORMAT_PYAUDIO is not None else pyaudio.paInt16
        stream = p.open(
            format=audio_format,
            channels=CHANNELS,
            rate=RATE,
            input=True,
            input_device_index=device_index,
            frames_per_buffer=CHUNK
        )

        start_time = time.time()
        last_sound_time = start_time
        has_speech = False
        SILENCE_RMS_THRESHOLD = 500

        print("Recording... (speak now)", file=sys.stderr)

        while True:
            elapsed = time.time() - start_time
            if elapsed > max_seconds:
                break

            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)

            rms = calculate_rms(data)

            if rms > SILENCE_RMS_THRESHOLD:
                has_speech = True
                last_sound_time = time.time()

            if has_speech and (time.time() - last_sound_time) > silence_threshold:
                break

    finally:
        if stream is not None:
            try:
                stream.stop_stream()
            finally:
                stream.close()
        p.terminate()

    print("Recording finished.", file=sys.stderr)

    wav_buffer = io.BytesIO()
    with wave.open(wav_buffer, 'wb') as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(b''.join(frames))

    return wav_buffer.getvalue()


# Global model cache to avoid reloading
_model_cache = {}

# Model name mapping - maps short names to HuggingFace model IDs
MODEL_MAPPING = {
    "tiny": "tiny",
    "base": "base",
    "small": "small",
    "medium": "medium",
    "large-v3": "large-v3",
    "distil-de": "large-v3-turbo",  # Multilingual turbo; historical alias name
    "distil-en": "distil-large-v3",  # English-only distilled model
    "distil-large": "distil-large-v3",  # Alias for distil-en
    "turbo": "large-v3-turbo",  # Alias for distil-de
}

# Language hints for models
MODEL_LANGUAGE = {
    "distil-de": "de",
    "distil-en": "en",
}

# Used when neither STT_MODEL nor a selection with /stt-models says otherwise
DEFAULT_MODEL = "tiny"


def get_model(model_size: str):
    """Get or create cached Whisper model."""
    global _model_cache

    # Resolve model name to actual model ID
    actual_model = MODEL_MAPPING.get(model_size, model_size)
    cache_key = actual_model

    if cache_key not in _model_cache:
        from faster_whisper import WhisperModel

        print(f"Loading whisper model: {model_size} ({actual_model})...", file=sys.stderr)
        start = time.time()

        # Use INT8 quantization for faster CPU inference
        _model_cache[cache_key] = WhisperModel(
            actual_model,
            device="cpu",
            compute_type="int8"
        )

        elapsed = time.time() - start
        print(f"Model loaded in {elapsed:.1f}s", file=sys.stderr)

    return _model_cache[cache_key]


def _wav_to_samples(wav_data: bytes):
    """Decode the mono 16-bit 16 kHz WAV written by record_audio into float32 samples.

    The samples are handed to faster-whisper instead of a file: its own file decoding
    relies on a PyAV argument that PyAV 19 no longer accepts.
    """
    import numpy as np

    with wave.open(io.BytesIO(wav_data), "rb") as wav:
        fmt = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate())
        if fmt != (CHANNELS, 2, RATE):
            raise ValueError(
                f"Expected {CHANNELS}-channel 16-bit {RATE} Hz audio, "
                f"got {fmt[0]}-channel {8 * fmt[1]}-bit {fmt[2]} Hz"
            )
        frames = wav.readframes(wav.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe_local(audio_data: bytes, language: str = None, model_size: str = "tiny") -> dict:
    """Transcribe audio using faster-whisper."""

    try:
        model = get_model(model_size)

        start = time.time()

        # Transcribe
        kwargs = {
            "beam_size": 1,  # Faster, slightly less accurate
            "best_of": 1,
            "vad_filter": True,  # Filter out non-speech
        }

        # Use language hint from model if not explicitly provided
        validated_language = validate_language(language)
        if validated_language:
            kwargs["language"] = validated_language
        elif model_size in MODEL_LANGUAGE:
            kwargs["language"] = MODEL_LANGUAGE[model_size]

        segments, info = model.transcribe(_wav_to_samples(audio_data), **kwargs)

        # Collect all segments
        transcript_parts = []
        for segment in segments:
            text = segment.text.strip()
            if text:
                transcript_parts.append(text)

        elapsed = time.time() - start

        transcript = " ".join(transcript_parts).strip()

        if not transcript:
            return {
                "success": False,
                "error": "no_speech",
                "message": "No speech detected in audio."
            }

        return {
            "success": True,
            "transcript": transcript,
            "processing_time": round(elapsed, 2),
            "model": model_size,
            "detected_language": info.language if hasattr(info, 'language') else None,
            "provider": "faster-whisper"
        }

    except ValueError as e:
        return {
            "success": False,
            "error": "invalid_input",
            "message": str(e)
        }

    except Exception as e:
        return {
            "success": False,
            "error": "transcription_error",
            "message": f"Transcription failed: {str(e)}"
        }


def main():
    """Main entry point."""

    dep_error = check_dependencies()
    if dep_error:
        print(json.dumps(dep_error))
        return

    try:
        language = validate_language(os.getenv("STT_LANGUAGE"))
        max_seconds = parse_positive_float_env(
            "STT_MAX_SECONDS", 60.0, min_value=0.1, max_value=3600.0
        )
        silence_threshold = parse_positive_float_env(
            "STT_SILENCE_THRESHOLD", 2.0, min_value=0.05, max_value=300.0
        )
    except ValueError as exc:
        print(json.dumps({
            "success": False,
            "error": "invalid_config",
            "message": str(exc),
            "retryable": False
        }))
        return

    model_size = resolve_model(MODEL_MAPPING, DEFAULT_MODEL)

    # Validate model - includes new distil models as additional options
    valid_models = list(MODEL_MAPPING.keys())
    if model_size not in valid_models:
        print(json.dumps({
            "success": False,
            "error": "invalid_model",
            "message": f"Invalid model '{model_size}'. Use: {', '.join(valid_models)}"
        }))
        return

    # A model that is not in the cache would be downloaded inside this call,
    # after the recording. Check it before the microphone opens.
    missing_model = check_model_downloaded(model_size)
    if missing_model:
        print(json.dumps(missing_model))
        return

    try:
        audio_data = record_audio(max_seconds=max_seconds, silence_threshold=silence_threshold)

        if len(audio_data) < 1000:
            result = {
                "success": False,
                "error": "no_speech",
                "message": "No speech detected."
            }
        else:
            result = transcribe_local(audio_data, language, model_size)

    except RuntimeError as e:
        result = {
            "success": False,
            "error": "audio_error",
            "message": str(e)
        }

    except Exception as e:
        result = {
            "success": False,
            "error": "error",
            "message": f"Unexpected error: {str(e)}"
        }

    print(json.dumps(result))


if __name__ == "__main__":
    main()
