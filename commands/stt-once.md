---
description: Record one utterance from the microphone and transcribe it
argument-hint: '{"language":"de","model":"tiny","max_seconds":60}'
allowed-tools: Bash
---

Run the STT command behind this slash command with the JSON arguments.

Optional fields: `provider` (fast, local, cloud), `model`, `language`,
`max_seconds`, `silence_threshold`, `silence_timeout`. Without `model`, the
model selected with `/stt-models` is used; without a selection, `tiny`.

!`printf '%s' '$ARGUMENTS' | node "${CLAUDE_PLUGIN_ROOT}/commands/stt-once.cjs"`

Return the JSON answer unchanged. When it reports `success: false`, show the
`error_type` and the `message` and do not retry blindly.
