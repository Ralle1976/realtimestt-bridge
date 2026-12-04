"""/stt-doctor: one report of everything a recording needs, before the user speaks.

Each check says what it found and, when it failed, what to do about it. The
report's `success` answers only the question asked: is the requested provider
ready? Packages are probed through a stand-in, the microphone through the
PyAudio fake of the microphone tests.
"""

import importlib.abc
import importlib.util
import json
import sys
import types

import pytest
from test_stt_microphone import DEFAULT_DEVICE, LOUD, _PyAudio

import stt_doctor

KEY = "sk-" + "not" + "-a" + "-real" + "-key"


def entry(report, identifier):
    """The one check with this id."""
    return next(item for item in report["checks"] if item["id"] == identifier)


def stub_probes(monkeypatch, **answers):
    """Make probe_module answer from a table: module name -> status, or (status, detail).

    A module that is not in the table is importable.
    """
    table = {
        name: answer if isinstance(answer, tuple) else (answer, None)
        for name, answer in answers.items()
    }
    monkeypatch.setattr(stt_doctor, "probe_module", lambda name: table.get(name, ("ok", None)))


def use_pyaudio(monkeypatch, devices=(DEFAULT_DEVICE,), chunks=(LOUD,), **behavior):
    """A pyaudio stand-in with these devices; returns the PyAudio it hands out.

    The default input device is the first of them that can record.
    """
    default = next((device for device in devices if device["maxInputChannels"] > 0), None)
    audio = _PyAudio(devices, default, chunks, behavior.get("open_error"))

    def start():
        if behavior.get("start_error") is not None:
            raise behavior["start_error"]
        return audio

    module = types.ModuleType("pyaudio")
    module.paInt16 = 8
    module.PyAudio = start
    monkeypatch.setitem(sys.modules, "pyaudio", module)
    return audio


def ready_machine(monkeypatch, **microphone):
    """Everything a recording needs is there; `microphone` shapes its input."""
    stub_probes(monkeypatch)
    monkeypatch.setattr(stt_doctor, "check_model_downloaded", lambda model: None)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    return use_pyaudio(monkeypatch, **microphone)


def install_module(monkeypatch, name, at_import):
    """Make `name` importable through a loader that runs `at_import`."""
    class Loader(importlib.abc.Loader):
        def create_module(self, spec):
            return None

        def exec_module(self, module):
            at_import()

    class Finder(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == name:
                return importlib.util.spec_from_loader(fullname, Loader())
            return None

    monkeypatch.setattr(sys, "meta_path", [Finder(), *sys.meta_path])


def test_probe_separates_missing_from_broken(monkeypatch, tmp_path):
    def broken():
        raise OSError("DLL load failed while importing _portaudio")

    install_module(monkeypatch, "stt_doctor_broken", broken)
    monkeypatch.setitem(sys.modules, "stt_doctor_blocked", None)
    (tmp_path / "stt_doctor_leftover").mkdir()  # what an uninstall leaves behind
    monkeypatch.syspath_prepend(str(tmp_path))

    assert stt_doctor.probe_module("json") == ("ok", None)
    assert stt_doctor.probe_module("stt_doctor_not_installed_anywhere") == ("missing", None)
    assert stt_doctor.probe_module("stt_doctor_blocked") == ("missing", None)
    assert stt_doctor.probe_module("stt_doctor_leftover") == ("missing", None)
    assert stt_doctor.probe_module("stt_doctor_broken") == (
        "broken", "OSError: DLL load failed while importing _portaudio"
    )


def test_healthy_machine_is_ready_for_every_provider(monkeypatch):
    audio = ready_machine(monkeypatch)

    report = stt_doctor.run_doctor("fast")

    assert report["success"] is True
    assert report["ready"] == {name: True for name in ("fast", "local", "cloud", "hotkey")}
    assert report["fixes"] == []
    assert [item["status"] for item in report["checks"]] == ["ok"] * len(report["checks"])
    assert KEY not in json.dumps(report)
    assert audio.open_kwargs is None  # nothing was recorded
    assert audio.terminated


def test_every_provider_only_needs_checks_the_report_has(monkeypatch):
    ready_machine(monkeypatch)

    report = stt_doctor.run_doctor("hotkey")

    assert set(stt_doctor.NEEDS) == set(stt_doctor.PROVIDERS)
    assert {needed for ids in stt_doctor.NEEDS.values() for needed in ids} <= {
        item["id"] for item in report["checks"]
    }


def test_the_answer_is_about_the_provider_that_was_asked_for(monkeypatch):
    """What another provider lacks is reported, but it does not fail this one."""
    ready_machine(monkeypatch)
    stub_probes(monkeypatch, openai="missing")

    fast = stt_doctor.run_doctor("fast")
    cloud = stt_doctor.run_doctor("cloud")

    assert fast["success"] is True
    assert fast["ready"] == {"fast": True, "local": True, "cloud": False, "hotkey": True}
    assert entry(fast, "packages_cloud")["status"] == "warn"
    assert entry(fast, "packages_cloud")["message"].endswith("(not needed for the fast provider)")
    assert cloud["success"] is False
    assert entry(cloud, "packages_cloud")["status"] == "fail"
    assert cloud["fixes"] == [f'"{sys.executable}" -m pip install openai']


def test_fixes_are_only_those_of_the_asked_provider(monkeypatch):
    """No model in the cache and no API key: each provider is told about its own."""
    stub_probes(monkeypatch)
    use_pyaudio(monkeypatch)

    fast = stt_doctor.run_doctor("fast")
    cloud = stt_doctor.run_doctor("cloud")

    assert fast["fixes"] == ['/stt-models {"action": "download", "model": "tiny"}']
    assert len(cloud["fixes"]) == 1
    assert "OPENAI_API_KEY" in cloud["fixes"][0]
    assert entry(cloud, "model")["status"] == "warn"


@pytest.mark.parametrize(
    "version, status", [((3, 8, 2), "warn"), ((3, 9, 0), "ok"), ((3, 12, 1), "ok")]
)
def test_python_check(version, status):
    result = stt_doctor.check_python(version)

    assert result["id"] == "python"
    assert result["status"] == status
    assert result["executable"] == sys.executable
    assert ("fix" in result) == (status == "warn")


def test_package_check_names_the_interpreter_in_its_fix(monkeypatch):
    stub_probes(monkeypatch, faster_whisper="missing")

    result = stt_doctor.check_packages("fast")

    assert result["id"] == "packages_fast"
    assert result["status"] == "fail"
    assert result["message"] == "Missing packages: faster-whisper."
    assert result["fix"] == f'"{sys.executable}" -m pip install faster-whisper'


def test_package_check_reports_a_package_that_does_not_import(monkeypatch):
    detail = "OSError: DLL load failed while importing _portaudio"
    stub_probes(monkeypatch, pyaudio=("broken", detail))

    result = stt_doctor.check_packages("cloud")

    assert result["status"] == "fail"
    assert result["message"] == f"Installed, but not importable: pyaudio ({detail})."
    reinstall = f'"{sys.executable}" -m pip install --force-reinstall'
    assert result["fix"] == f"{reinstall} --no-cache-dir pyaudio"


def test_model_check_reports_an_unknown_model(monkeypatch):
    monkeypatch.setenv("STT_MODEL", "bad;model")

    result = stt_doctor.check_model()

    assert result["status"] == "fail"
    assert result["message"] == (
        "Invalid model 'bad;model'. Use: tiny, base, small, medium, large-v3, "
        "distil-de, distil-en, distil-large, turbo"
    )


def test_model_check_names_the_download(monkeypatch):
    """Nothing is in the sandbox's cache, so the default model is the one to download."""
    result = stt_doctor.check_model()

    assert result["status"] == "fail"
    assert result["model"] == "tiny"
    assert result["message"] == "Model 'tiny' is not downloaded."
    assert result["fix"] == '/stt-models {"action": "download", "model": "tiny"}'


def test_api_key_check_never_shows_the_key(monkeypatch):
    assert stt_doctor.check_api_key()["status"] == "fail"  # the sandbox has no key

    monkeypatch.setenv("OPENAI_API_KEY", KEY)

    result = stt_doctor.check_api_key()
    assert result["status"] == "ok"
    assert KEY not in json.dumps(result)


def test_run_doctor_refuses_what_it_cannot_check(monkeypatch):
    ready_machine(monkeypatch)

    with pytest.raises(ValueError, match="Unknown provider 'openai'"):
        stt_doctor.run_doctor("openai")
    for seconds in (-1, 11, "soon"):
        with pytest.raises(ValueError, match="level"):
            stt_doctor.run_doctor("fast", seconds)


def test_main_keeps_what_a_check_prints_off_stdout(capsys, monkeypatch):
    ready_machine(monkeypatch)

    def chatty(model):
        print("noise from a package")

    monkeypatch.setattr(stt_doctor, "check_model_downloaded", chatty)
    monkeypatch.setenv("STT_DOCTOR_PROVIDER", "CLOUD")
    monkeypatch.setenv("STT_DOCTOR_LEVEL_SECONDS", "1")

    stt_doctor.main()

    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert captured.out.count("\n") == 1
    assert report["provider"] == "cloud"
    assert report["success"] is True
    assert "noise from a package" in captured.err


@pytest.mark.parametrize("variable, value", [
    ("STT_DOCTOR_PROVIDER", "openai"),
    ("STT_DOCTOR_LEVEL_SECONDS", "-1"),
    ("STT_DOCTOR_LEVEL_SECONDS", "11"),
    ("STT_DOCTOR_LEVEL_SECONDS", "soon"),
])
def test_main_answers_invalid_input_as_json(capsys, monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)

    stt_doctor.main()

    report = json.loads(capsys.readouterr().out)
    assert report["success"] is False
    assert report["error"] == "invalid_input"
    assert value in report["message"]


def test_main_answers_a_crashing_check_as_json(capsys, monkeypatch):
    def crash(provider, level_seconds):
        raise KeyError("index")

    monkeypatch.setattr(stt_doctor, "run_doctor", crash)

    stt_doctor.main()

    report = json.loads(capsys.readouterr().out)
    assert report["success"] is False
    assert report["error"] == "error"
    assert "KeyError('index')" in report["message"]
