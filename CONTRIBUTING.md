# Contributing to RealtimeSTT Bridge Plugin

Contributions are welcome when kept focused, verifiable, and clean.

## Workflow

1. **One issue = one small PR:** Open or reference an existing issue before starting larger changes, and keep each pull request focused on a single topic.
2. **Fork and branch:** `git checkout -b fix/short-description`
3. **Sign off commits (DCO):** Every commit must include a Developer Certificate of Origin sign-off:
   ```bash
   git commit -s -m "fix: concise description"
   ```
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

# Repository hygiene gate (zero-leak check)
python scripts/check_public_hygiene.py
```

The tests run inside a sandbox: HOME and the model cache point to a temporary
directory, network access is blocked and the Node wrappers call a fake
`python3`. Nothing touches `~/.claude`, `~/.cache/huggingface` or the daemon
files in `/tmp`.

Verify the affected commands by hand after changes:

```bash
# One-shot recognition
/stt-once { "language": "de" }

# Continuous mode
/stt-arm { "language": "de" }
/stt-disarm {}
```

## Code Style

- Python code follows PEP 8
- Node.js command wrappers use CommonJS (`.cjs`)
- Avoid hardcoded local home paths; use `$HOME` / `~` or environment variables
