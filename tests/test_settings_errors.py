"""A number setting that is not a number ends as one JSON document, not a traceback.

The wrappers parse stdout, so a Python traceback is no answer. Recording must
not start at all with a broken setting.
"""

import json
import sys
from types import SimpleNamespace

import pytest

import stt_cloud
import stt_fast_local
import stt_gemini
import stt_once

RECORDING_SCRIPTS = [stt_cloud, stt_fast_local, stt_gemini]
SETTINGS = [("STT_MAX_SECONDS", "abc"), ("STT_SILENCE_THRESHOLD", "loud")]


def refuse(**_kwargs):
    pytest.fail("recording must not start with a broken setting")


@pytest.mark.parametrize("script", RECORDING_SCRIPTS, ids=lambda script: script.__name__)
@pytest.mark.parametrize(("name", "value"), SETTINGS)
def test_bad_setting_is_a_json_error(monkeypatch, capsys, script, name, value):
    monkeypatch.setattr(script, "check_dependencies", lambda: None)
    monkeypatch.setattr(script, "record_audio", refuse)
    monkeypatch.setenv(name, value)

    script.main()

    payload = json.loads(capsys.readouterr().out)
    assert payload["success"] is False
    assert payload["error"] == "invalid_config"
    assert payload["retryable"] is False
    # The message names the setting that was refused.
    assert name in payload["message"]


@pytest.mark.parametrize(
    ("name", "value"),
    [("STT_MAX_SECONDS", "abc"), ("STT_SILENCE_TIMEOUT", "loud")],
)
def test_once_bad_setting_is_a_json_error(monkeypatch, capsys, name, value):
    monkeypatch.setitem(sys.modules, "RealtimeSTT", SimpleNamespace(AudioToTextRecorder=refuse))
    monkeypatch.setenv(name, value)

    stt_once.main()

    payload = json.loads(capsys.readouterr().out)
    assert payload["success"] is False
    assert payload["error"] == "invalid_config"
    assert payload["retryable"] is False
    # The message names the setting that was refused.
    assert name in payload["message"]
