"""
/stt-doctor: is this machine ready to record with a provider?

A recording needs a Python, packages, a microphone and, for two of the
providers, a model or an API key. Each of these can be missing in its own
way, and up to now the user learned that one at a time, each after a command
had already asked them to speak. The doctor checks all of them at once and
says for each what to do about it.

The microphone is only opened for the level measurement the caller asks for;
what it hears is measured and dropped, not kept.
"""

import contextlib
import importlib
import importlib.util
import json
import os
import sys

from stt_common import RECORDING_PACKAGES
from stt_fast_local import DEFAULT_MODEL, MODEL_MAPPING
from stt_microphone import (
    SILENCE_RMS_THRESHOLD,
    dbfs,
    input_devices,
    measure_level,
    select_input_device,
)
from stt_model_cache import check_model_downloaded, resolve_model

PROVIDERS = ("fast", "local", "cloud", "hotkey")
MAX_LEVEL_SECONDS = 10.0

# (module, pip name) of the packages each provider imports
PACKAGES = {
    "fast": (("pyaudio", "pyaudio"), ("faster_whisper", "faster-whisper")),
    "cloud": (("pyaudio", "pyaudio"), ("openai", "openai")),
    "local": (("RealtimeSTT", "RealtimeSTT"),),
    "hotkey": RECORDING_PACKAGES,
}

# The checks each provider needs before it can record
NEEDS = {
    "fast": ("python", "packages_fast", "model", "microphone"),
    "local": ("python", "packages_local", "microphone"),
    "cloud": ("python", "packages_cloud", "microphone", "api_key"),
    "hotkey": ("python", "packages_hotkey", "model", "microphone"),
}


def probe_module(name):
    """Whether a package is importable, which is more than being installed.

    A package with a native part can be on disk and still fail to load; its
    error text is the detail. What an uninstall leaves behind, an empty
    directory, still imports: that is not an installation.
    """
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        spec = None  # blocked in sys.modules: as good as not installed
    if spec is None:
        return "missing", None
    try:
        module = importlib.import_module(name)
    except Exception as exc:
        return "broken", f"{type(exc).__name__}: {exc}"
    if getattr(module, "__file__", None) is None:
        return "missing", None  # a namespace package: the directory is there, the files are not
    return "ok", None


def check(identifier, status, message, fix=None, **details):
    """One line of the report: what was found and, if it failed, what to do."""
    result = {"id": identifier, "status": status, "message": message}
    if fix:
        result["fix"] = fix
    result.update(details)
    return result


def check_python(version=None) -> dict:
    """The interpreter every command starts; below 3.9 nothing here is tested."""
    version = version or sys.version_info
    number = ".".join(str(part) for part in version[:3])
    if version < (3, 9):
        return check(
            "python", "warn",
            f"Python {number} is older than this plugin is tested with (3.9 and newer).",
            fix="Install Python 3.9 or newer and set STT_PYTHON to its executable.",
            executable=sys.executable,
        )
    return check("python", "ok", f"Python {number}.", executable=sys.executable)


def check_packages(provider, probe=None) -> dict:
    """The packages one provider imports, each tried rather than looked up."""
    probed = {package: (probe or probe_module)(module) for module, package in PACKAGES[provider]}
    missing = [package for package, (status, _) in probed.items() if status == "missing"]
    broken = [package for package, (status, _) in probed.items() if status == "broken"]
    identifier = f"packages_{provider}"
    if missing:
        return check(
            identifier, "fail", f"Missing packages: {', '.join(missing)}.",
            fix=f'"{sys.executable}" -m pip install {" ".join(missing)}',
            missing=missing,
        )
    if broken:
        reasons = "; ".join(f"{package} ({probed[package][1]})" for package in broken)
        reinstall = f'"{sys.executable}" -m pip install --force-reinstall --no-cache-dir'
        return check(
            identifier, "fail", f"Installed, but not importable: {reasons}.",
            fix=f"{reinstall} {' '.join(broken)}",
            broken=broken,
        )
    return check(identifier, "ok", f"All packages of the {provider} provider are importable.")


def check_model() -> dict:
    """The model /stt-once and the hotkey daemon would load, before either needs it."""
    model = resolve_model(MODEL_MAPPING, DEFAULT_MODEL)
    if model not in MODEL_MAPPING:
        return check(
            "model", "fail", f"Invalid model '{model}'. Use: {', '.join(MODEL_MAPPING)}",
            fix="Set STT_MODEL to one of these names, or unset it to use the model selected "
                "with /stt-models.",
            model=model,
        )
    not_downloaded = check_model_downloaded(model)
    if not_downloaded:
        return check(
            "model", "fail", f"Model '{model}' is not downloaded.",
            fix=f'/stt-models {{"action": "download", "model": "{model}"}}',
            model=model,
        )
    return check("model", "ok", f"Model '{model}' is downloaded.", model=model)


def check_microphone(level_seconds=0.0, probe=None) -> dict:
    """Whether there is a device to record from and, when asked, how loud it is."""
    if (probe or probe_module)("pyaudio")[0] != "ok":
        if level_seconds > 0:
            # A level was asked for; answering without one must not pass as a check.
            return check(
                "microphone", "fail",
                "Not measured: the level is measured with pyaudio, which is not importable.",
                fix=f'"{sys.executable}" -m pip install pyaudio',
            )
        return check("microphone", "skip",
                     "Not checked: pyaudio is not importable, so no device can be listed.")
    import pyaudio

    try:
        audio = pyaudio.PyAudio()
    except Exception as exc:
        return check(
            "microphone", "fail", f"PortAudio could not be started: {exc}",
            fix="Install pyaudio again; on Linux it needs the PortAudio headers (see the README)."
        )
    try:
        try:
            device = select_input_device(audio)
        except RuntimeError as exc:
            return check("microphone", "fail", f"{exc}.",
                         fix="Connect a microphone, or enable the built-in one, then run the "
                             "check again.")
        name = device.get("name") or f"index {device['index']}"
        label = f"{name} ({device['index']})"
        found = {"device": label, "input_devices": len(input_devices(audio))}
        if level_seconds <= 0:
            return check(
                "microphone", "ok",
                f"Microphone {found['device']} is available; its level was not measured.", **found,
            )
        try:
            level = measure_level(audio, device, pyaudio.paInt16, level_seconds)
        except OSError as exc:
            return check(
                "microphone", "fail", str(exc),
                fix="Another app may be using the microphone on its own, or the device does not "
                    "record in the format the plugin needs (16 kHz, mono). Close that app or "
                    "choose another default input device.", **found,
            )
        level = {key: level[key] for key in ("seconds", "peak_dbfs", "verdict")}
        return level_check(level, **found)
    finally:
        audio.terminate()


def level_check(level, **details) -> dict:
    """The measured level, judged with the threshold the recorder uses."""
    microphone = f"Microphone {details['device']}"
    peak = level["peak_dbfs"]
    if level["verdict"] == "signal":
        return check("microphone", "ok", f"{microphone} picks up sound: peak {peak} dBFS.",
                     level=level, **details)
    if level["verdict"] == "quiet":
        message = (f"{microphone} stays below the level that counts as speech: peak {peak} dBFS, "
                   f"speech starts at {dbfs(SILENCE_RMS_THRESHOLD)} dBFS.")
        fix = ("Run the check again and speak normally while it is measured. If the level stays "
               "low, speak louder, move closer to the microphone, or raise its input level in the "
               "sound settings.")
    else:
        message = f"{microphone} delivers digital silence: muted, or not allowed for this app."
        fix = ("Unmute the microphone in the sound settings and let the terminal use it. "
               "Then run the check again.")
    return check("microphone", "fail", message, fix=fix, level=level, **details)


def check_api_key() -> dict:
    """Whether OPENAI_API_KEY is set; its value never leaves the environment."""
    if (os.getenv("OPENAI_API_KEY") or "").strip():
        return check("api_key", "ok", "OPENAI_API_KEY is set.")
    return check(
        "api_key", "fail", "OPENAI_API_KEY is not set.",
        fix="Set OPENAI_API_KEY in the environment Claude Code is started from, and restart it. "
            "Keep the key out of the chat."
    )


def run_doctor(provider="fast", level_seconds=0.0) -> dict:
    """The report: every check, which provider is ready, and what to do next."""
    if provider not in PROVIDERS:
        raise ValueError(f"Unknown provider '{provider}'. Available: {', '.join(PROVIDERS)}")
    in_range = isinstance(level_seconds, (int, float)) and 0 <= level_seconds <= MAX_LEVEL_SECONDS
    if not in_range:
        raise ValueError(
            f"Invalid level seconds {level_seconds!r}: expected 0 to {MAX_LEVEL_SECONDS}."
        )

    checks = [
        check_python(),
        *(check_packages(name) for name in PROVIDERS),
        check_model(),
        check_microphone(level_seconds),
        check_api_key(),
    ]
    by_id = {entry["id"]: entry for entry in checks}
    ready = {
        name: all(by_id[needed]["status"] != "fail" for needed in needed_ids)
        for name, needed_ids in NEEDS.items()
    }
    for entry in checks:
        # Worth knowing, but not the failure of the provider that was asked about
        if entry["status"] == "fail" and entry["id"] not in NEEDS[provider]:
            entry["status"] = "warn"
            entry["message"] += f" (not needed for the {provider} provider)"
    return {
        "success": ready[provider],
        "provider": provider,
        "ready": ready,
        "checks": checks,
        "fixes": [entry["fix"] for entry in checks if entry["status"] == "fail" and "fix" in entry],
    }


def level_seconds_from_env() -> float:
    """STT_DOCTOR_LEVEL_SECONDS as a number; unset means no measurement."""
    raw = (os.getenv("STT_DOCTOR_LEVEL_SECONDS") or "").strip()
    if not raw:
        return 0.0
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"Invalid STT_DOCTOR_LEVEL_SECONDS: '{raw}'") from None


def main():
    """Answer the report as JSON: the command that diagnoses must not crash."""
    try:
        # Whatever a package prints at import goes to stderr; stdout carries the report.
        with contextlib.redirect_stdout(sys.stderr):
            provider = (os.getenv("STT_DOCTOR_PROVIDER") or "fast").strip().lower()
            report = run_doctor(provider, level_seconds_from_env())
    except ValueError as exc:
        report = {"success": False, "error": "invalid_input", "message": str(exc),
                  "retryable": False}
    except Exception as exc:
        report = {"success": False, "error": "error",
                  "message": f"The check itself failed: {exc!r}", "retryable": False}
    print(json.dumps(report))


if __name__ == "__main__":
    main()
