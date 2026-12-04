---
description: Check whether this machine is ready to record, and what to do if it is not
argument-hint: '{}'
allowed-tools: Bash
---

Run the STT command behind this slash command with the JSON arguments.

`provider` is the one the user records with: `fast` (default), `local`,
`cloud` or `hotkey`. `success` and the exit code say whether that provider is
ready; `ready` says it for the others.

Without `microphone` the check only lists the devices and opens none. With
`"microphone": true` it also measures the input level for `seconds` (1 to 10,
default 3). Tell the user before you pass it and ask them to speak normally
while it is measured: everything they say in that time is read by the check,
though not kept, and without a voice a quiet microphone cannot be told from a
working one.

!`printf '%s' '$ARGUMENTS' | node "${CLAUDE_PLUGIN_ROOT}/commands/stt-doctor.cjs"`

Return the JSON answer unchanged. When `success` is false, show the failing
checks and work through `fixes` in order with the user, then run the check
again. Do not start a recording before it passes.
