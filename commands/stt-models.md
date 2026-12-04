---
description: List, download, select or remove Whisper models
argument-hint: '{"action":"status"}'
allowed-tools: Bash
---

Run the STT command behind this slash command with the JSON arguments.

`action` is one of `list`, `status`, `download`, `select`, `remove`
(`download`, `select` and `remove` need `model`).

!`printf '%s' '$ARGUMENTS' | node "${CLAUDE_PLUGIN_ROOT}/commands/stt-models.cjs"`

Return the JSON answer unchanged. When it reports `success: false`, show the
`error_type` and the `message` and do not retry blindly.
