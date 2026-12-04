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
4. **Verify locally:** Test affected commands and run `python scripts/check_public_hygiene.py` (`0 findings`).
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

Verify the relevant commands after changes:

```bash
# One-shot recognition
/stt-once { "language": "de" }

# Continuous mode
/stt-arm { "language": "de" }
/stt-disarm {}

# Repository hygiene gate
python scripts/check_public_hygiene.py
```

## Code Style

- Python code follows PEP 8
- Node.js command wrappers use CommonJS (`.cjs`)
- Avoid hardcoded local home paths; use `$HOME` / `~` or environment variables
