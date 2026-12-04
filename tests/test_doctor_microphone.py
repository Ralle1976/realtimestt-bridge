"""The microphone check of /stt-doctor: is there a device, and does it hear anything.

The level is judged with the threshold the recorder uses to notice speech.
"""

import sys

import pytest
from test_stt_doctor import entry, ready_machine, stub_probes
from test_stt_microphone import FAINT, LOUD, SILENT, SPEAKERS

import stt_doctor
from stt_microphone import SILENCE_RMS_THRESHOLD, dbfs

DEVICE = "Mic at the desk (3)"


def test_microphone_is_listed_not_opened(monkeypatch):
    audio = ready_machine(monkeypatch)

    result = stt_doctor.check_microphone()

    assert result["status"] == "ok"
    assert result["message"] == f"Microphone {DEVICE} is available; its level was not measured."
    assert result["device"] == DEVICE
    assert result["input_devices"] == 1
    assert "level" not in result
    assert audio.open_kwargs is None
    assert audio.terminated


def test_microphone_is_not_checked_without_pyaudio(monkeypatch):
    """The hotkey daemon records with sounddevice, so it does not wait for pyaudio."""
    stub_probes(monkeypatch, pyaudio="missing")
    monkeypatch.setattr(stt_doctor, "check_model_downloaded", lambda model: None)

    result = stt_doctor.check_microphone()
    report = stt_doctor.run_doctor("hotkey")

    assert result["status"] == "skip"
    assert result["message"] == (
        "Not checked: pyaudio is not importable, so no device can be listed."
    )
    assert report["ready"]["hotkey"] is True


def test_a_level_that_cannot_be_measured_is_not_passed_over(monkeypatch):
    """Asked for a level and given none: a failed check, with the way out."""
    stub_probes(monkeypatch, pyaudio="missing")

    result = stt_doctor.check_microphone(3)

    assert result["status"] == "fail"
    assert result["message"] == (
        "Not measured: the level is measured with pyaudio, which is not importable."
    )
    assert result["fix"] == f'"{sys.executable}" -m pip install pyaudio'


def test_microphone_check_fails_without_an_input_device(monkeypatch):
    audio = ready_machine(monkeypatch, devices=(SPEAKERS,))

    result = stt_doctor.check_microphone()

    assert result["status"] == "fail"
    assert result["message"] == "No audio input device found."
    assert "Connect a microphone" in result["fix"]
    assert audio.open_kwargs is None
    assert audio.terminated


def test_microphone_check_fails_when_portaudio_does_not_start(monkeypatch):
    reason = "[Errno -9996] Invalid number of channels"
    ready_machine(monkeypatch, start_error=OSError(reason))

    result = stt_doctor.check_microphone()

    assert result["status"] == "fail"
    assert result["message"] == f"PortAudio could not be started: {reason}"


@pytest.mark.parametrize(
    "chunk, status, verdict, peak",
    [
        (LOUD, "ok", "signal", -6.2),
        (FAINT, "fail", "quiet", -56.3),
        (SILENT, "fail", "silent", None),
    ],
)
def test_level_is_judged_like_the_recorder_judges(monkeypatch, chunk, status, verdict, peak):
    ready_machine(monkeypatch, chunks=(chunk,))

    result = stt_doctor.check_microphone(1.6)

    assert result["status"] == status
    assert result["level"] == {
        "seconds": 1.6,
        "peak_dbfs": peak,
        "verdict": verdict,
    }
    assert ("fix" in result) == (status == "fail")


def test_quiet_microphone_is_told_what_would_count_as_speech(monkeypatch):
    ready_machine(monkeypatch, chunks=(FAINT,))

    result = stt_doctor.check_microphone(0.5)

    assert result["message"] == (
        f"Microphone {DEVICE} stays below the level that counts as speech: "
        f"peak -56.3 dBFS, speech starts at {dbfs(SILENCE_RMS_THRESHOLD)} dBFS."
    )


def test_silent_microphone_is_told_what_to_look_at(monkeypatch):
    ready_machine(monkeypatch, chunks=(SILENT,))

    result = stt_doctor.check_microphone(0.5)

    assert result["message"] == (
        f"Microphone {DEVICE} delivers digital silence: muted, or not allowed for this app."
    )
    assert "Unmute" in result["fix"]


def test_level_measurement_names_a_device_that_cannot_be_opened(monkeypatch):
    reason = "[Errno -9997] Invalid sample rate"
    audio = ready_machine(monkeypatch, open_error=OSError(reason))

    result = stt_doctor.check_microphone(1)

    assert result["status"] == "fail"
    assert result["message"] == f"Could not open the input device 'Mic at the desk': {reason}"
    assert audio.terminated


def test_level_measurement_is_part_of_the_report(monkeypatch):
    ready_machine(monkeypatch, chunks=(FAINT,))

    report = stt_doctor.run_doctor("fast", 0.5)

    assert report["success"] is False
    assert entry(report, "microphone")["level"]["verdict"] == "quiet"
    assert report["fixes"] == [entry(report, "microphone")["fix"]]
