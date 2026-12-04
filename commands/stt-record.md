---
description: Start, stop or toggle a hotkey recording and read the transcript
argument-hint: '{"action":"toggle"}'
allowed-tools: Bash
---

Run the STT command behind this slash command with the JSON arguments.

`action` is one of `start`, `stop`, `toggle`, `get`. Needs a running
hotkey daemon (`/stt-hotkey-start`).

!`printf '%s' '$ARGUMENTS' | node "${CLAUDE_PLUGIN_ROOT}/commands/stt-record.cjs"`

Return the JSON answer unchanged. When it reports `success: false`, show the
`error_type` and the `message` and do not retry blindly.
