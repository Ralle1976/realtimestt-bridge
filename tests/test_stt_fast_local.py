"""Microphone recording and dependency check of stt_fast_local.py.

The audio hardware is faked: the stream hands out scripted chunks and
advances a fake clock by the real duration of a chunk (1024 samples at
16 kHz = 64 ms). The recording loop therefore ends for the same reasons and
at the same moment as with a microphone, but without real time.
"""

import io
import json
import struct
import sys
import types
import wave
from types import SimpleNamespace

import numpy as np
import pytest

import stt_fast_local

CHUNK_SECONDS = stt_fast_local.CHUNK / stt_fast_local.RATE
DEFAULT_DEVICE = {"index": 3, "maxInputChannels": 2}
OUTPUT_ONLY = {"index": 0, "maxInputChannels": 0}
MIC = {"index": 1, "maxInputChannels": 1}


def _chunk(sample):
    """One mono chunk of 1024 16-bit samples, all at `sample` amplitude."""
    return struct.pack(f"<{stt_fast_local.CHUNK}h", *([sample] * stt_fast_local.CHUNK))


LOUD = _chunk(16000)  # RMS far above the silence threshold of 500
SILENT = _chunk(0)


class _Clock:
    """Time source of the recording loop; only the fake stream lets time pass."""

    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now


class _Stream:
    """Audio stream handing out one scripted chunk per read; the last repeats."""

    def __init__(self, clock, chunks, read_error):
        self._clock = clock
        self._chunks = chunks
        self._read_error = read_error
        self.returned = []
        self.stopped = False
        self.closed = False

    def read(self, frames, exception_on_overflow=True):
        if self._read_error is not None:
            raise self._read_error
        if len(self.returned) > 10_000:
            raise AssertionError("recording loop did not stop")
        index = min(len(self.returned), len(self._chunks) - 1)
        self.returned.append(self._chunks[index])
        self._clock.now += frames / stt_fast_local.RATE
        return self.returned[-1]

    def stop_stream(self):
        self.stopped = True

    def close(self):
        self.closed = True


class _PyAudio:
    """pyaudio.PyAudio stand-in with scripted devices and one created stream."""

    def __init__(self, clock, devices, default_device, chunks, read_error):
        self._clock = clock
        self._devices = devices
        self._default_device = default_device
        self._chunks = chunks
        self._read_error = read_error
        self.open_kwargs = None
        self.stream = None
        self.terminated = False

    def get_default_input_device_info(self):
        if self._default_device is None:
            raise OSError("No default input device")
        return self._default_device

    def get_device_count(self):
        return len(self._devices)

    def get_device_info_by_index(self, index):
        return self._devices[index]

    def open(self, **kwargs):
        self.open_kwargs = kwargs
        self.stream = _Stream(self._clock, self._chunks, self._read_error)
        return self.stream

    def terminate(self):
        self.terminated = True


def _fake_pyaudio(monkeypatch, chunks=(), devices=(), default=DEFAULT_DEVICE, read_error=None):
    """Install the pyaudio stub and the fake clock; returns the PyAudio instance."""
    clock = _Clock()
    audio = _PyAudio(clock, list(devices), default, list(chunks), read_error)

    def py_audio():
        return audio

    module = types.ModuleType("pyaudio")
    module.PyAudio = py_audio
    module.paInt16 = 8
    monkeypatch.setitem(sys.modules, "pyaudio", module)
    monkeypatch.setattr(stt_fast_local, "time", clock)
    return audio


def _fake_whisper(monkeypatch, uploads):
    """Register a faster_whisper stub whose model records the samples it is given."""

    class WhisperModel:
        def __init__(self, name, device, compute_type):
            self.name = name

        def transcribe(self, source, **options):
            uploads.append(source)
            return [SimpleNamespace(text="Hallo Welt")], SimpleNamespace(language="de")

    module = types.ModuleType("faster_whisper")
    module.WhisperModel = WhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    monkeypatch.setattr(stt_fast_local, "_model_cache", {})


def _wav(data):
    """Return (parameters, frames) of a WAV byte string."""
    with wave.open(io.BytesIO(data)) as wav:
        return wav.getparams(), wav.readframes(wav.getnframes())


def _store_model(cache_dir, repo):
    """Lay out a HuggingFace cache entry with the weights, as a download leaves it."""
    snapshot = cache_dir / f"models--{repo.replace('/', '--')}" / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.bin").write_bytes(b"weights")


@pytest.mark.parametrize(
    "missing", [("faster_whisper",), ("pyaudio",), ("pyaudio", "faster_whisper")]
)
def test_missing_packages_are_named(monkeypatch, missing):
    """The JSON names every missing package and the pip command for them."""
    _fake_pyaudio(monkeypatch)
    _fake_whisper(monkeypatch, uploads=[])
    for name in missing:
        monkeypatch.setitem(sys.modules, name, None)

    result = stt_fast_local.check_dependencies()

    packages = [name.replace("_", "-") for name in missing]
    assert result["success"] is False
    assert result["error"] == "missing_dependencies"
    assert result["retryable"] is False
    assert f"Missing packages: {', '.join(packages)}." in result["message"]
    assert f"pip install {' '.join(packages)}" in result["message"]
    # The wrapper resolves python from PATH; the hint must name the interpreter
    # it actually runs, or the user installs into another environment again.
    assert sys.executable in result["message"]
    assert "STT_PYTHON" in result["message"]


def test_dependencies_present(monkeypatch):
    """Nothing to report when pyaudio and faster_whisper can be imported."""
    _fake_pyaudio(monkeypatch)
    _fake_whisper(monkeypatch, uploads=[])

    assert stt_fast_local.check_dependencies() is None
    assert stt_fast_local.FORMAT_PYAUDIO == 8


def test_records_from_default_input_device(monkeypatch):
    """The default input device is preferred over other devices."""
    audio = _fake_pyaudio(monkeypatch, chunks=[SILENT], devices=[MIC])

    stt_fast_local.record_audio(max_seconds=0.2)

    kwargs = audio.open_kwargs
    assert kwargs["input_device_index"] == DEFAULT_DEVICE["index"]
    assert kwargs["input"] is True
    assert (kwargs["channels"], kwargs["rate"]) == (1, 16000)
    assert kwargs["frames_per_buffer"] == 1024
    assert audio.stream.stopped and audio.stream.closed and audio.terminated


def test_falls_back_to_first_input_device(monkeypatch):
    """Without a default device the first one with input channels is used."""
    audio = _fake_pyaudio(monkeypatch, chunks=[SILENT], devices=[OUTPUT_ONLY, MIC], default=None)

    stt_fast_local.record_audio(max_seconds=0.1)

    assert audio.open_kwargs["input_device_index"] == MIC["index"]


@pytest.mark.parametrize("devices", [(), [OUTPUT_ONLY]], ids=["no-devices", "output-only"])
def test_no_input_device_error_and_release(monkeypatch, devices):
    """Without any input device the caller gets a clear error and PortAudio is released."""
    audio = _fake_pyaudio(monkeypatch, devices=devices, default=None)

    with pytest.raises(RuntimeError, match="No audio input device found"):
        stt_fast_local.record_audio()

    assert audio.terminated is True
    assert audio.stream is None


@pytest.mark.parametrize("threshold", [0.5, 2.0])
def test_silence_after_speech_ends_recording(monkeypatch, threshold):
    """Recording stops once `silence_threshold` passed without a loud chunk."""
    speech = 5 * CHUNK_SECONDS
    audio = _fake_pyaudio(monkeypatch, chunks=[LOUD] * 5 + [SILENT])

    stt_fast_local.record_audio(max_seconds=60, silence_threshold=threshold)

    recorded = len(audio.stream.returned) * CHUNK_SECONDS
    assert speech + threshold <= recorded <= speech + threshold + 2 * CHUNK_SECONDS


def test_short_pause_does_not_end_recording(monkeypatch):
    """A pause shorter than the silence threshold keeps the recording running."""
    chunks = [LOUD] * 3 + [SILENT] * 10 + [LOUD] * 3 + [SILENT]
    audio = _fake_pyaudio(monkeypatch, chunks=chunks)

    stt_fast_local.record_audio(max_seconds=60, silence_threshold=2.0)

    speech_end = 16 * CHUNK_SECONDS  # loud, short pause, loud again
    recorded = len(audio.stream.returned) * CHUNK_SECONDS
    assert speech_end + 2.0 <= recorded <= speech_end + 2.0 + 2 * CHUNK_SECONDS


def test_max_duration_ends_recording(monkeypatch):
    """Continuous speech is cut off at `max_seconds`, at most one chunk later."""
    audio = _fake_pyaudio(monkeypatch, chunks=[LOUD])

    stt_fast_local.record_audio(max_seconds=0.5)

    recorded = len(audio.stream.returned) * CHUNK_SECONDS
    assert 0.5 < recorded <= 0.5 + CHUNK_SECONDS


def test_returns_wav_of_recorded_frames(monkeypatch):
    """The result is a 16 kHz mono 16-bit WAV holding exactly the read chunks."""
    audio = _fake_pyaudio(monkeypatch, chunks=[LOUD, SILENT, LOUD])

    data = stt_fast_local.record_audio(max_seconds=0.2)

    params, frames = _wav(data)
    assert (params.nchannels, params.sampwidth, params.framerate) == (1, 2, 16000)
    assert params.nframes == stt_fast_local.CHUNK * len(audio.stream.returned)
    assert frames == b"".join(audio.stream.returned)


def test_read_error_releases_the_device(monkeypatch):
    """A failing stream must not leave the device open; the error propagates."""
    audio = _fake_pyaudio(monkeypatch, chunks=[SILENT], read_error=OSError("disconnected"))

    with pytest.raises(OSError, match="disconnected"):
        stt_fast_local.record_audio()

    assert audio.stream.stopped and audio.stream.closed and audio.terminated


def test_main_records_and_transcribes(monkeypatch, capsys, sandbox):
    """Dependency check, recording and model work together on real WAV data."""
    _store_model(sandbox.HF_CACHE_DIR, "Systran/faster-whisper-tiny")
    audio = _fake_pyaudio(monkeypatch, chunks=[LOUD, SILENT])
    uploads = []
    _fake_whisper(monkeypatch, uploads)

    stt_fast_local.main()
    out = json.loads(capsys.readouterr().out)

    assert out["success"] is True
    assert out["transcript"] == "Hallo Welt"
    assert out["model"] == "tiny"
    assert audio.open_kwargs["format"] == 8  # paInt16, set by check_dependencies
    (samples,) = uploads
    frames = b"".join(audio.stream.returned)
    expected = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768
    np.testing.assert_array_equal(samples, expected)
