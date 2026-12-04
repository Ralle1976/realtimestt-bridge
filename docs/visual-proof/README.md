# Visual proof: a fresh install on Windows

> **Wave 2 (2026-12-04):** the open points of this audit are closed and
> re-measured in [wave2/](wave2/README.md). This file documents Wave 1 at commit
> `ffd328c`; its pages are historical evidence, not the current state.


**Verdict: not ready to publish.** With the changes on this branch, the script behind `/stt-once`
(`commands/stt-once.cjs`, started with its JSON on standard input) transcribes with the default
`fast` provider. Before them, it failed on every call. Six of twelve checks fail and a seventh is a
no; none of the seven is fixed here.

A buyer who installs from the README on Windows with a current Python stack, with this branch
merged: the default transcription works when the script is started directly. Whether the slash
commands work in the host is not shown (check 2). The recommended model fails at first use, the
daemons report success without a usable recording, and the model selection is ignored.

A second round checked these pages against the repository and against a fresh run of the
commands, and fixed two more defects: the hygiene test broke in every checkout with a local
virtual environment, and the daemon reported itself ready without being able to record. The
result of that round is in [QA-VERIFICATION.md](QA-VERIFICATION.md). The pages below document
the tree of commit `ffd328c`; the two fixes of the second round came after it and are not on
the pages.

The pages and the transcripts come from running the commands. Where a finding comes from reading
the code or the documentation of the host instead, the text says so (checks 2 and 7, the identity
of the recommended model, the pid files, the files that carry a wrong number). Local paths and
names are replaced: `<plugin>` is the checkout, `<proof>` the capture folder, `~` the profile
folder, `${SANDBOX}` the redirected profile, configuration and runtime folder, `<user>` the account
name. Capture date: 2026-12-04.

## Pages

| Page | Shows | Made from |
|---|---|---|
| `01-github-public-landing.png` | Repository page, branch `main`: 0 stars, 0 forks, no release | rendered signed-out; the header with Sign in is part of the picture |
| `02-readme-quickstart.png` | README on `main`: quick start and providers | rendered signed-out |
| `03-readme-installation-before.png` | README on `main`: the installation step | rendered signed-out; two regions of one page, joined at the orange line |
| `04-transcription-before-after.png` | Three of the eight transcription runs: each failed before the fix, each succeeds after | `transcripts-before-fix.txt`, `transcripts-after-fix.txt` |
| `05-speed-claims-vs-measured.png` | Catalog speed against measured time; the recommended model on English speech | `transcripts-after-fix.txt` |
| `06-first-use-of-recommended-model.png` | First call with the recommended model, model cache empty | `transcripts-first-use.txt` |
| `07-model-manager.png` | Three model lists; `select` and the next transcription | `transcripts-first-run.txt`, `transcripts-after-fix.txt` |
| `08-daemons-windows.png` | Daemons on Windows: success, ready, no recording | `transcripts-daemons.txt` |
| `09-error-reporting.png` | Success field and exit code of ten calls in which nothing could be done; the raw answers of four | `transcripts-first-run.txt`, `transcripts-daemons.txt` |
| `10-gate-scorecard.png` | The twelve checks of the gate | all of the above |
| `11-readme-installation-after.png` | README on this branch: the installation step | rendered signed-out after the push |

`transcripts-checks.txt` holds the output of the automated checks, before and after the fixes of
the second round; `transcripts-pyav.txt` the proof of the cause in check 3.
`transcripts-qa-verification.txt` holds the second round: the default provider before and after
the fix, and the daemon before and after the fix of the false "ready".

## Scorecard

Result column: the state on this branch. `PASS*` rests on weak evidence.

| # | Check | Result | Finding | Proof |
|---|---|---|---|---|
| 1 | A new user can get the files | PASS | fixed here: the README installation named a folder a new user does not have. Public `main` shows the old text until this branch is merged | 01 to 03, 11 |
| 2 | The slash commands register in the host | FAIL | by the documented format: the host takes `.md` command files or a name-to-source map; the repository offers `.cjs` links and a list of schemas. No host was available for a run | below |
| 3 | `/stt-once` transcribes | PASS | fixed here; failed on every call before. Started as the script behind the command, with its JSON on standard input; no host ran the slash command | 04 |
| 4 | Accuracy of default and recommended model | PASS* | one synthesized sentence per language and model: `tiny` 3 deviations on German, `base` 2, `distil-de` 1 (a comma) | 05 |
| 5 | Speed and identity of the recommended model | FAIL | announced as a distilled German model with 0.5 to 1 s; it is the multilingual large-v3-turbo and needs 15 to 16 s | 05 |
| 6 | First use of the recommended model | FAIL | 3 minutes without output, then a timeout; the unfinished download stays in the cache | 06 |
| 7 | `select` in the model manager | FAIL | confirmed, never used by a transcription | 07 |
| 8 | Model sizes and descriptions | PASS | fixed here: `tiny` was 39 MB, `distil-large` was "Multilingual" | 07 |
| 9 | Daemons on Windows | FAIL | success and ready without a usable recording, even without any speech package; the false ready is fixed in the second round, the rest is open | 08 |
| 10 | Error reporting | FAIL | exit codes and success field contradict each other | 09 |
| 11 | Automated checks | PASS | ruff clean, 578 tests passed, 1 skipped, 7 command tests, hygiene 0 findings; the count holds only on a tree without a local virtual environment, see the second round | `transcripts-checks.txt` |
| 12 | Did the tests catch defect 3? | NO | 573 green tests on the previous commit while the default provider was dead; covered now | 04 |

## Fixed before the pages were made

### 3. `/stt-once` transcribes (it failed on every call before)

Fresh environment with the packages of the README install line (`pip install faster-whisper pyaudio`),
commit b6b930f: 8 of 8 transcription runs fail, six in about 2 seconds and the two with `distil-de`
in 6 (read: the model is loaded before the file is opened), exit code 1, with

```
"error_type": "transcription_error",
"message": "Transcription failed: open() got an unexpected keyword argument 'metadata_errors'",
```

The same 8 runs succeed with the files of this branch, with the same audio files and the same
interpreter (page 04).

**Cause.** `stt_fast_local.py` wrote the recording to a WAV file and passed the path to
faster-whisper, which opens files through PyAV. faster-whisper 1.2.1 requires `av>=11` with no
upper bound. PyAV 19 removed the argument `metadata_errors`, which `faster_whisper/audio.py` still
passes to `av.open` (`transcripts-pyav.txt`). On the capture day the install line resolved to
faster-whisper 1.2.1, ctranslate2 4.9.1 and av 19.0.2.

**Fix.** `stt_fast_local.py` decodes its own 16 kHz mono WAV with the standard library module `wave`
and passes the samples to `model.transcribe`, an input form the library documents
(`audio: Union[str, BinaryIO, np.ndarray]`). No file goes through PyAV any more.
`requirements-dev.txt` lists numpy for the tests.

### 12. The tests did not catch it

Commit b6b930f has 573 passing tests while the default provider is dead on a fresh install. The
tests replace the model with fakes, so no test ever decoded a file. The new tests in
`tests/test_stt_fast_local_transcribe.py` and `tests/test_stt_providers.py` compare the samples
that reach the model. An install with the real packages is still not part of the test run.

### 1. A new user can get the files

The README on `main` tells the user to change into `~/claude-code-multimodel/plugins/realtimestt-bridge`,
a folder inside a home directory that a new user does not have, and to link the commands from
there (page 03). The README on this branch clones the public repository instead and links from the
clone (page 11). Public `main` shows the old text until this branch is merged.

### 8. Model sizes and descriptions

- `tiny`: listed with 39 MB in four lists (the manifest, `commands/stt-models.cjs`, `stt_models.py`,
  `stt_model_cache.py`) and in one test. The model file is 75.5 MB, 78 MB with tokenizer and
  vocabulary.
- `distil-de`: listed with 1.5 GB in two lists. The download is 1,618 MB.
- `distil-large`: described as "Multilingual distilled model" in two lists. The entry downloads
  `Systran/faster-distil-whisper-large-v3`, the English-only model, the same files as `distil-en`.

### 4. Accuracy of the default and the recommended model (weak evidence)

One synthesized sentence per language and model, against the spoken text (page 05): `tiny` makes
three deviations on German (no comma after "schön"; "dictiere" for diktiere; "Transcription" for
Transkription) and is exact on English; `base` two (no comma after "schön"; "ich dichte hier diesen
Satz" for ich diktiere diesen Satz); `distil-de` one (no comma after "schön"). On English speech
without a language, `distil-de` returns German words (next section).

## Open: decision needed

### 5. Speed and identity of the recommended model

`/stt-models` prints `~0.5-1s` for `distil-de` and marks it as recommended; the manifest, the file
`agents/stt-agent.md`, the menu, `stt_models.py` and `stt_fast_local.py` carry the same number
(read). Measured on a 6-core laptop CPU: 15.89 seconds of processing for an 8.7 second sentence,
21.8 seconds wall clock (page 05).

The model behind `distil-de` is `mobiuslabsgmbh/faster-whisper-large-v3-turbo` (read in
`stt_models.py`), the multilingual large-v3-turbo: neither distilled nor German. `stt_fast_local.py`
forces `language=de` for it, so English speech comes back as German words.

For the default provider the README's own numbers are close to what was measured: `tiny` about
2.5 seconds announced, 2.8 measured; `base` about 5 seconds announced, 3.5 measured.

### 6. First use of the recommended model ends in a timeout

First `/stt-once` call with `distil-de`, model cache empty (page 06):

- The wrapper ends the call after 180 seconds (`timeout: 180000` in `commands/stt-once.cjs`; no
  parameter changes it).
- At the connection speed of the capture, 866 MB of 1,618 MB (54 %) had arrived then, about
  4.8 MB/s; the later download through the model manager ran at 6.2 MB/s. About 10 MB/s would be
  needed: of the 180 seconds, loading and transcribing take 22.
- The user sees nothing for three minutes: the wrapper collects the provider's output, progress
  messages included.
- The unfinished file stays in the model cache. `/stt-models download` (263 seconds for the same
  model) neither resumes nor removes it.
- With the model cached, the same call takes 22 seconds.
- Not recorded: whether a process of the provider survives the timeout.

The README's error table explains `timeout` as "Recording too long" with the action "Reduce
max_seconds". Neither fits: the recording is 8.7 seconds long, and the limit that ended the call is
the wrapper's own.

### 7. `select` in the model manager changes nothing

`/stt-models select base` answers `success: true`; the manager reports `base` as active. The next
`/stt-once` call without a model uses `tiny` (page 07). `commands/stt-once.cjs` hands the provider
only the model of the call. The file `selected_model` is read by `commands/stt-models.cjs`,
`stt_models.py` and `stt_model_downloader.py`, and by nothing else (read in the code).

### 2. The slash commands do not match the documented command format

The README links `.cjs` files into `~/.claude/commands/` without an extension, and the manifest
lists the commands as an array of objects with a name, a description and an input schema. The
plugin reference of the host (code.claude.com/docs/en/plugins-reference, read on 2026-12-04)
documents `commands` as "Path, array of paths, or object": "Flat `.md` command files, directories
of them, or an object map of command name to `source` or `content`.", and: "A path names a flat
`.md` command file or a directory." The `agents` entry of the manifest has the same mismatch: the
reference documents "Path, or array of paths" for it. This is a finding from reading the manifest
and the reference. It was not observed in a running host, because none was available for this
capture.

### 9. Daemons on Windows

Interpreter with exactly the packages of the README install line (page 08, `transcripts-daemons.txt`):

- `/stt-hotkey-start` answers `success: true`; its answer notes the hotkey as "F9 (falls evdev
  installiert)" and names no missing package. Eight seconds later the status is `ready`, although
  nothing is loaded or checked. The model is loaded at the first recording, and that fails at the
  missing `sounddevice`. `evdev`, needed for the hotkey itself, exists for Linux only; only the
  daemon's log says that the hotkey is deactivated. The daemon starts with the recommended 1.6 GB
  model, where `/stt-once` starts with `tiny`.
- With an interpreter that has no speech package at all, the daemon reports `ready` as well
  (`transcripts-first-run.txt`, runs 18 and 19).
- `/stt-record start` answers "Aufnahme gestartet"; `/stt-record get` answers `success: true` with
  `transcript: null` and `status: "error"`, without the reason that the status file holds.
- `/stt-arm` fails: the daemon behind it imports RealtimeSTT. The README names that package only as
  the install line of the `local` provider; its section on `/stt-arm` names none. The daemon writes
  its log into the plugin directory.
- `/stt-arm` keeps its pid file in the plugin directory, or wherever `STT_ARM_PID_FILE` points
  (read in `commands/stt-arm.cjs`); the hotkey daemon keeps a file of the same name and the status
  file in the runtime folder. `stt_daemon.py` writes only its log.

### 10. Error reporting

Ten calls in which nothing could be done or something was missing show no rule for the `success`
field and the exit code (page 09): "nothing to do" is an error for `/stt-disarm` and a success for
`/stt-hotkey-stop`; `/stt-models` exits 0 after `success: false`; `/stt-record` exits 0 with
`daemon_not_running`; the provider exits 0 when the speech packages are missing, the wrapper
around it exits 1; `stt_daemon.py` exits 0 with no output when RealtimeSTT is missing.

## Smaller findings

- Two spellings of the umlauts in the German messages, dropped (`Ausgewahlt`, `Grosse`, `fur`) and
  written as letters (`Ausgewaehlt`, `Verfuegbar`, `laeuft`), and German and English in one table.
- Two front doors with different defaults: `commands/stt-once.cjs` starts with provider `fast`,
  `commands/stt-once-improved.cjs` with provider `cloud`.
- The README's Commands section describes `/stt-once`, `/stt-arm` and `/stt-disarm`. The hotkey
  commands, `/stt-record` and `/stt-models` appear only in the file tree, and
  `install-stt-commands.sh` links the three described commands and `/stt-models`.
- The model list exists four times (manifest, menu `commands/stt-models.cjs`, `stt_models.py`,
  `stt_model_cache.py`, which `stt_model_downloader.py` shows), with three wordings and two number
  formats (`1.6 GB`, `1600 MB`). The cache list carries `turbo` instead of `distil-large` (read in
  the code).

## Method

- The commands were started the way the README's installer links them: as the scripts in
  `commands/`, with the JSON on standard input. The hotkey scripts, which the installer does not
  link, were started the same way. No slash command ran in a host.
- The recording is replaced. A WAV file synthesized from one German and one English sentence
  (8.7 s and 8.0 s) stands in for the microphone: the capture driver loads `stt_fast_local.py`,
  replaces `record_audio` with a function that returns this file and calls `main()`. The recording
  itself never ran; decoding and transcribing are the product's code.
- Profile folder, configuration folder, runtime folder and model cache were redirected to a
  capture folder. Nothing in the user's profile was changed.
- Three states of the code. Public `main` is 87e9985. Commit b6b930f lies 27 commits ahead of it
  and is the "before" state of the transcription comparison and of the test count in check 12. The
  code of this branch, as captured and checked, is commit ffd328c, 31 commits ahead of `main`; this
  folder is added on top of it. Public `main` itself was not captured; its provider hands over the
  same file path (read).
- The captures of this branch were made from the working tree before the commits, between 08:20
  and 08:52. The last change to a file they execute was made at 08:10; the commits 255170d and
  e3f1eae contain these files unchanged.
- GitHub pages were rendered signed-out, in a headless browser started with an empty profile, and
  cut to the relevant regions. Headless screenshots have no address bar.
- The transcripts are the raw captures with local paths and names replaced. Where lines were left
  out, the count stands in place. On the pages a capture is cut to the lines that matter; the
  caption says so. Lines without a command (process lists, file sizes, directory listings) were
  written by the capture script between the calls. `[exit]` lines come in two forms, from two
  versions of the script: `[exit] 0` and `[exit] exit=0 wall=2.8s`.
- The pages are meant to be read at full size; the transcripts hold every line as text.
- Each page was read against its transcript before it was published here.

## Environment

Windows 11, CPU only (AMD Ryzen 5 5500U, 6 cores / 12 threads, 19 GB RAM). Python 3.12.13,
faster-whisper 1.2.1, ctranslate2 4.9.1, av 19.0.2, huggingface_hub 2.5.0, pyaudio 0.2.14,
Node 26.13.1. The first-run transcript used a Python 3.11 with none of the speech packages, as on
a machine before any `pip install`.

## Automated checks

`transcripts-checks.txt` holds the output of the four commands, run on this tree (the branch at
ffd328c plus this folder), before and after the fixes of the second round:

- `ruff check .`: All checks passed!
- `pytest -q`: 578 passed, 1 skipped before the fixes; 583 passed, 1 skipped after them
- `node --test tests/commands.test.cjs`: 7 pass, 0 fail
- `python scripts/check_public_hygiene.py`: 0 findings

The count of 578 holds only on a tree without a local virtual environment. With the setup that
CONTRIBUTING.md describes, two tests of `tests/test_repo_hygiene.py` failed before the second
round: they scanned the packages of the virtual environment as if they were repository content,
while the gate itself looked at other files and found nothing. The second round gave the test
the file list of the gate; see QA-VERIFICATION.md.

## Not tested

- Other systems than Windows: Linux, macOS, WSL.
- A real microphone, real speech and recordings longer than one sentence.
- The `cloud` provider (needs an API key), the `gemini` provider (needs the Gemini CLI, installed
  and authenticated) and the `local` provider (RealtimeSTT).
- The slash commands in a running host.
- A connection fast enough for the recommended model to fit into the 180 second limit.
- Whether a process of the provider survives the timeout of the first use.
- The 1.6 GB download of the recommended model itself: the measurement of check 6 is derived
  from the download of `tiny` and the speed of the line.
