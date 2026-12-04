"""Behavior of commands/stt-once.cjs: provider routing, settings, error mapping.

python3 is the fake from wrapper_tools, so no script records audio.
"""

import pytest
from wrapper_tools import REPO_ROOT, requires_node

pytestmark = [pytest.mark.node, requires_node]

PROVIDERS = {
    "fast": "stt_fast_local.py",
    "offline": "stt_fast_local.py",
    "faster-whisper": "stt_fast_local.py",
    "local": "stt_once.py",
    "realtimestt": "stt_once.py",
    "cloud": "stt_cloud.py",
    "openai": "stt_cloud.py",
    "whisper-api": "stt_cloud.py",
}


def test_default_provider_is_fast(node):
    node.use_fake_python()

    result = node.run_json("stt-once.cjs")

    assert node.calls[0]["argv"] == [str(REPO_ROOT / "stt_fast_local.py")]
    assert result["success"] is True
    assert result["transcript"] == "hello from the shim"


@pytest.mark.parametrize("provider, script", sorted(PROVIDERS.items()))
def test_provider_routing(node, provider, script):
    node.use_fake_python()

    node.run_json("stt-once.cjs", {"provider": provider})

    assert node.calls[0]["argv"] == [str(REPO_ROOT / script)]


def _settings(node):
    """The STT_* settings that reached the script, without the runtime path.

    STT_RUNTIME_DIR is always present since the wrappers are isolated per
    test run; it is a location, not a setting of the transcription.
    """
    settings = dict(node.calls[0]["stt_env"])
    settings.pop("STT_RUNTIME_DIR", None)
    return settings


def test_settings_reach_the_script(node):
    node.use_fake_python()

    settings = {
        "language": "en",
        "max_seconds": 30,
        "model": "base",
        "silence_threshold": 1.5,
        "silence_timeout": 3,
    }
    node.run_json("stt-once.cjs", settings)

    assert _settings(node) == {
        "STT_LANGUAGE": "en",
        "STT_MAX_SECONDS": "30",
        "STT_SILENCE_THRESHOLD": "1.5",
        "STT_MODEL": "base",
        "STT_SILENCE_TIMEOUT": "3",
    }


def test_defaults_reach_the_script(node):
    node.use_fake_python()

    node.run_json("stt-once.cjs")

    assert _settings(node) == {
        "STT_LANGUAGE": "",
        "STT_MAX_SECONDS": "60",
        # The default is the number 2, so the wrapper sends "2"; the Python
        # side reads it as the float 2.0.
        "STT_SILENCE_THRESHOLD": "2",
        # No STT_MODEL: the Python side uses the model selected with
        # /stt-models, which the wrapper must not overwrite with a default.
    }


def test_environment_model_is_not_overwritten(node):
    """An STT_MODEL from the environment survives a payload without a model."""
    node.use_fake_python()

    node.run_json("stt-once.cjs", STT_MODEL="small")

    assert node.calls[0]["stt_env"].get("STT_MODEL") == "small"


def test_unknown_provider(node):
    result = node.run_json("stt-once.cjs", {"provider": "carrier-pigeon"})

    assert result["error_type"] == "invalid_provider"
    assert node.calls == []


def test_missing_python(node):
    node.use_path_without_python()

    proc = node.run("stt-once.cjs")

    assert proc.returncode == 1
    assert b'"error_type": "missing"' in proc.stdout


def test_failing_script(node):
    node.use_fake_python("fail")

    result = node.run_json("stt-once.cjs")

    assert result["success"] is False
    assert result["error_type"] == "error"
    assert result["message"] == "boom"


def test_non_json_output(node):
    node.use_fake_python("garbage")

    result = node.run_json("stt-once.cjs")

    assert result["error_type"] == "parse_error"


def test_script_error_is_passed_through(node):
    node.use_fake_python("script-error")

    result = node.run_json("stt-once.cjs")

    assert result["success"] is False
    assert result["error_type"] == "missing_dependency"
    assert result["message"] == "not installed"
