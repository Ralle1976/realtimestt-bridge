"""The calls of the Gemini CLI that stt_gemini.py's transcription makes.

subprocess.run and the PATH lookup of the gemini binary are always replaced:
the gemini binary is never executed.
"""

import os
import subprocess
import tempfile
from types import SimpleNamespace

import pytest

import stt_gemini

AUDIO = b"RIFF" + b"\0" * 2000  # longer than the 1000 bytes main() demands
GEMINI_BIN = "gemini"
PROBE = [GEMINI_BIN, "--version"]
TRANSCRIPTION_COMMAND = [GEMINI_BIN, "-m", "gemini-2.5-pro"]
# The call passes further options (input, encoding, errors); only these are asserted.
TRANSCRIPTION_OPTIONS = {"capture_output": True, "text": True, "timeout": 60}


def _fake_cli(monkeypatch, *outcomes):
    """Replace subprocess.run with a stub answering with `outcomes` (last repeats).

    An outcome is a (returncode, stdout, stderr) tuple or an exception to raise.
    The gemini binary is resolved to "gemini" on PATH, so the CLI is really
    called instead of the call being skipped as a missing dependency.
    Returns one record per call: command, options and the WAV files that existed
    in the temp directory while the CLI was running.
    """
    calls = []

    def run(command, **options):
        outcome = outcomes[min(len(calls), len(outcomes) - 1)]
        names = os.listdir(tempfile.gettempdir())
        wav_files = [name for name in names if name.endswith(".wav")]
        calls.append(SimpleNamespace(command=command, options=options, wav_files=wav_files))
        if isinstance(outcome, BaseException):
            raise outcome
        returncode, stdout, stderr = outcome
        return subprocess.CompletedProcess(command, returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(stt_gemini.shutil, "which", lambda name: GEMINI_BIN)
    monkeypatch.setattr(stt_gemini.subprocess, "run", run)
    return calls


def test_cli_command_line(monkeypatch):
    """The CLI is asked for gemini-2.5-pro with a prompt and captured output."""
    calls = _fake_cli(monkeypatch, (0, "Hallo Welt", ""))

    stt_gemini.transcribe_with_gemini(AUDIO)

    (call,) = calls
    assert call.command == TRANSCRIPTION_COMMAND
    assert "transcri" in call.options["input"].lower()
    assert "Audio file:" in call.options["input"]
    assert {key: call.options[key] for key in TRANSCRIPTION_OPTIONS} == TRANSCRIPTION_OPTIONS


def test_missing_cli_is_reported(monkeypatch):
    """Without a gemini binary on PATH the CLI is not called at all."""
    calls = _fake_cli(monkeypatch, (0, "Hallo Welt", ""))
    monkeypatch.setattr(stt_gemini.shutil, "which", lambda name: None)

    result = stt_gemini.transcribe_with_gemini(AUDIO)

    assert result["success"] is False
    assert result["error"] == "missing_dependencies"
    assert result["retryable"] is False
    assert calls == []


@pytest.mark.parametrize(("language", "in_prompt"), [("de", True), (None, False)])
def test_language_hint_in_prompt(monkeypatch, language, in_prompt):
    """The language ends up in the prompt; without one nothing is suggested."""
    calls = _fake_cli(monkeypatch, (0, "Hallo Welt", ""))

    stt_gemini.transcribe_with_gemini(AUDIO, language)

    assert (" in de" in calls[0].options["input"]) is in_prompt


def test_transcript_is_returned(monkeypatch):
    """A successful CLI call yields the stripped transcript."""
    _fake_cli(monkeypatch, (0, "  Hallo Welt \n", ""))

    result = stt_gemini.transcribe_with_gemini(AUDIO)

    assert result["success"] is True
    assert result["transcript"] == "Hallo Welt"
    assert result["provider"] == "gemini"
    assert result["processing_time"] >= 0


@pytest.mark.parametrize("stdout", ["[NO_SPEECH]", "[NO_SPEECH]\n", "", "   \n"])
def test_no_speech_marker_is_reported(monkeypatch, stdout):
    """The [NO_SPEECH] marker and an empty answer both mean no speech."""
    _fake_cli(monkeypatch, (0, stdout, ""))

    result = stt_gemini.transcribe_with_gemini(AUDIO)

    assert result["success"] is False
    assert result["error"] == "no_speech"
    assert "No clear speech" in result["message"]


@pytest.mark.parametrize(
    ("stderr", "code", "fragment"),
    [
        ("Error: not logged in. Run gemini auth login", "auth", "auth login"),
        ("authentication required", "auth", "not authenticated"),
        ("User rate limit exceeded, try later", "limit", "rate limit"),
        ("Usage error: unknown flag -m", "cli_error", "unknown flag -m"),
        ("", "cli_error", "Gemini CLI error: "),
    ],
    ids=["login", "auth", "rate-limit", "usage", "no-stderr"],
)
def test_cli_failure_is_classified(monkeypatch, stderr, code, fragment):
    """The CLI's stderr decides between auth, rate limit and a generic CLI error."""
    _fake_cli(monkeypatch, (1, "", stderr))

    result = stt_gemini.transcribe_with_gemini(AUDIO)

    assert result["success"] is False
    assert result["error"] == code
    assert result["retryable"] is False
    assert fragment in result["message"]


def test_cli_timeout_is_reported(monkeypatch):
    """A hanging CLI call ends in a timeout error, not an endless wait."""
    _fake_cli(monkeypatch, subprocess.TimeoutExpired(["gemini"], 60))

    result = stt_gemini.transcribe_with_gemini(AUDIO)

    assert result["success"] is False
    assert result["error"] == "timeout"
    assert "timed out" in result["message"]


def test_cli_crash_is_reported(monkeypatch):
    """An exception from the CLI call is turned into JSON instead of a traceback."""
    _fake_cli(monkeypatch, OSError("exec format error"))

    result = stt_gemini.transcribe_with_gemini(AUDIO)

    assert result["success"] is False
    assert result["error"] == "error"
    assert "exec format error" in result["message"]


@pytest.mark.parametrize(
    "outcome",
    [
        (0, "Hallo Welt", ""),
        (1, "", "boom"),
        subprocess.TimeoutExpired(["gemini"], 60),
        OSError("broken"),
    ],
    ids=["success", "cli-error", "timeout", "crash"],
)
def test_temp_wav_is_removed(monkeypatch, sandbox, outcome):
    """The recorded WAV exists while the CLI runs and is deleted afterwards."""
    calls = _fake_cli(monkeypatch, outcome)

    stt_gemini.transcribe_with_gemini(AUDIO)

    assert len(calls[0].wav_files) == 1
    assert list(sandbox.root.glob("tmp*.wav")) == []
