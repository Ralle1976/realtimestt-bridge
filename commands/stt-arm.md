---
description: Start continuous listening with voice triggers
argument-hint: '{"language":"de","trigger_prefix":"claude schreibe"}'
allowed-tools: Bash
---

Run the STT command behind this slash command with the JSON arguments.

Needs the `RealtimeSTT` package (`pip install RealtimeSTT`). The daemon
listens for the trigger phrase, writes events to `stt_triggers.jsonl` and is
stopped with `/stt-disarm`.

!`printf '%s' '$ARGUMENTS' | node "${CLAUDE_PLUGIN_ROOT}/commands/stt-arm.cjs"`

Return the JSON answer unchanged. When it reports `success: false`, show the
`error_type` and the `message` and do not retry blindly.
