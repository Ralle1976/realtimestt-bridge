#!/usr/bin/env bash

#
# Install STT Commands for Claude Code
#
# Claude Code reads slash commands as flat .md files from ~/.claude/commands/.
# The wrappers in commands/*.cjs are what those .md commands run.
#

set -euo pipefail

# The directory of this script is the plugin, unless STT_PLUGIN_DIR says otherwise
PLUGIN_DIR="${STT_PLUGIN_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
COMMANDS_DIR="$HOME/.claude/commands"

COMMANDS="stt-once stt-models stt-doctor stt-arm stt-disarm stt-hotkey-start stt-hotkey-stop stt-hotkey-status stt-record"

echo "=== RealtimeSTT Bridge - Install Commands ==="
echo ""

# Check that every command exists before anything is touched
for command in $COMMANDS; do
  if [ ! -f "$PLUGIN_DIR/commands/$command.md" ] || [ ! -f "$PLUGIN_DIR/commands/$command.cjs" ]; then
    echo "Error: Plugin directory not found or incomplete: $PLUGIN_DIR"
    echo "Set STT_PLUGIN_DIR to the directory of the plugin."
    exit 1
  fi
done

# Create commands directory if needed
mkdir -p "$COMMANDS_DIR"

# Create symlinks. The .md file is the slash command, the .cjs file is what it runs.
echo "Creating command symlinks..."
for command in $COMMANDS; do
  ln -sf "$PLUGIN_DIR/commands/$command.md" "$COMMANDS_DIR/$command.md"
  echo "  /$command -> $command.md"
done

echo ""

# Make scripts executable
chmod +x "$PLUGIN_DIR/commands/"*.cjs
chmod +x "$PLUGIN_DIR/"*.py
echo "Made scripts executable."

echo ""
echo "=== Installation Complete ==="
echo ""
echo "Available commands:"
echo "  /stt-once {}           - Single speech recognition"
echo "  /stt-models {}         - Download, select and remove models"
echo "  /stt-doctor {}         - Check whether this machine is ready to record"
echo "  /stt-arm {}            - Start continuous listening"
echo "  /stt-disarm {}         - Stop continuous listening"
echo "  /stt-hotkey-start {}   - Start the hotkey daemon"
echo "  /stt-hotkey-stop {}    - Stop the hotkey daemon"
echo "  /stt-hotkey-status {}  - State of the hotkey daemon"
echo "  /stt-record {}         - Start/stop a hotkey recording"
echo ""
echo "Install dependencies:"
echo "  pip install faster-whisper pyaudio"
echo "  pip install RealtimeSTT            # only for /stt-arm"
echo "  pip install faster-whisper sounddevice  # only for the hotkey daemon"
echo ""
echo "Restart Claude Code to use the commands."
