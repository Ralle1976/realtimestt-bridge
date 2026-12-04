"""Behavior of the install and upgrade scripts, run against a copy of the plugin.

HOME points into the sandbox and the plugin is copied there, so neither the
checkout nor the real ~/.claude is touched.
"""

import os
import shutil
import subprocess
import sys

import pytest
from wrapper_tools import REPO_ROOT

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="POSIX bash install scripts are not run on Windows",
)

COMMANDS = (
    "stt-once", "stt-models", "stt-doctor", "stt-arm", "stt-disarm",
    "stt-hotkey-start", "stt-hotkey-stop", "stt-hotkey-status", "stt-record",
)
INSTALLER = REPO_ROOT / "install-stt-commands.sh"


def copy_plugin(target):
    """Copy the scripts of the plugin to target, as an installation holds them."""
    shutil.copytree(
        REPO_ROOT / "commands",
        target / "commands",
        ignore=shutil.ignore_patterns("backup-*"),
    )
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


def installed_commands(home):
    """The command files the scripts put into ~/.claude/commands."""
    commands_dir = home / ".claude" / "commands"
    return {path.name: path for path in commands_dir.iterdir()}


def assert_installed(installed, source, target=None):
    """The command carries the content of source and points at the plugin.

    Where the platform cannot create symlinks, ln -s copies the file instead;
    there the copy has to hold the same content.
    """
    assert installed.read_bytes() == source.read_bytes()
    if installed.is_symlink():
        assert installed.resolve() == (target or source).resolve()


def test_install_links_every_command(sandbox, tmp_path):
    plugin = copy_plugin(tmp_path / "plugin")

    proc = run_script(INSTALLER, sandbox.home, STT_PLUGIN_DIR=str(plugin))

    assert proc.returncode == 0, proc.stderr
    installed = installed_commands(sandbox.home)
    assert set(installed) == {f"{command}.md" for command in COMMANDS}
    for command in COMMANDS:
        assert_installed(installed[f"{command}.md"], plugin / "commands" / f"{command}.md")


def test_install_uses_its_own_dir(sandbox, tmp_path):
    """The plugin directory was hardcoded to the layout of one machine."""
    plugin = copy_plugin(tmp_path / "plugin")
    installer = shutil.copy(REPO_ROOT / "install-stt-commands.sh", plugin)

    proc = run_script(installer, sandbox.home)

    assert proc.returncode == 0, proc.stderr
    installed = installed_commands(sandbox.home)
    assert_installed(installed["stt-models.md"], plugin / "commands" / "stt-models.md")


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
    (plugin / "commands" / "stt-models.md").unlink()

    proc = run_script(INSTALLER, sandbox.home, STT_PLUGIN_DIR=str(plugin))

    assert proc.returncode == 1
    assert not (sandbox.home / ".claude" / "commands").exists()


def test_upgrade_creates_commands_dir(sandbox, tmp_path):
    """The upgrade replaced stt-once.cjs and then died at ln -sf."""
    plugin = copy_plugin(tmp_path / "plugin")

    proc = run_script(
        REPO_ROOT / "upgrade-stt.sh",
        sandbox.home,
        STT_PLUGIN_DIR=str(plugin),
    )

    assert proc.returncode == 0, proc.stderr
    installed = installed_commands(sandbox.home)
    assert_installed(
        installed["stt-once"],
        plugin / "commands" / "stt-once-improved.cjs",
        target=plugin / "commands" / "stt-once.cjs",
    )
    assert (plugin / "commands" / "stt-once.cjs").read_bytes() == (
        plugin / "commands" / "stt-once-improved.cjs"
    ).read_bytes()


def test_upgrade_keeps_a_backup(sandbox, tmp_path):
    """The backup of the replaced command lands next to the plugin."""
    plugin = copy_plugin(tmp_path / "plugin")

    proc = run_script(
        REPO_ROOT / "upgrade-stt.sh",
        sandbox.home,
        STT_PLUGIN_DIR=str(plugin),
    )

    assert proc.returncode == 0, proc.stderr
    backups = list((plugin / "commands").glob("backup-*/stt-once.cjs"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == (REPO_ROOT / "commands" / "stt-once.cjs").read_bytes()
