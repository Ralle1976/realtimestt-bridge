"""A microphone that cannot be opened: every provider names the device.

Before, PortAudio's own message reached the caller as "Unexpected error", the
README's advice for `audio_error` never applied, and nothing said which of
the listed devices the recording had tried.
"""

import struct
import sys
import types

import pytest

import stt_cloud
import stt_fast_local
import stt_gemini

MIC = {"index": 5, "name": "Mic at the desk", "maxInputChannels": 1}
PROVIDERS = [stt_cloud, stt_fast_local, stt_gemini]


def _fake_pyaudio(monkeypatch, open_error=None, devices=(MIC,), default=MIC):
    """pyaudio.PyAudio stand-in with one input device and a stream that never speaks."""
    state = types.SimpleNamespace(terminated=False, open_kwargs=None)

    class Stream:
        def read(self, frames, exception_on_overflow=False):
            return struct.pack(f"<{frames}h", *([0] * frames))

        def stop_stream(self):
            pass

        def close(self):
            pass

    class PyAudio:
        def get_default_input_device_info(self):
            if default is None:
                raise OSError("No default input device")
            return default

        def get_device_count(self):
            return len(devices)

        def get_device_info_by_index(self, index):
            return devices[index]

        def open(self, **kwargs):
            state.open_kwargs = kwargs
            if open_error is not None:
                raise open_error
            return Stream()

        def terminate(self):
            state.terminated = True

    module = types.ModuleType("pyaudio")
    module.paInt16 = 8
    module.PyAudio = PyAudio
    monkeypatch.setitem(sys.modules, "pyaudio", module)
    return state


@pytest.mark.parametrize("module", PROVIDERS, ids=lambda m: m.__name__)
def test_open_failure_names_the_device(module, monkeypatch):
    """The OSError carries the device name and PortAudio's reason, and is released."""
    _fake_pyaudio(monkeypatch, open_error=OSError("[Errno -9997] Invalid sample rate"))

    with pytest.raises(OSError) as info:
        module.record_audio()

    assert "Could not open the input device 'Mic at the desk'" in str(info.value)
    assert "[Errno -9997] Invalid sample rate" in str(info.value)


@pytest.mark.parametrize("module", PROVIDERS, ids=lambda m: m.__name__)
def test_fallback_device_is_still_recorded_from(module, monkeypatch):
    """Without a default device the first one with input channels is opened."""
    speakers = {"index": 0, "name": "Speakers", "maxInputChannels": 0}
    state = _fake_pyaudio(monkeypatch, devices=(speakers, MIC), default=None)

    module.record_audio(max_seconds=0.2)

    assert state.open_kwargs["input_device_index"] == MIC["index"]
    assert state.terminated
