"""
STT microphone.

Shared by the transcribing scripts and /stt-doctor: which device is recorded
from, the format the stream is opened with and the level that counts as
speech. Because the doctor measures with the threshold the recorder uses, a
level it reports as "quiet" is one /stt-once does not hear as speech.
"""

import math
from typing import Optional

from stt_common import calculate_rms

CHUNK = 1024  # frames per read
CHANNELS = 1
RATE = 16000
# RMS above this counts as speech: -36 dBFS, above room noise, within reach of a voice
SILENCE_RMS_THRESHOLD = 500


def input_devices(audio) -> list:
    """The devices that can record, in the order PortAudio lists them."""
    devices = []
    for index in range(audio.get_device_count()):
        try:
            info = audio.get_device_info_by_index(index)
        except OSError:
            continue  # unplugged while being enumerated
        if info["maxInputChannels"] > 0:
            devices.append(info)
    return devices


def select_input_device(audio) -> dict:
    """The default input device, else the first one that can record."""
    try:
        return audio.get_default_input_device_info()
    except OSError as exc:
        devices = input_devices(audio)
        if devices:
            return devices[0]
        raise RuntimeError("No audio input device found") from exc


def open_recording_stream(audio, device, sample_format):
    """Open `device` for the format every provider records in."""
    try:
        return audio.open(
            format=sample_format,
            channels=CHANNELS,
            rate=RATE,
            input=True,
            input_device_index=device["index"],
            frames_per_buffer=CHUNK
        )
    except OSError as exc:
        name = device.get("name") or f"index {device['index']}"
        raise OSError(f"Could not open the input device '{name}': {exc}") from exc


def measure_level(audio, device, sample_format, seconds: float) -> dict:
    """The peak input level over `seconds`, judged with the recorder's threshold."""
    stream = open_recording_stream(audio, device, sample_format)
    peak_rms = 0.0
    frames_read = 0
    try:
        for _ in range(max(1, math.ceil(seconds * RATE / CHUNK))):
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames_read += len(data) // 2
            peak_rms = max(peak_rms, calculate_rms(data))
    finally:
        try:
            stream.stop_stream()
        finally:
            stream.close()

    return {
        "seconds": round(frames_read / RATE, 2),
        "peak_rms": round(peak_rms, 1),
        "peak_dbfs": dbfs(peak_rms),
        "verdict": level_verdict(peak_rms),
    }


def dbfs(rms: float) -> Optional[float]:
    """The level in dBFS; digital silence has no logarithm."""
    if rms <= 0:
        return None
    return round(20 * math.log10(rms / 32768), 1)


def level_verdict(peak_rms: float) -> str:
    """What the recorder makes of this peak: nothing, nothing audible, speech."""
    if peak_rms <= 0:
        return "silent"
    if peak_rms <= SILENCE_RMS_THRESHOLD:
        return "quiet"
    return "signal"
