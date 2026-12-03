"""Behavior of the install and upgrade scripts, run against a copy of the plugin.

HOME points into the sandbox and the plugin is copied there, so neither the
checkout nor the real ~/.claude is touched.
"""

import os
import shutil
import subprocess

import pytest
from wrapper_tools import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")

COMMANDS = ("stt-once", "stt-models", "stt-arm", "stt-disarm")
INSTALLER = REPO_ROOT / "install-stt-commands.sh"
AUTHOR_LAYOUT = ("claude-code-multimodel", "plugins", "realtimestt-bridge")


def copy_plugin(target):
    """Copy the scripts of the plugin to target, as an installation holds them."""
    shutil.copytree(REPO_ROOT / "commands", target / "commands")
    shutil.copytree(REPO_ROOT / "lib", target / "lib")
    for script in REPO_ROOT.glob("*.py"):
        shutil.copy(script, target)
    return target


def run_script(script, home, **env):
    """Run a bash script with HOME set to the sandbox home."""
    environment = {k: v for k, v in os.environ.items() if k != "STT_PLUGIN_DIR"}
    return subprocess.run(
        ["bash", str(script)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env={**environment, "HOME": str(home), **env},
    )


def linked_commands(home):
    """The installed commands and where their symlinks point to."""
    commands_dir = home / ".claude" / "commands"
    return {path.name: path.resolve() for path in commands_dir.iterdir()}


def test_install_links_every_command(sandbox, tmp_path):
    plugin = copy_plugin(tmp_path / "plugin")

    proc = run_script(INSTALLER, sandbox.home, STT_PLUGIN_DIR=str(plugin))

    assert proc.returncode == 0, proc.stderr
    assert linked_commands(sandbox.home) == {
        command: plugin / "commands" / f"{command}.cjs" for command in COMMANDS
    }


def test_install_uses_its_own_dir(sandbox, tmp_path):
    """The plugin directory was hardcoded to the layout of one machine."""
    plugin = copy_plugin(tmp_path / "plugin")
    installer = shutil.copy(REPO_ROOT / "install-stt-commands.sh", plugin)

    proc = run_script(installer, sandbox.home)

    assert proc.returncode == 0, proc.stderr
    assert linked_commands(sandbox.home)["stt-models"] == plugin / "commands" / "stt-models.cjs"


def test_install_stops_on_missing_plugin(sandbox, tmp_path):
    """Dangling symlinks were created before the script failed on chmod."""
    proc = run_script(
        REPO_ROOT / "install-stt-commands.sh",
        sandbox.home,
        STT_PLUGIN_DIR=str(tmp_path / "nowhere"),
    )

    assert proc.returncode == 1
    assert "not found" in proc.stdout
    assert not (sandbox.home / ".claude" / "commands").exists()


def test_install_stops_on_incomplete_plugin(sandbox, tmp_path):
    plugin = copy_plugin(tmp_path / "plugin")
    (plugin / "commands" / "stt-models.cjs").unlink()

    proc = run_script(INSTALLER, sandbox.home, STT_PLUGIN_DIR=str(plugin))

    assert proc.returncode == 1
    assert not (sandbox.home / ".claude" / "commands").exists()


def test_upgrade_creates_commands_dir(sandbox):
    """The upgrade replaced stt-once.cjs and then died at ln -sf."""
    plugin = copy_plugin(sandbox.home.joinpath(*AUTHOR_LAYOUT))

    proc = run_script(REPO_ROOT / "upgrade-stt.sh", sandbox.home)

    assert proc.returncode == 0, proc.stderr
    link = linked_commands(sandbox.home)["stt-once"]
    assert link == plugin / "commands" / "stt-once.cjs"
    assert link.read_bytes() == (plugin / "commands" / "stt-once-improved.cjs").read_bytes()
