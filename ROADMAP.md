# Roadmap

## Current Scope

- Speech-to-Text bridge plugin for Claude Code with local (`faster-whisper`, `RealtimeSTT`) and cloud STT providers
- One-shot, continuous (`stt-arm`/`stt-disarm`), hotkey daemon, and model download scripts
- Shell installation and upgrade helpers (`install-stt-commands.sh`, `upgrade-stt.sh`)

## Near-Term Priorities

- Keep setup and command scripts portable across user home directories (`$HOME` / `~`) and Python 3.10+
- Run the test suite on Windows and macOS in CI as well as on Linux: the Python lookup handles `python.cmd` there, and the audio stack differs
- Maintain compatibility with current `faster-whisper` and cloud STT provider APIs

## Maintenance & Quality

- Automated zero-leak repository hygiene checks in CI
- Reproducible installation and command documentation

## Non-Goals

- Tracking large Whisper model weights in Git
- Building a full general-purpose desktop dictation suite
