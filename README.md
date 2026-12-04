# RealtimeSTT Bridge Plugin v2.0

Speech-to-Text for Claude Code with multiple provider support.

## Quick Start

```bash
# Install dependencies
pip install faster-whisper pyaudio

# Download the model once (75 MB, ~1 minute on a normal line)
/stt-models {"action": "download", "model": "tiny"}

# Use in Claude Code
/stt-once {}
```

`/stt-once` checks the model before it opens the microphone. A model that is
not downloaded is reported in under a second, with the command that fetches
it; the recording is not taken and thrown away. Downloading inside the call
would keep the command silent for as long as the download takes, and the
1.6 GB models need about 25 minutes.

## Providers

| Provider | Speed | Quality | Offline | Cost |
|----------|-------|---------|---------|------|
| **fast** (default) | ~2-3 sec | Good | Yes | Free |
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

**Models for fast provider:**
- `tiny` - Fastest (~2-3 sec for 10 sec audio)
- `base` - Better quality (~4-6 sec)
- `small` - Best quality (~10-15 sec)

**Response:**
```json
{
  "success": true,
  "transcript": "Das ist ein gesprochener Satz.",
  "provider": "faster-whisper",
  "processing_time": 2.3,
  "model": "tiny"
}
```

### `/stt-arm` - Continuous Listening

Starts a background daemon that listens for voice triggers.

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

## Installation

### Command Registration (Required)

Commands must be in `~/.claude/commands/`:

```bash
# Automatic
git clone https://github.com/Ralle1976/realtimestt-bridge.git
cd realtimestt-bridge
./install-stt-commands.sh

# Or manual, from the clone
ln -sf "$PWD"/commands/stt-once.cjs ~/.claude/commands/stt-once
ln -sf "$PWD"/commands/stt-arm.cjs ~/.claude/commands/stt-arm
ln -sf "$PWD"/commands/stt-disarm.cjs ~/.claude/commands/stt-disarm
```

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
| no_speech | No voice detected | Speak louder, check microphone |
| missing_dependencies | Package not installed | `pip install <package>` |
| model_not_downloaded | Model not in the cache | `/stt-models {"action": "download", "model": "<name>"}` |
| timeout | Recording too long | Reduce max_seconds |
| audio_error | Microphone issue | Check audio devices |

## Performance Comparison

On CPU-only system (Intel i5, no GPU):

| Provider/Model | 10 sec Audio |
|----------------|--------------|
| fast/tiny | ~2.5 sec |
| fast/base | ~5 sec |
| fast/small | ~12 sec |
| local (turbo) | ~25 sec |
| cloud | ~1.5 sec |

## Files

```
realtimestt-bridge/
├── commands/
│   ├── stt-once.cjs           # One-shot recognition (multi-provider)
│   ├── stt-models.cjs         # Download, select and remove models
│   ├── stt.cjs                # Model menu (calls stt-models)
│   ├── stt-record.cjs         # Start/stop a hotkey recording
│   ├── stt-hotkey-start.cjs   # Start the hotkey daemon
│   ├── stt-hotkey-stop.cjs    # Stop the hotkey daemon
│   ├── stt-hotkey-status.cjs  # State of the hotkey daemon
│   ├── stt-arm.cjs            # Continuous mode start
│   ├── stt-disarm.cjs         # Continuous mode stop
│   └── stt-once-improved.cjs  # Cloud-enabled stt-once, used by upgrade-stt.sh
├── stt_fast_local.py          # fast provider: faster-whisper
├── stt_cloud.py               # cloud provider: OpenAI Whisper API
├── stt_gemini.py              # cloud provider: Gemini CLI
├── stt_once.py                # local provider: RealtimeSTT
├── stt_daemon.py              # Continuous mode daemon
├── stt_hotkey_daemon.py       # Hotkey daemon, runs without Claude Code
├── stt_model_downloader.py    # Model download and selection (CLI)
├── stt_model_cache.py         # Model catalog and cache directory
├── stt_models.py              # Model manager: list, status, download, select, remove
├── agents/stt-agent.md        # Agent instructions
├── scripts/check_public_hygiene.py  # Zero-leak check of the public repo
├── tests/                     # Test suite, see CONTRIBUTING.md
├── install-stt-commands.sh    # Symlinks the commands into ~/.claude/commands
└── upgrade-stt.sh             # Switches stt-once to the cloud-enabled version
```

## Changelog

### v2.0 (2025-11-21)
- Added `fast` provider using faster-whisper (CTranslate2)
- Multi-provider architecture (fast/local/cloud)
- Model selection for fast provider (tiny/base/small)
- Improved silence detection
- Better error handling with retryable flag

### v1.0
- Initial release with RealtimeSTT
