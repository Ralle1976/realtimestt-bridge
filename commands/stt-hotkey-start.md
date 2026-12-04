---
description: Start the hotkey daemon (works without Claude Code)
argument-hint: '{"language":"de","model":"tiny"}'
allowed-tools: Bash
---

Run the STT command behind this slash command with the JSON arguments.

Needs `faster-whisper` and `sounddevice`. The F9 hotkey additionally needs
`evdev` on Linux. Recording is triggered by F9, by SIGUSR1, or by
`/stt-record`.

!`printf '%s' '$ARGUMENTS' | node "${CLAUDE_PLUGIN_ROOT}/commands/stt-hotkey-start.cjs"`

Return the JSON answer unchanged. When it reports `success: false`, show the
`error_type` and the `message` and do not retry blindly.
