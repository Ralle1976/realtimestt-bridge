"""Whisper model handling and local transcription of stt_fast_local.py."""

import io
import struct
import sys
import types
import wave
from types import SimpleNamespace

import numpy as np
import pytest

import stt_fast_local

SAMPLES = (0, 3276, -3276, 0)


def _wav(samples=SAMPLES, channels=1, width=2, rate=16000):
    """A WAV holding the given samples; the defaults are the format record_audio writes."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buffer.getvalue()


AUDIO = _wav()


def _fake_whisper(monkeypatch, texts=(" Hallo Welt ",), info=None, error=None):
    """Replace faster_whisper with a stub; returns the models it built, in order.

    Every model records (samples, options) of each transcribe() call.
    """
    built = []
    if info is None:  # what faster-whisper reports for a German audio
        info = SimpleNamespace(language="de")
    monkeypatch.setattr(stt_fast_local, "_model_cache", {})

    class WhisperModel:
        def __init__(self, name, device, compute_type):
            self.name = name
            self.built_with = (device, compute_type)
            self.requests = []
            built.append(self)

        def transcribe(self, source, **options):
            self.requests.append((source, options))
            if error is not None:
                raise error
            return [SimpleNamespace(text=text) for text in texts], info

    module = types.ModuleType("faster_whisper")
    module.WhisperModel = WhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    return built


@pytest.mark.parametrize(
    ("name", "model_id"),
    [
        ("tiny", "tiny"),
        ("large-v3", "large-v3"),
        ("distil-de", "large-v3-turbo"),
        ("turbo", "large-v3-turbo"),
        ("distil-en", "distil-large-v3"),
        ("distil-large", "distil-large-v3"),
    ],
)
def test_model_names_resolve_to_whisper_ids(monkeypatch, name, model_id):
    """Short names and aliases map to the model IDs faster-whisper understands."""
    built = _fake_whisper(monkeypatch)

    stt_fast_local.get_model(name)

    assert [model.name for model in built] == [model_id]
    assert built[0].built_with == ("cpu", "int8")


def test_unknown_model_name_passes_through(monkeypatch):
    """Anything not in the table is handed to faster-whisper unchanged."""
    built = _fake_whisper(monkeypatch)

    stt_fast_local.get_model("org/custom-model")

    assert [model.name for model in built] == ["org/custom-model"]


def test_model_is_loaded_once_and_cached(monkeypatch):
    """A model is built on first use only; aliases share the cached instance."""
    built = _fake_whisper(monkeypatch)

    first = stt_fast_local.get_model("distil-de")
    alias = stt_fast_local.get_model("turbo")
    other = stt_fast_local.get_model("tiny")

    assert first is alias
    assert other is not first
    assert [model.name for model in built] == ["large-v3-turbo", "tiny"]


def test_language_hints_fit_valid_models():
    """main() only accepts MODEL_MAPPING keys, so hints outside it never apply."""
    assert set(stt_fast_local.MODEL_LANGUAGE) <= set(stt_fast_local.MODEL_MAPPING)
    assert stt_fast_local.MODEL_LANGUAGE == {"distil-de": "de", "distil-en": "en"}


def test_transcript_is_returned(monkeypatch):
    """Segments are joined; the model receives the decoded samples."""
    built = _fake_whisper(monkeypatch)

    result = stt_fast_local.transcribe_local(AUDIO)

    assert result["success"] is True
    assert result["transcript"] == "Hallo Welt"
    assert result["model"] == "tiny"
    assert result["provider"] == "faster-whisper"
    assert result["detected_language"] == "de"
    assert result["processing_time"] >= 0
    (samples, options), = built[0].requests
    assert samples.dtype == np.float32
    assert samples.tolist() == pytest.approx([value / 32768 for value in SAMPLES])
    assert options == {"beam_size": 1, "best_of": 1, "vad_filter": True}


def test_longer_recording_keeps_every_sample(monkeypatch, sandbox):
    """No WAV is written to disk; the model gets float32 samples in recorded order."""
    built = _fake_whisper(monkeypatch)
    samples = range(-3000, 3000)

    stt_fast_local.transcribe_local(_wav(samples))

    (decoded, _options), = built[0].requests
    np.testing.assert_allclose(decoded, np.arange(-3000, 3000) / 32768, rtol=0, atol=1e-12)
    assert list(sandbox.root.glob("tmp*.wav")) == []


@pytest.mark.parametrize(
    "audio", [_wav(channels=2), _wav(width=1), _wav(rate=8000)], ids=["stereo", "8-bit", "8-khz"]
)
def test_other_formats_are_rejected(monkeypatch, audio):
    """Only the format record_audio writes is decoded; nothing is resampled."""
    _fake_whisper(monkeypatch)

    result = stt_fast_local.transcribe_local(audio)

    assert result["success"] is False
    assert result["error"] == "invalid_input"
    assert "Expected 1-channel 16-bit 16000 Hz audio" in result["message"]


def test_non_wav_audio_is_transcription_error(monkeypatch):
    """Bytes that are not a WAV cannot be decoded; faster-whisper never sees them."""
    built = _fake_whisper(monkeypatch)

    result = stt_fast_local.transcribe_local(b"RIFF" + b"\0" * 2000)

    assert result["success"] is False
    assert result["error"] == "transcription_error"
    assert built[0].requests == []


@pytest.mark.parametrize("texts", [[], ["   ", ""]], ids=["no-segments", "blank-segments"])
def test_empty_transcript_is_no_speech(monkeypatch, texts):
    """No segments or only blank text means nothing was understood."""
    _fake_whisper(monkeypatch, texts=texts)

    result = stt_fast_local.transcribe_local(AUDIO)

    assert result["success"] is False
    assert result["error"] == "no_speech"
    assert "No speech" in result["message"]


def test_transcription_error_is_reported(monkeypatch, sandbox):
    """A failing model is reported as transcription_error; the temp WAV goes away."""
    _fake_whisper(monkeypatch, error=RuntimeError("model file corrupt"))

    result = stt_fast_local.transcribe_local(AUDIO)

    assert result["success"] is False
    assert result["error"] == "transcription_error"
    assert "model file corrupt" in result["message"]
    assert list(sandbox.root.glob("tmp*.wav")) == []


def test_no_whisper_is_transcription_error(monkeypatch, sandbox):
    """faster-whisper gone at transcription time is reported, not raised."""
    monkeypatch.setattr(stt_fast_local, "_model_cache", {})
    monkeypatch.setitem(sys.modules, "faster_whisper", None)

    result = stt_fast_local.transcribe_local(AUDIO)

    assert result["success"] is False
    assert result["error"] == "transcription_error"
    assert list(sandbox.root.glob("tmp*.wav")) == []


@pytest.mark.parametrize(
    ("language", "model_size", "expected"),
    [
        ("fr", "distil-en", "fr"),
        (None, "distil-en", "en"),
        (None, "distil-de", "de"),
        (None, "tiny", None),
    ],
    ids=["explicit-wins", "distil-en", "distil-de", "no-hint"],
)
def test_language_hint_is_applied(monkeypatch, language, model_size, expected):
    """An explicit language wins; distil models add their language as hint."""
    built = _fake_whisper(monkeypatch)

    stt_fast_local.transcribe_local(AUDIO, language, model_size)

    ((_samples, options),) = built[0].requests
    assert options.get("language") is expected
    assert options["beam_size"] == 1
    assert options["vad_filter"] is True


def test_detected_language_is_optional(monkeypatch):
    """Info objects without a language yield detected_language=None."""
    _fake_whisper(monkeypatch, info=SimpleNamespace())

    result = stt_fast_local.transcribe_local(AUDIO)

    assert result["detected_language"] is None
