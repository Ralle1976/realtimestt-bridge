# Wave 2 QA: the re-run, and the buyer veto

**Verdict: accepted after fixes, for the tested scope.** The Wave 2 tree
(`9061a13`) was fast-forwarded onto the QA branch, all four gates were run
again, every user-facing command was exercised against real data, and two
buyer-facing defects that Wave 2 left open were fixed before this acceptance.

Date: 2026-12-04. Branch: `fleet/job-mx8ywitm-5d7cf2`.
Windows 11, CPU only, Python 3.12.13, faster-whisper 1.2.1, Node 26.13.1.

The evidence of Wave 2 itself is in the parent folder (`../wave2/`). This
folder does not repeat it; it records what a fresh run found.

## Gates

| Gate | Command | Result |
|---|---|---|
| Lint | `python -m ruff check .` | All checks passed |
| Python | `python -m pytest -q` | 616 passed, 2 skipped |
| Node | `node --test tests/commands.test.cjs` | 9 passed, 0 failed |
| Zero-leak | `python scripts/check_public_hygiene.py` | 0 findings across 115 files |

The two skips are the symlink tests; this Windows profile cannot create
symlinks. Before the fixes of this round the suite was 613 passed; the three
new tests cover the hotkey-start defect.

## The two defects this round found and fixed

### 1. A missing package did not name the interpreter

The wrappers resolve `python`/`python3` from `PATH`. On a normal shell that
was an unrelated virtual environment without the packages, and the answer was
a bare `pip install pyaudio faster-whisper`. Following it installed into yet
another environment and the same error came back. `STT_PYTHON` existed but was
documented nowhere.

Reproduced without `STT_PYTHON`:

```
"message": "Missing packages: pyaudio, faster-whisper. Install with: pip install ..."
```

Fixed: the message now names the absolute interpreter, gives its install
command, and points at `STT_PYTHON`. README documents the resolution order and
the override. The provider tests assert the interpreter path and the override
in the message.

### 2. `/stt-hotkey-start` hid why the daemon cannot record

A start against an environment without `sounddevice` answered only
`success: true`. The daemon was running but unable to record; the reason sat
in the status file and only `/stt-hotkey-status` read it. A buyer saw a
healthy start and a dead hotkey.

Fixed: the start answer now carries `status`, `ready`, `status_message` and
the resolved `model`, both on the first start and on an already running
daemon:

```
"status": "error",
"ready": false,
"status_message": "Fehlende Pakete: sounddevice",
"model": "tiny"
```

Three wrapper tests cover ready, degraded and repeated start.

## Re-verified from Wave 2

- The manifest and the eight `commands/*.md` files are in the documented
  shape (enforced by `tests/test_repo_hygiene.py`).
- `distil-de` is described as the multilingual `large-v3-turbo`, with the
  measured time, in the catalog and in the README.
- `tiny` is the recommendation, the default and the first-use model.
- The exit code follows `success` in every wrapper that was exercised.
- Missing model, missing package, invalid provider, invalid model, invalid
  JSON and invalid language are refused before the microphone opens.
- `/stt-hotkey-status` passes the daemon's reason through.
- `stt_hotkey_daemon.py` is 455 lines, under the 500-line limit.

## What was run for real

- `tiny` was downloaded through `/stt-models` into an empty cache: 75 MB in
  122 s, exit 0. The line was slower than the 26.3 s of the Wave 2 capture;
  the path and the answer are the same.
- German and English speech were transcribed with the real `tiny` model
  through the real provider (`main()` called with only `record_audio`
  replaced by a synthesized 16 kHz WAV).
- `base` was selected and a call without `model` transcribed with `base`;
  `STT_MODEL=tiny` overrode the selection. The `base` cache was copied from
  the earlier Wave 2 capture folder, not downloaded again.
- Hotkey start, repeated start, status and stop; arm without `RealtimeSTT`;
  `local` and `cloud` without their packages; disarm and hotkey-stop with
  nothing running; the model manager's list, status, select, download and
  remove paths.

## Files

| File | Holds |
|---|---|
| `transcripts-cli.txt` | The raw runs, paths replaced by placeholders |
| `transcripts-gates.txt` | The four gates, before and after the fixes |
| `scorecard.html` | Source of the rendered page |
| `wave2-qa-scorecard.png` | The rendered page |

## Not tested

- Linux and macOS.
- A real microphone and human speech: the WAV is synthesized.
- The slash commands inside a running host: the wrappers were started the way
  the `.md` files start them, but no host registered them.
- `cloud` and `gemini` with credentials: only their error paths ran. No paid
  call was made.
- The 1.6 GB `distil-de` download.
- Standalone `.py` entry points keep exit 0 and print JSON on failure. The
  command contract is the wrapper, which maps the JSON to the exit code; the
  scripts are not a second public interface.
