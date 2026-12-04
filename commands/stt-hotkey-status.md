---
description: Show the state of the hotkey daemon and the last transcript
argument-hint: '{}'
allowed-tools: Bash
---

Run the STT command behind this slash command with the JSON arguments.

Reports whether the daemon runs, its status, the model and the last
transcript.

!`printf '%s' '$ARGUMENTS' | node "${CLAUDE_PLUGIN_ROOT}/commands/stt-hotkey-status.cjs"`

Return the JSON answer unchanged. When it reports `success: false`, show the
`error_type` and the `message` and do not retry blindly.
