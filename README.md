# RealtimeSTT Bridge Plugin v2.0

Speech-to-Text for Claude Code with multiple provider support.

Verification of the current state, with measured model times and a real CLI
run: [docs/visual-proof/wave2/README.md](docs/visual-proof/wave2/README.md).

## Quick Start

```bash
# Install dependencies
pip install faster-whisper pyaudio

# Download the model once (75 MB, about a minute on a normal line)
/stt-models {"action": "download", "model": "tiny"}

# Check that everything arrived where the commands look for it
/stt-doctor {}

# Use in Claude Code
/stt-once {}
```

`/stt-once` checks the model before it opens the microphone. A model that is
not downloaded is reported in under a second, with the command that fetches
it; the recording is not taken and thrown away. Downloading inside the call
would keep the command silent for as long as the download takes, and the
1.6 GB models need about 25 minutes on a normal line.

## Providers

| Provider | Speed | Quality | Offline | Cost |
|----------|-------|---------|---------|------|
| **fast** (default) | ~1-3 sec (tiny) | Good | Yes | Free |
| local | 10-30+ sec | Good | Yes | Free |
| cloud | ~1-2 sec | Best | No | $0.006/min |

### fast (RECOMMENDED)
Uses `faster-whisper` with CTranslate2 optimization. Works great on CPU-only systems.

```bash
pip install faster-whisper pyaudio
```

### local
Original RealtimeSTT implementation. Slower without GPU.

```bash
pip install RealtimeSTT
```

### cloud
OpenAI Whisper API. Requires API key.

```bash
pip install openai pyaudio
export OPENAI_API_KEY="your-key"
```

## Commands

### `/stt-once` - Single Recording

```json
{
  "language": "de",
  "max_seconds": 60,
  "silence_threshold": 2.0,
  "provider": "fast",
  "model": "tiny"
}
```

All parameters optional. Without `model`, the model selected with
`/stt-models` is used; without a selection, `tiny`. An explicit `model` in the
payload wins over the selection, and `STT_MODEL` in the environment wins over
both. `/stt-once` and the hotkey daemon resolve the model the same way.

**Response:**
```json
{
  "success": true,
  "transcript": "Das ist ein gesprochener Satz.",
  "provider": "faster-whisper",
  "processing_time": 0.7,
  "model": "tiny"
}
```

### `/stt-models` - Model Management

```json
{"action": "status"}
{"action": "download", "model": "base"}
{"action": "select", "model": "base"}
{"action": "remove", "model": "base"}
```

`list` prints the table, the other actions print JSON. `select` writes the
choice that `/stt-once` and the hotkey daemon read.

### `/stt-doctor` - Readiness Check

Checks everything a recording needs before the user speaks: the Python, the
packages of each provider, the model, a microphone and, for `cloud`, the API
key.

```json
{}
{"provider": "cloud"}
{"microphone": true, "seconds": 3}
```

`provider` is the one to answer for (`fast` by default, also `local`, `cloud`
and `hotkey`): `success` and the exit code say whether it is ready, `ready`
says it for the others. A check is `ok`, `warn`, `fail` or `skip`, and one that
fails comes with a `fix`: the install command for the interpreter the commands
use, the `/stt-models` call that downloads the model, or what to change at the
microphone. `fixes` lists them in order. This report is abridged:

```json
{
  "success": false,
  "provider": "fast",
  "ready": {"fast": false, "local": false, "cloud": false, "hotkey": false},
  "checks": [
    {"id": "python", "status": "ok", "message": "Python 3.12.1.", "executable": "<python>"},
    {"id": "packages_fast", "status": "fail", "message": "Missing packages: pyaudio, faster-whisper.",
     "fix": "\"<python>\" -m pip install pyaudio faster-whisper", "missing": ["pyaudio", "faster-whisper"]},
    {"id": "packages_cloud", "status": "warn",
     "message": "Missing packages: pyaudio, openai. (not needed for the fast provider)",
     "fix": "\"<python>\" -m pip install pyaudio openai"}
  ],
  "fixes": [
    "\"<python>\" -m pip install pyaudio faster-whisper",
    "/stt-models {\"action\": \"download\", \"model\": \"tiny\"}"
  ]
}
```

The microphone is only listed unless `microphone` is `true`; then the input
level is measured for `seconds` (1 to 10, default 3) and judged with the
threshold the recorder uses to notice speech. Tell the user before you pass
it, and ask them to speak normally while it is measured: the check keeps
nothing it hears, but everything said in that time is read, and without a
voice the check cannot tell a quiet microphone from a working one.

### `/stt-arm` - Continuous Listening

Starts a background daemon that listens for voice triggers. Needs the
`RealtimeSTT` package:

```bash
pip install RealtimeSTT
```

```json
{
  "language": "de",
  "trigger_prefix": "claude schreibe"
}
```

**Voice Triggers:**
- Start: "CLAUDE schreibe ..." - activates listening mode
- Stop: "CLAUDE stop" - deactivates listening mode

Events are written to `stt_triggers.jsonl`:

```json
{"type": "start", "command_text": "Text über Quicksort"}
{"type": "text", "raw_text": "weiterer Text"}
{"type": "stop"}
```

### `/stt-disarm` - Stop Continuous Listening

```json
{}
```

### Hotkey Daemon

Runs without Claude Code and records with a hotkey. Needs `faster-whisper` and
`sounddevice`; the F9 hotkey additionally needs `evdev` on Linux.

```bash
pip install faster-whisper sounddevice
```

| Command | Action |
|---------|--------|
| `/stt-hotkey-start` | Start the daemon |
| `/stt-hotkey-status` | Show state and last transcript |
| `/stt-record {"action": "toggle"}` | Start/stop a recording |
| `/stt-hotkey-stop` | Stop the daemon |

### Exit Codes

One rule for every command: the exit code follows the `success` field.

| Situation | `success` | Exit code |
|-----------|-----------|-----------|
| The action was carried out | `true` | 0 |
| Nothing to stop (stop/disarm) | `true` | 0 |
| `/stt-hotkey-start` when the daemon runs | `true` | 0 |
| `/stt-arm` when a daemon is already armed | `false` | 1 |
| Missing package, bad input, IO error | `false` | 1 |

`/stt-hotkey-start` is idempotent: it answers with the running daemon, its
`status`, `ready` flag and, when the daemon cannot record, the reason in
`status_message`. `/stt-arm` refuses a second arming instead.

## Installation

### As a Plugin (Recommended)

The plugin manifest registers the commands from `commands/*.md`; the `.md`
files run the `.cjs` wrappers with the JSON payload. Install the plugin
directory in your host and restart it.

### Command Registration by Hand

Claude Code reads slash commands as flat `.md` files from `~/.claude/commands/`:

```bash
# Automatic
git clone https://github.com/Ralle1976/realtimestt-bridge.git
cd realtimestt-bridge
./install-stt-commands.sh

# Or manual, from the clone
ln -sf "$PWD"/commands/stt-once.md ~/.claude/commands/stt-once.md
ln -sf "$PWD"/commands/stt-arm.md ~/.claude/commands/stt-arm.md
ln -sf "$PWD"/commands/stt-disarm.md ~/.claude/commands/stt-disarm.md
```

### Which Python the commands use

The commands start the first `python` (Windows) or `python3` (Linux/macOS) on
`PATH`. If the packages live in another interpreter - a virtual environment,
for example - point the commands at it:

```bash
export STT_PYTHON="<venv>/bin/python"          # Linux/macOS
set STT_PYTHON=<venv>\Scripts\python.exe       # Windows (cmd)
```

A missing-package answer names the interpreter it used and the exact install
command for that interpreter. Without the override, `pip install` in a
different environment leaves the command reporting the same package.
`/stt-doctor {}` checks all packages at once and names the interpreter it found.

### Linux/WSL Dependencies

```bash
sudo apt-get update
sudo apt-get install python3-dev portaudio19-dev
```

### WSL Audio Setup

WSLg provides PulseAudio automatically. Verify with:
```bash
pactl list short sources
```

## Models

All values are for a CPU; a GPU is much faster. The times were measured with
10.9 s of synthesized German speech on the project machine; the estimates are
marked as such.

| Model | Download | Time (CPU) | Notes |
|-------|----------|------------|-------|
| `tiny` | 75 MB | 0.7 s (measured) | Fastest, basic quality. Starting point. |
| `base` | 142 MB | 1.1 s (measured) | Good balance |
| `small` | 466 MB | ~5-15 s (estimate) | Better quality |
| `medium` | 1.5 GB | ~15-30 s (estimate) | High quality |
| `large-v3` | 3.1 GB | ~30-60 s (estimate) | Best quality |
| `distil-de` | 1.6 GB | 15.9 s (measured) | Multilingual large-v3-turbo, good German quality |
| `distil-en` | 1.5 GB | ~15 s (estimate) | English only (distilled large-v3) |

`distil-de` is a historical name: the entry points at the multilingual
`large-v3-turbo`, not at a German-only distilled model. It is the quality
choice when a CPU has the time; `tiny` is the recommendation for the first
use.

## Error Handling

```json
{
  "success": false,
  "error_type": "no_speech | missing_dependencies | timeout | error",
  "message": "Description",
  "retryable": false
}
```

| Error Type | Meaning | Action |
|------------|---------|--------|
| no_speech | No voice detected | Speak louder; `/stt-doctor {"microphone": true}` measures whether the microphone hears anything |
| missing_dependencies | Package not installed in the interpreter the command runs | Use the install command from the message, or set `STT_PYTHON` |
| model_not_downloaded | Model not in the cache | `/stt-models {"action": "download", "model": "<name>"}` |
| timeout | Recording too long | Reduce max_seconds |
| audio_error | Microphone issue | Run `/stt-doctor {"microphone": true}`; it opens the device the recording would use and reports why it fails |

## Files

```
realtimestt-bridge/
├── commands/
│   ├── stt-once.md            # Slash command (runs stt-once.cjs)
│   ├── stt-once.cjs           # One-shot recognition (multi-provider)
│   ├── stt-models.cjs         # Download, select and remove models
│   ├── stt-doctor.cjs         # Check whether this machine is ready to record
│   ├── stt.cjs                # Model menu (calls stt-models)
│   ├── stt-record.cjs         # Start/stop a hotkey recording
│   ├── stt-hotkey-start.cjs   # Start the hotkey daemon
│   ├── stt-hotkey-stop.cjs    # Stop the hotkey daemon
│   ├── stt-hotkey-status.cjs  # State of the hotkey daemon
│   ├── stt-arm.cjs            # Continuous mode start
│   ├── stt-disarm.cjs         # Continuous mode stop
│   └── stt-once-improved.cjs  # Cloud-enabled stt-once, used by upgrade-stt.sh
├── lib/stt-runtime.cjs        # Shared runtime, validation and exit-code helper
├── stt_fast_local.py          # fast provider: faster-whisper
├── stt_cloud.py               # cloud provider: OpenAI Whisper API
├── stt_gemini.py              # cloud provider: Gemini CLI
├── stt_once.py                # local provider: RealtimeSTT
├── stt_daemon.py              # Continuous mode daemon
├── stt_hotkey_daemon.py       # Hotkey daemon, runs without Claude Code
├── stt_model_catalog.py       # The one model catalog
├── stt_model_downloader.py    # Model download and selection (CLI)
├── stt_model_cache.py         # Cache directory and selection of a model
├── stt_microphone.py          # Device choice, recording stream, input level
├── stt_doctor.py              # Readiness check: one report of everything a recording needs
├── stt_models.py              # Model manager: list, status, download, select, remove
├── agents/stt-agent.md        # Agent instructions
├── scripts/check_public_hygiene.py  # Zero-leak check of the public repo
├── tests/                     # Test suite, see CONTRIBUTING.md
├── install-stt-commands.sh    # Symlinks the .md commands into ~/.claude/commands
└── upgrade-stt.sh             # Switches stt-once to the cloud-enabled version
```

## Changelog

### Unreleased
- `/stt-doctor {}`: one report of everything a recording needs - Python,
  packages per provider, model, microphone, API key - with the fix for every
  failing check, before the user is asked to speak
- A microphone that cannot be opened is named in the error, together with
  PortAudio's reason
- A missing API key and an invalid Gemini model are reported before the
  recording starts, not after the user has spoken

### v2.0.1 (2026-12-04)
- One model catalog (`stt_model_catalog.py`), checked against the Node table
  and the manifest by a test
- Corrected the model claims: `distil-de` is the multilingual large-v3-turbo
  (~16 s per 10 s of audio on a CPU), the recommendation is `tiny`
- The manifest now uses the documented `.md` command format; the commands
  actually register
- One exit-code rule for all commands: 0 if and only if `success` is true
- Stopping what is not running is a success; arming an armed daemon is not
- Documented the package of `/stt-arm` and of the hotkey daemon

### v2.0 (2025-11-21)
- Added `fast` provider using faster-whisper (CTranslate2)
- Multi-provider architecture (fast/local/cloud)
- Model selection for fast provider (tiny/base/small)
- Improved silence detection
- Better error handling with retryable flag

### v1.0
- Initial release with RealtimeSTT
