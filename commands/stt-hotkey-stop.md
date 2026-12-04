---
description: Stop the hotkey daemon
argument-hint: '{}'
allowed-tools: Bash
---

Run the STT command behind this slash command with the JSON arguments.

Stopping a daemon that is not running is not an error: the answer is
`success: true` and the exit code is 0.

!`printf '%s' '$ARGUMENTS' | node "${CLAUDE_PLUGIN_ROOT}/commands/stt-hotkey-stop.cjs"`

Return the JSON answer unchanged. When it reports `success: false`, show the
`error_type` and the `message` and do not retry blindly.
