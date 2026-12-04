"""The microphone helpers: device choice, stream format and level meter.

The hardware is faked the way the provider tests fake it: a PyAudio stand-in
with scripted devices and a stream that hands out chunks of one amplitude.
"""

import inspect
import math
import struct
import types

import pytest

import stt_cloud
import stt_fast_local
import stt_gemini
from stt_microphone import (
    CHUNK,
    RATE,
    SILENCE_RMS_THRESHOLD,
    dbfs,
    input_devices,
    level_verdict,
    measure_level,
    open_recording_stream,
    select_input_device,
)

DEFAULT_DEVICE = {"index": 3, "name": "Mic at the desk", "maxInputChannels": 2}
LOOPBACK = {"index": 4, "name": "Stereo Mix", "maxInputChannels": 2}
SPEAKERS = {"index": 0, "name": "Speakers", "maxInputChannels": 0}


def _chunk(sample):
    """One chunk of 1024 16-bit samples, all at `sample` amplitude."""
    return struct.pack(f"<{CHUNK}h", *([sample] * CHUNK))


# RMS far above the speech threshold, far below it, and digital silence.
LOUD = _chunk(16000)
FAINT = _chunk(50)
SILENT = _chunk(0)


class _Stream:
    """Audio stream handing out one scripted chunk per read; the last repeats."""

    def __init__(self, chunks):
        self._chunks = list(chunks)
        self.reads = 0
        self.stopped = False
        self.closed = False

    def read(self, frames, exception_on_overflow=True):
        self.reads += 1
        index = min(self.reads - 1, len(self._chunks) - 1)
        return self._chunks[index]

    def stop_stream(self):
        self.stopped = True

    def close(self):
        self.closed = True


class _PyAudio:
    stream_class = _Stream

    def __init__(self, devices, default, chunks, open_error=None):
        self.devices = list(devices)
        self.default = default
        self.chunks = list(chunks)
        self.open_error = open_error
        self.open_kwargs = None
        self.stream = None
        self.terminated = False

    def get_device_count(self):
        return len(self.devices)

    def get_device_info_by_index(self, index):
        return self.devices[index]

    def get_default_input_device_info(self):
        if self.default is None:
            raise OSError("No default input device")
        return self.default

    def open(self, **kwargs):
        self.open_kwargs = kwargs
        if self.open_error is not None:
            raise self.open_error
        self.stream = self.stream_class(self.chunks)
        return self.stream

    def terminate(self):
        self.terminated = True


def test_output_only_devices_are_not_inputs():
    audio = _PyAudio([SPEAKERS, DEFAULT_DEVICE, LOOPBACK], DEFAULT_DEVICE, [])

    assert [device["index"] for device in input_devices(audio)] == [3, 4]


def test_device_vanishing_mid_enumeration_is_skipped():
    """A device that disappears between the two PortAudio calls is no candidate."""
    audio = _PyAudio([DEFAULT_DEVICE, LOOPBACK], None, [])

    def device_info(index):
        if index == 0:
            raise OSError("gone")
        return audio.devices[index]

    audio.get_device_info_by_index = device_info

    assert [device["index"] for device in input_devices(audio)] == [4]


def test_default_input_device_is_used():
    audio = _PyAudio([LOOPBACK, DEFAULT_DEVICE], DEFAULT_DEVICE, [])

    assert select_input_device(audio) == DEFAULT_DEVICE


def test_first_input_device_without_a_default():
    """Without a default device the first one with input channels is used."""
    audio = _PyAudio([SPEAKERS, LOOPBACK, DEFAULT_DEVICE], None, [])

    assert select_input_device(audio) == LOOPBACK


@pytest.mark.parametrize("devices", [[], [SPEAKERS]], ids=["no-devices", "output-only"])
def test_without_input_device_nothing_can_be_recorded(devices):
    audio = _PyAudio(devices, None, [])

    with pytest.raises(RuntimeError, match="No audio input device found"):
        select_input_device(audio)


def test_stream_has_the_format_the_providers_record_in():
    """Mono 16-bit 16 kHz, CHUNK frames per read, from the selected device."""
    audio = _PyAudio([DEFAULT_DEVICE], DEFAULT_DEVICE, [SILENT])

    open_recording_stream(audio, DEFAULT_DEVICE, 8)

    assert audio.open_kwargs == {
        "format": 8,
        "channels": 1,
        "rate": 16000,
        "input": True,
        "input_device_index": 3,
        "frames_per_buffer": CHUNK,
    }


def test_open_failure_names_device_and_cause():
    """The error says which microphone was tried and what PortAudio objected to."""
    audio = _PyAudio([DEFAULT_DEVICE], DEFAULT_DEVICE, [], open_error=OSError("device busy"))
    message = "Could not open the input device 'Mic at the desk': device busy"

    with pytest.raises(OSError, match=message) as info:
        open_recording_stream(audio, DEFAULT_DEVICE, 8)

    assert str(info.value.__cause__) == "device busy"


def test_open_failure_without_a_name_names_the_index():
    device = {"index": 7, "maxInputChannels": 1}
    audio = _PyAudio([device], device, [], open_error=OSError("busy"))

    with pytest.raises(OSError, match="'index 7'"):
        open_recording_stream(audio, device, 8)


def test_level_of_a_working_microphone():
    """The peak is reported and the stream released; the device list stays open."""
    audio = _PyAudio([DEFAULT_DEVICE], DEFAULT_DEVICE, [SILENT, FAINT, LOUD])

    level = measure_level(audio, DEFAULT_DEVICE, 8, 0.2)

    assert level == {
        "verdict": "signal",
        "peak_rms": 16000.0,
        "peak_dbfs": -6.2,  # 20*log10(16000/32768)
        "seconds": pytest.approx(0.2, abs=CHUNK / RATE),
    }
    assert audio.stream.stopped and audio.stream.closed
    assert audio.terminated is False  # the caller owns the PyAudio instance
    assert audio.open_kwargs["input_device_index"] == 3


def test_level_reads_exactly_the_requested_duration():
    audio = _PyAudio([DEFAULT_DEVICE], DEFAULT_DEVICE, [LOUD])

    measure_level(audio, DEFAULT_DEVICE, 8, 3.0)

    assert audio.stream.reads == math.ceil(3.0 * RATE / CHUNK)


def test_quiet_microphone_stays_below_the_speech_threshold():
    """A level under the threshold is what /stt-once does not hear as speech."""
    audio = _PyAudio([DEFAULT_DEVICE], DEFAULT_DEVICE, [SILENT, FAINT])

    level = measure_level(audio, DEFAULT_DEVICE, 8, 0.2)

    assert (level["verdict"], level["peak_rms"], level["peak_dbfs"]) == ("quiet", 50.0, -56.3)


def test_muted_microphone_delivers_digital_silence():
    audio = _PyAudio([DEFAULT_DEVICE], DEFAULT_DEVICE, [SILENT])

    level = measure_level(audio, DEFAULT_DEVICE, 8, 0.2)

    assert (level["verdict"], level["peak_rms"], level["peak_dbfs"]) == ("silent", 0.0, None)


def test_level_meter_ends_when_a_device_returns_nothing():
    """An empty read must not keep the meter waiting forever."""
    audio = _PyAudio([DEFAULT_DEVICE], DEFAULT_DEVICE, [b""])

    level = measure_level(audio, DEFAULT_DEVICE, 8, 0.2)

    assert level["verdict"] == "silent"
    assert audio.stream.reads == math.ceil(0.2 * RATE / CHUNK)
    assert audio.stream.closed


def test_level_meter_releases_a_stream_that_fails_to_read():
    class _Broken(_Stream):
        def read(self, frames, exception_on_overflow=True):
            raise OSError("disconnected")

    audio = _PyAudio([DEFAULT_DEVICE], DEFAULT_DEVICE, [])
    audio.stream_class = _Broken

    with pytest.raises(OSError, match="disconnected"):
        measure_level(audio, DEFAULT_DEVICE, 8, 0.2)

    assert audio.stream.stopped and audio.stream.closed


@pytest.mark.parametrize(
    ("peak", "verdict"),
    [
        (0, "silent"),
        (1, "quiet"),
        (SILENCE_RMS_THRESHOLD, "quiet"),
        (SILENCE_RMS_THRESHOLD + 1, "signal"),
    ],
)
def test_verdict_follows_the_threshold_of_the_recorder(peak, verdict):
    """The recorder counts speech above the threshold; so does the verdict."""
    assert level_verdict(peak) == verdict


def test_dbfs_of_the_speech_threshold():
    """-36 dBFS: above room noise, within reach of a normal voice."""
    assert SILENCE_RMS_THRESHOLD == 500
    assert dbfs(SILENCE_RMS_THRESHOLD) == -36.3
    assert dbfs(0) is None


@pytest.mark.parametrize("module", [stt_cloud, stt_fast_local, stt_gemini])
def test_providers_share_format_and_threshold(module):
    """The providers record with the shared constants, not with copies."""
    assert module.CHUNK == CHUNK
    assert module.RATE == RATE
    assert module.SILENCE_RMS_THRESHOLD == SILENCE_RMS_THRESHOLD
    assert "SILENCE_RMS_THRESHOLD = " not in inspect.getsource(module.record_audio)


def test_devices_are_listed_without_opening_anything():
    """The doctor enumerates devices on a PyAudio instance it terminates itself."""
    fake = types.SimpleNamespace(
        get_device_count=lambda: 2,
        get_device_info_by_index=lambda index: [SPEAKERS, DEFAULT_DEVICE][index],
    )

    assert [device["name"] for device in input_devices(fake)] == ["Mic at the desk"]
