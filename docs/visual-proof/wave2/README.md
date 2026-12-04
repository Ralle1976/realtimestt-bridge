# Wave 2: the blockers closed, and what the commands really answer

> A later QA re-run of this branch, with two more fixed defects and the gates
> at 616 passed, is in [`../wave2-qa/`](../wave2-qa/). This page records the
> state of commit `9061a13`; where the two differ, the QA folder is newer.

**Verdict: accept for the tested scope.** Seven defects of the Wave 1 audit are
fixed on this branch, all four gates are green, and every command was run for
real: the model was downloaded through the wrapper, and the provider
transcribed a synthesized German and English sentence. The remaining
limitations are listed at the end, not argued away.

Date: 2026-12-04. Branch: `fleet/job-mx8ymcez-25b65e`, on top of the Wave 1
state (`fleet/job-mx8txvos-3014aa`). Windows 11, CPU only (Ryzen 5 5500U),
Python 3.12.13, faster-whisper 1.2.1, Node 26.13.1.

The pages and transcripts of the first wave are in the parent folder; this
folder is the second wave. Where the two disagree, this folder is newer: the
first wave left the manifest format, the `distil-de` claim, the exit codes and
the `/stt-arm` package open.

## Evidence

| File | Holds |
|---|---|
| `transcripts-gates.txt` | The four gates with their commands and output |
| `transcripts-first-use.txt` | Empty cache, one `/stt-models download tiny`: 75 MB in 26.3 s, exit 0 |
| `transcripts-cli.txt` | 19 runs: transcription, selection, every error path, the daemons |
| `scorecard.html` | Source of the rendered page |
| `wave2-scorecard.png` | The rendered page: gates, blockers, E2E table, open items |

## The seven fixes

1. **The manifest used a format the host does not document.** `commands` was
   an array of objects with `input_schema`; the host documents paths to flat
   `.md` files (or a directory, or a name map with `source`/`content`), and
   `agents` as paths to `.md` files. A plugin install therefore carried no
   commands. Now: `commands: ["./commands/"]`, `agents:
   ["./agents/stt-agent.md"]`, and eight `commands/*.md` files that run the
   `.cjs` wrapper with the payload. `tests/test_repo_hygiene.py` enforces the
   documented shape, including the `./` prefix.
2. **`distil-de` was announced as a German-only model with 0.5-1 s.** It is
   the multilingual `large-v3-turbo`; the measured time is 15.9 s for 10.9 s
   of German audio on this CPU. The name stays (selections and cache paths
   depend on it), the claim is corrected in all five lists.
3. **The recommendation contradicted the default.** The manifest recommended
   the 1.6 GB model while `/stt-once`, the daemon and the quick start used
   `tiny`. Now `tiny` is recommended everywhere; `tests/test_model_catalog.py`
   fails if the manifest, the Node table and the Python catalog drift apart.
   The catalog now has one source (`stt_model_catalog.py`) instead of two.
4. **The exit code contradicted the `success` field.** `/stt-models` left with
   0 after every error, `/stt-disarm` and `/stt-hotkey-stop` did too. One rule
   now: exit 0 if and only if `success` is true. Stopping what is not running
   is a success (the wanted state holds); arming an armed daemon is a failure
   (the request was refused). Ten invocations are checked in
   `tests/commands.test.cjs`. A test that used to pass because of the old
   exit-0-on-error behavior was rewritten to exercise the success path.
5. **`/stt-arm` failed invisibly without `RealtimeSTT`.** The daemon died in
   the background; the wrapper said "exit code 0, see the log". It now asks the
   daemon (`stt_daemon.py --check`) which package is missing and answers
   `missing_dependencies` with `pip install RealtimeSTT`, exit 1.
6. **`/stt-hotkey-status` hid the daemon's reason.** It showed `status: error`
   and dropped the `message` from the status file. It is passed through now:
   `"Fehlende Pakete: sounddevice"`.
7. **`stt_hotkey_daemon.py` was 575 lines, over the project's own 500-line
   limit.** The recording engine moved to `stt_hotkey_recorder.py`; the daemon
   is 455 lines and keeps the process, files, signals and threads.

## What the commands answer

From `transcripts-cli.txt`, with only the microphone replaced:

- German with `tiny`: *"Dies ist ein Test der Spracherkennung. Das Wetter ist
  heute schön und ich dictiere diesen Satz für die Transcription."* (1.32 s)
- English with `tiny`: *"This is a test of the speech recognition. The weather
  is nice today, and I am dictating this sentence for the transcription."*
  (2.48 s)
- After `select tiny`, a call without `model` transcribes with `tiny`: the
  selection is read, not ignored.
- A model that is not downloaded is refused before the microphone opens, with
  the size and the download command, exit 1.
- An invalid provider or model name is refused before recording, exit 1.
- `/stt-disarm` and `/stt-hotkey-stop` with nothing running answer
  `success: true`, exit 0.
- The hotkey daemon starts, reports `error` with the missing package in its
  status, and stops again; every call exits 0 because the calls succeeded.
- `/stt-arm` without `RealtimeSTT` answers `missing_dependencies` with the
  package and the install line, exit 1.

## Method

- The commands were started the way the `.md` slash commands start them: the
  `.cjs` wrapper with the JSON on standard input. No host ran a slash command;
  see the limitations.
- Only the recording is replaced. A driver imports the real provider, replaces
  `record_audio` with a function that returns a WAV, and calls its `main()`.
  Decoding, model loading and transcription are the product's code. The WAVs
  are synthesized with Windows SAPI: 8.8 s German, 8.0 s English, 16 kHz mono.
- Profile, config, runtime and model cache are redirected to a capture folder.
  Nothing in the user's profile was changed.
- The transcripts are the raw captures with local paths and names replaced:
  `<plugin>` is the checkout, `<proof>` the capture folder, `<venv>` the
  virtual environment, `<user>` the account name inside a system path, `~` the
  profile folder, `<pytest-tmp>` a pytest temp folder.
- The scorecard is rendered from the repository's HTML with headless Chromium;
  the numbers are the captured output.

## Not tested

- Windows only. The suite has platform-neutral tests, but Linux and macOS were
  not run here.
- A real microphone and human speech: the recording is a synthesized WAV.
- The slash commands in a running host: no host was available. The manifest
  and the `.md` files are checked against the documented format; that a host
  registers them is not observed.
- The `cloud`, `gemini` and `local` providers; only `fast` ran.
- The 1.6 GB `distil-de` download. Its timing is the Wave 1 measurement,
  reproduced with a 10.9 s sample; Wave 2 downloaded `tiny` (75 MB) itself.
- Both symlink tests skip on this Windows profile, which may not create
  symlinks.
