# Contributing to RealtimeSTT Bridge Plugin

Contributions are welcome when kept focused, verifiable, and clean.

## Workflow

1. **One issue = one small PR:** Open or reference an existing issue before starting larger changes, and keep each pull request focused on a single topic.
2. **Fork and branch:** `git checkout -b fix/short-description`
3. **Sign off commits (DCO):** Every commit must include a Developer Certificate of Origin sign-off:
   ```bash
   git commit -s -m "fix: concise description"
   ```
   Commits merged before this policy was formalized (December 2026) are grandfathered.
4. **Verify locally:** Run `ruff check .`, `pytest -q` and `python scripts/check_public_hygiene.py` (`0 findings`), see [Testing](#testing).
5. **Open a Pull Request:** All PRs require maintainer review (`@Ralle1976`) and passing CI checks before merge.

## Development Setup

```bash
git clone https://github.com/YOUR_USERNAME/realtimestt-bridge.git
cd realtimestt-bridge

# Recommended fast local mode
pip install faster-whisper pyaudio

# Optional legacy local mode
pip install RealtimeSTT

# On Linux, also install:
sudo apt-get install python3-dev portaudio19-dev
```

## Testing

The automated suite needs Python 3.9+ and Node.js; neither audio hardware nor
network access, and it downloads no model:

```bash
pip install -r requirements-dev.txt

# Lint gate
ruff check .

# Unit, wrapper and regression tests
pytest -q

# Node wrapper tests (exit codes, validation)
node --test tests/commands.test.cjs

# Repository hygiene gate (zero-leak check)
python scripts/check_public_hygiene.py
```

The tests run inside a sandbox: HOME and the model cache point to a temporary
directory, network access is blocked and the Node wrappers call a fake
`python3`. Nothing touches `~/.claude`, `~/.cache/huggingface` or the daemon
files in the temp runtime directory.

Verify the affected commands by hand after changes:

```bash
# Readiness check: packages, model and microphone
/stt-doctor {}

# One-shot recognition
/stt-once { "language": "de" }

# Continuous mode
/stt-arm { "language": "de" }
/stt-disarm {}
```

## Conventions

- **Exit codes:** every command answers JSON on stdout and leaves with 0 if
  and only if `success` is true. Stopping a service that is not running is a
  success; starting one that already runs is not. Tests check the table.
- **Commands:** a slash command is a flat `commands/<name>.md` file; it runs
  the wrapper `commands/<name>.cjs`. The manifest registers the directory.
- **Models:** the numbers a user sees live in `stt_model_catalog.py`. The
  Node table and the plugin manifest must match it; `tests/test_model_catalog.py`
  fails when they drift. Speed values are CPU measurements, marked as
  estimates where no measurement exists.
- **Size:** a file that reaches 500 lines is split before it grows further.

## Code Style

- Python code follows PEP 8
- Node.js command wrappers use CommonJS (`.cjs`)
- Avoid hardcoded local home paths; use `$HOME` / `~` or environment variables
