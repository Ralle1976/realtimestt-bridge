#!/usr/bin/env bash

#
# Install STT Commands for Claude Code
#

set -euo pipefail

# The directory of this script is the plugin, unless STT_PLUGIN_DIR says otherwise
PLUGIN_DIR="${STT_PLUGIN_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
COMMANDS_DIR="$HOME/.claude/commands"

echo "=== RealtimeSTT Bridge - Install Commands ==="
echo ""

# Check that every command exists before anything is touched
for command in stt-once stt-models stt-arm stt-disarm; do
  if [ ! -f "$PLUGIN_DIR/commands/$command.cjs" ]; then
    echo "Error: Plugin directory not found or incomplete: $PLUGIN_DIR"
    echo "Set STT_PLUGIN_DIR to the directory of the plugin."
    exit 1
  fi
done

# Create commands directory if needed
mkdir -p "$COMMANDS_DIR"

# Create symlinks
echo "Creating command symlinks..."

ln -sf "$PLUGIN_DIR/commands/stt-once.cjs" "$COMMANDS_DIR/stt-once"
echo "  /stt-once -> stt-once.cjs"

ln -sf "$PLUGIN_DIR/commands/stt-models.cjs" "$COMMANDS_DIR/stt-models"
echo "  /stt-models -> stt-models.cjs"

ln -sf "$PLUGIN_DIR/commands/stt-arm.cjs" "$COMMANDS_DIR/stt-arm"
echo "  /stt-arm -> stt-arm.cjs"

ln -sf "$PLUGIN_DIR/commands/stt-disarm.cjs" "$COMMANDS_DIR/stt-disarm"
echo "  /stt-disarm -> stt-disarm.cjs"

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
echo "  /stt-arm {}            - Start continuous listening"
echo "  /stt-disarm {}         - Stop continuous listening"
echo ""
echo "Install dependencies:"
echo "  pip install faster-whisper pyaudio"
echo ""
echo "Restart Claude Code to use the commands."
