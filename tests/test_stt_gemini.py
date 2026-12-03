"""Microphone recording and dependency check of stt_gemini.py (Gemini CLI provider).

The audio hardware and the gemini CLI are faked: the stream hands out scripted
chunks and advances a fake clock by the real duration of a chunk (1024 samples
at 16 kHz = 64 ms), so the recording loop ends as with a microphone, but
without real time. subprocess.run and the PATH lookup of the gemini binary are
replaced, the CLI is never executed.
"""

import io
import json
import struct
import subprocess
import sys
import types
import wave

import pytest

import stt_gemini

CHUNK_SECONDS = stt_gemini.CHUNK / stt_gemini.RATE
DEFAULT_DEVICE = {"index": 3, "maxInputChannels": 2}
OUTPUT_ONLY = {"index": 0, "maxInputChannels": 0}
MIC = {"index": 1, "maxInputChannels": 1}
GEMINI_BIN = "gemini"
PROBE_COMMAND = [GEMINI_BIN, "--version"]
# The probe passes further options (encoding, errors); only these are asserted.
PROBE_OPTIONS = {"capture_output": True, "text": True, "timeout": 5}


def _chunk(sample):
    """One mono chunk of 1024 16-bit samples, all at `sample` amplitude."""
    return struct.pack(f"<{stt_gemini.CHUNK}h", *([sample] * stt_gemini.CHUNK))


LOUD = _chunk(16000)  # RMS far above the silence threshold of 500
SILENT = _chunk(0)


def _fake_cli(monkeypatch, *outcomes):
    """Replace subprocess.run with a stub answering with `outcomes` (last repeats).

    An outcome is a (returncode, stdout, stderr) tuple or an exception to raise.
    The gemini binary is resolved to "gemini" on PATH, so the CLI is really
    called instead of the call being skipped as a missing dependency.
    Returns the list of (command, options) pairs the stub was called with.
    """
    calls = []

    def run(command, **options):
        calls.append((command, options))
        outcome = outcomes[min(len(calls), len(outcomes)) - 1]
        if isinstance(outcome, BaseException):
            raise outcome
        returncode, stdout, stderr = outcome
        return subprocess.CompletedProcess(command, returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(stt_gemini.shutil, "which", lambda name: GEMINI_BIN)
    monkeypatch.setattr(stt_gemini.subprocess, "run", run)
    return calls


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
        self._clock.now += frames / stt_gemini.RATE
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
    monkeypatch.setattr(stt_gemini, "time", clock)
    return audio


def _wav(data):
    """Return (parameters, frames) of a WAV byte string."""
    with wave.open(io.BytesIO(data)) as wav:
        return wav.getparams(), wav.readframes(wav.getnframes())


def test_dependencies_present(monkeypatch):
    """No error when pyaudio imports and the gemini CLI answers --version."""
    _fake_pyaudio(monkeypatch)
    calls = _fake_cli(monkeypatch, (0, "gemini 0.1.0\n", ""))

    assert stt_gemini.check_dependencies() is None
    command, options = calls[0]
    assert command == PROBE_COMMAND
    assert {key: options[key] for key in PROBE_OPTIONS} == PROBE_OPTIONS
    assert stt_gemini.FORMAT_PYAUDIO == 8


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        ((1, "", "unknown command"), "gemini-cli (not working)"),
        (FileNotFoundError("gemini"), "gemini-cli (not installed)"),
        (subprocess.TimeoutExpired(["gemini", "--version"], 5), "gemini-cli (error)"),
        (OSError("exec format error"), "gemini-cli (error)"),
    ],
    ids=["non-zero", "not-installed", "timeout", "os-error"],
)
def test_broken_cli_is_reported(monkeypatch, outcome, expected):
    """An absent, failing or hanging CLI is reported as a missing dependency."""
    _fake_pyaudio(monkeypatch)
    _fake_cli(monkeypatch, outcome)

    result = stt_gemini.check_dependencies()

    assert result["success"] is False
    assert result["error"] == "missing_dependencies"
    assert result["retryable"] is False
    assert result["message"] == f"Missing: {expected}"


def test_all_missing_pieces_are_named(monkeypatch):
    """A missing pyaudio and a broken CLI are reported together, pyaudio first."""
    monkeypatch.setitem(sys.modules, "pyaudio", None)
    _fake_cli(monkeypatch, FileNotFoundError("gemini"))

    result = stt_gemini.check_dependencies()

    assert result["message"] == "Missing: pyaudio, gemini-cli (not installed)"


def test_cli_not_on_path_is_reported(monkeypatch):
    """A gemini binary that is not on PATH counts as a missing dependency."""
    _fake_pyaudio(monkeypatch)
    _fake_cli(monkeypatch, (0, "gemini 0.1.0\n", ""))
    monkeypatch.setattr(stt_gemini.shutil, "which", lambda name: None)

    result = stt_gemini.check_dependencies()

    assert result["success"] is False
    assert result["error"] == "missing_dependencies"
    assert result["retryable"] is False
    assert result["message"] == "Missing: gemini-cli (not installed)"


def test_records_from_default_input_device(monkeypatch):
    """The default input device is preferred over other devices."""
    audio = _fake_pyaudio(monkeypatch, chunks=[SILENT], devices=[MIC])

    stt_gemini.record_audio(max_seconds=0.2)

    kwargs = audio.open_kwargs
    assert kwargs["input_device_index"] == DEFAULT_DEVICE["index"]
    assert kwargs["input"] is True
    assert (kwargs["channels"], kwargs["rate"]) == (1, 16000)
    assert kwargs["frames_per_buffer"] == 1024
    assert audio.stream.stopped and audio.stream.closed and audio.terminated


def test_falls_back_to_first_input_device(monkeypatch):
    """Without a default device the first one with input channels is used."""
    audio = _fake_pyaudio(monkeypatch, chunks=[SILENT], devices=[OUTPUT_ONLY, MIC], default=None)

    stt_gemini.record_audio(max_seconds=0.1)

    assert audio.open_kwargs["input_device_index"] == MIC["index"]


@pytest.mark.parametrize("devices", [(), [OUTPUT_ONLY]], ids=["no-devices", "output-only"])
def test_no_input_device_error_and_release(monkeypatch, devices):
    """Without any input device the caller gets a clear error and PortAudio is released."""
    audio = _fake_pyaudio(monkeypatch, devices=devices, default=None)

    with pytest.raises(RuntimeError, match="No audio input device found"):
        stt_gemini.record_audio()

    assert audio.terminated is True
    assert audio.stream is None


@pytest.mark.parametrize("threshold", [0.5, 2.0])
def test_silence_after_speech_ends_recording(monkeypatch, threshold):
    """Recording stops once `silence_threshold` passed without a loud chunk."""
    speech = 5 * CHUNK_SECONDS
    audio = _fake_pyaudio(monkeypatch, chunks=[LOUD] * 5 + [SILENT])

    stt_gemini.record_audio(max_seconds=60, silence_threshold=threshold)

    recorded = len(audio.stream.returned) * CHUNK_SECONDS
    assert speech + threshold <= recorded <= speech + threshold + 2 * CHUNK_SECONDS


def test_short_pause_does_not_end_recording(monkeypatch):
    """A pause shorter than the silence threshold keeps the recording running."""
    chunks = [LOUD] * 3 + [SILENT] * 10 + [LOUD] * 3 + [SILENT]
    audio = _fake_pyaudio(monkeypatch, chunks=chunks)

    stt_gemini.record_audio(max_seconds=60, silence_threshold=2.0)

    speech_end = 16 * CHUNK_SECONDS  # loud, short pause, loud again
    recorded = len(audio.stream.returned) * CHUNK_SECONDS
    assert speech_end + 2.0 <= recorded <= speech_end + 2.0 + 2 * CHUNK_SECONDS


def test_max_duration_ends_recording(monkeypatch):
    """Continuous speech is cut off at `max_seconds`, at most one chunk later."""
    audio = _fake_pyaudio(monkeypatch, chunks=[LOUD])

    stt_gemini.record_audio(max_seconds=0.5)

    recorded = len(audio.stream.returned) * CHUNK_SECONDS
    assert 0.5 < recorded <= 0.5 + CHUNK_SECONDS


def test_returns_wav_of_recorded_frames(monkeypatch):
    """The result is a 16 kHz mono 16-bit WAV holding exactly the read chunks."""
    audio = _fake_pyaudio(monkeypatch, chunks=[LOUD, SILENT, LOUD])

    data = stt_gemini.record_audio(max_seconds=0.2)

    params, frames = _wav(data)
    assert (params.nchannels, params.sampwidth, params.framerate) == (1, 2, 16000)
    assert params.nframes == stt_gemini.CHUNK * len(audio.stream.returned)
    assert frames == b"".join(audio.stream.returned)


def test_read_error_releases_the_device(monkeypatch):
    """A failing stream must not leave the device open; the error propagates."""
    audio = _fake_pyaudio(monkeypatch, chunks=[SILENT], read_error=OSError("disconnected"))

    with pytest.raises(OSError, match="disconnected"):
        stt_gemini.record_audio()

    assert audio.stream.stopped and audio.stream.closed and audio.terminated


def test_main_records_and_transcribes(monkeypatch, sandbox, capsys):
    """Dependency probe, recording and CLI call work together; no temp file is left."""
    audio = _fake_pyaudio(monkeypatch, chunks=[LOUD, SILENT])
    calls = _fake_cli(monkeypatch, (0, "", ""), (0, "  Hallo Welt \n", ""))

    stt_gemini.main()
    out = json.loads(capsys.readouterr().out)

    assert out["success"] is True
    assert out["transcript"] == "Hallo Welt"
    assert out["provider"] == "gemini"
    assert audio.open_kwargs["format"] == 8  # paInt16, set by check_dependencies
    assert calls[0][0] == PROBE_COMMAND
    assert calls[1][0] == ["gemini", "-m", "gemini-2.5-pro"]
    assert "Audio file:" in calls[1][1]["input"]
    assert list(sandbox.root.glob("tmp*.wav")) == []
