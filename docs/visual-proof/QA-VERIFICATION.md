# QA verification: the gate on the branch, checked again

**Verdict: still not ready to publish.** Two of the defects the first round found are
fixed on this branch, one more defect that the first round missed is fixed here, and the
evidence bundle itself had a hole in it: the file that was supposed to hold the output of
the automated checks was empty.

This document is the second round. It does not repeat the pages of
[README.md](README.md); it checks them, adds what the first round did not measure, and
records what was changed after the pages were made. The pages 01 to 11 document the tree
of commit `ffd328c`; the changes listed under "Fixed after the pages were made" came
after that commit and are not on the pages.

Date: 2026-12-04. Branch: `fleet/job-mx8ld0lt-b720ac`, on top of `ffd328c`, 31 commits
ahead of the public `main` (`87e9985`).

## What was done differently

- The pages were read against their transcripts, and the numbers of the scorecard were
  checked against the code and against the repository itself, not only against the
  transcripts.
- Three of the findings were reproduced from scratch on this machine: the default
  provider before and after the fix, the daemon without the speech packages, and the four
  automated gates. `transcripts-qa-verification.txt` and `transcripts-checks.txt` hold the
  raw output.
- The plugin reference of the host was read again, to confirm that the command format of
  the manifest is still not one of the documented ones.

## The twelve checks, checked again

| # | Check | Before | Now | What was done |
|---|---|---|---|---|
| 1 | A new user can get the files | PASS | PASS | The diff of the README between `main` and this branch shows the old path to `~/claude-code-multimodel/plugins/...` replaced by a clone of the public repository. Public `main` shows the old text until this branch is merged. |
| 2 | The slash commands register in the host | FAIL | FAIL | Confirmed a second time against the plugin reference: `commands` takes "Path, array of paths, or object" of `.md` files or directories, `agents` takes "Path, or array of paths". The manifest offers an array of objects for both. No host was available. |
| 3 | `/stt-once` transcribes | PASS | PASS | Reproduced live: the provider of commit `b6b930f` fails with `open() got an unexpected keyword argument 'metadata_errors'`, the provider of this branch transcribes the same file with the same interpreter. |
| 4 | Accuracy of the default model | PASS* | PASS* | Still weak evidence. The own sample of this round: `tiny` makes four deviations on the German sentence ("testes" for Test der, "schaen" for schön, "dictiere" for diktiere, "F-1-Fiertel, er" für die Transkription). The order of magnitude of the first round's result is confirmed. |
| 5 | Speed and identity of the recommended model | FAIL | FAIL | Unchanged in the code: `distil-de` maps to `large-v3-turbo`, which is `mobiuslabsgmbh/faster-whisper-large-v3-turbo`, the multilingual model, not a distilled German one. The catalog still announces `~0.5-1s`. The measurement method was checked against a known value: `tiny` was measured at 0.73 s for 10.9 s of German audio, close to the 2-3 s of the README. |
| 6 | First use of the recommended model | FAIL | FAIL | A new measurement supports it: the download of `tiny` (75 MB) took 69.7 s at about 1.1 MB/s on this machine. At that rate the 1.6 GB of `distil-de` need about 25 minutes against the 180 s limit of the wrapper. The timeout is not an artefact of a slow line. |
| 7 | `select` in the model manager | FAIL | FAIL | Confirmed in the code: `commands/stt-once.cjs` takes the model of the call and falls back to the constant `"tiny"`. The file of the selected model is read by the model manager, not by the transcription. |
| 8 | Model sizes and descriptions | PASS | PASS | All four lists carry `tiny` with 75 MB, `distil-de` with 1.6 GB and `distil-large` as "English only (same download as distil-en)". |
| 9 | Daemons on Windows | FAIL | partly fixed | The false "ready" is fixed on this branch, see below. Still open: `/stt-arm` needs the package `RealtimeSTT`, the hotkey needs `evdev`, which exists for Linux only, and the daemon announces the 1.6 GB model while `/stt-once` starts with `tiny`. |
| 10 | Error reporting | FAIL | FAIL | Unchanged: the success field and the exit code still contradict each other. |
| 11 | Automated checks | PASS | PASS, corrected | The first round's "578 passed, 1 skipped" holds only on a tree without a local virtual environment. With the setup that CONTRIBUTING.md describes, two tests fail. See "Fixed after the pages were made", first point. The gates now run green: 583 passed, 1 skipped, ruff clean, 7 command tests, 0 hygiene findings. |
| 12 | Did the tests catch defect 3? | NO | NO | The tests of the first round compare the samples that reach the model, but an install with the real packages is still not part of the run. |

## Fixed after the pages were made

### 1. The hygiene test broke every checkout with a local virtual environment

`scripts/check_public_hygiene.py` takes its file list from `git ls-files`, so it sees the
tracked files and the untracked ones that `.gitignore` does not hide. `tests/test_repo_hygiene.py`
walked the working tree with `rglob` instead and skipped a fixed list of directories that
did not contain the virtual environments. `.gitignore` lists `.venv/`, `venv/` and `env/`,
and CONTRIBUTING.md tells the contributor to install the dev requirements, so a local
virtual environment in the checkout is the normal case.

The result: 816 false findings in the packages of the virtual environment and two failed
tests, among them `shell=True` in a third-party file and paths like
`/home/<user>/...` in the pytest sources. The zero-leak gate itself said "0 findings" in
the same run, because it looks at different files. The two did not agree with each other.

**Fix.** The test takes its file list from the gate now, so both look at the same files.
Two tests were added: one proves that a virtual environment in the checkout is not
scanned, the other that the test scans exactly the files of the gate.

### 2. The daemon reported itself ready without being able to record

`stt_hotkey_daemon.py` loads its packages lazily, at the first recording, and wrote
`"status": "ready"` into its status file right after the start. Reproduced on this
machine with an interpreter without `faster-whisper` and `sounddevice`:

```
before:  {"status": "ready", "pid": 31016, "model": "distil-de"}
after:   {"status": "error", "pid": 40168, "model": "distil-de",
          "message": "Fehlende Pakete: faster-whisper, sounddevice"}
```

**Fix.** The daemon checks the packages of a recording before it reports itself as ready,
and names the missing ones. The daemon keeps running: the file triggers still work, and
the status tells the user what is missing.

### 3. The proof of the automated checks was an empty file

`transcripts-checks.txt` was empty, although this folder's README and the page 10 name it
as the proof of check 11.

**Fix.** The file holds the output of the four gates, before and after the fixes above.
The long finding lists of the failed run are shortened; the count stands in place.

## Further findings of this round

- The pages and the scorecard of the first round were compared with the repository:
  `main` is `87e9985`, `b6b930f` lies 27 commits ahead of it, this branch 31 commits ahead
  of it. All three numbers in the README of this folder are correct.
- The bundle holds no local path, no account name and no private address. The zero-leak
  gate scans it and finds nothing.
- `stt_hotkey_daemon.py` has 555 lines and is therefore over the limit of 500 lines that
  the project sets for itself. It was over that limit before this round. Splitting it is
  a change of its own and was not done here.

## What was deliberately not changed

The catalog of the models announces `~0.5-1s` for `distil-de`, which is wrong. It was not
corrected here on purpose: the pages 05 and 07 show that catalog, and a data change in the
middle of a proof makes the evidence inconsistent with the code. The same applies to the
other entries of the scorecard that need a decision from the maintainer.

## The decisions that are still open

Ordered by what they cost a buyer. Decisions 3, 4 and the model half of 6 were closed
on `fleet/job-mx8txvos-3014aa`; they stay listed with what was done, so that a later
round does not repeat the work.

1. **The format of the commands (check 2).** The manifest offers a format the host does
   not document. Either the commands become `.md` files, or the repository stops claiming
   that the manifest registers them. Until then a plugin install gives a plugin without
   commands. **Still open:** this needs a decision from the maintainer and a host to
   verify it in.
2. **The identity of the recommended model (check 5).** `distil-de` is the multilingual
   large-v3-turbo. The name, the description and the speed belong to a model that does
   not exist in the catalog. Either the catalog gets the truth, or the recommendation
   changes to a model that is there. **Still open:** the entry is a claim about a model,
   and correcting it changes what the recommendation means.
3. **The first use of a model (check 6).** The wrapper ends the call after 180 s, the
   download needs about 25 minutes on a normal line, and nothing is printed in between.
   **Closed.** `/stt-once` and the daemon check the model before the microphone opens and
   answer `model_not_downloaded` with the size and the download command, in under a
   second. No recording is taken for a model that is not there, and the download runs
   outside the call. The cost: a first use needs one explicit
   `/stt-models {"action": "download", ...}` step, which the README now documents.
4. **The selected model (check 7).** `select` writes a file that the transcription does
   not read. **Closed.** One resolver in `stt_model_cache.py` reads the selection;
   `/stt-once`, `stt_fast_local.py` and the hotkey daemon all use it, and the wrappers no
   longer overwrite it with a hardcoded default. An explicit `model` in the payload and
   `STT_MODEL` in the environment still win.
5. **One rule for the exit codes (check 10).** "Nothing to do" is an error for
   `/stt-disarm` and a success for `/stt-hotkey-stop`; `/stt-models` leaves with 0 after
   `success: false`. One table for the wrappers would end the contradiction. **Still
   open.**
6. **The package of `/stt-arm` (check 9).** The README names `RealtimeSTT` only as the
   install line of the `local` provider, and the section of `/stt-arm` names none.
   **Still open.** The model half is closed: the daemon uses the same selection and the
   same default as `/stt-once`, and reports a missing model in its status instead of a
   ready it cannot deliver.

## Not tested

- Systems other than Windows.
- A real microphone and real speech: the recording was replaced by a synthesized
  sentence, as in the first round.
- The slash commands in a running host: no host was available.
- The `cloud`, `gemini` and `local` providers.
- The `distil-de` download itself: the measurement of check 6 is derived from the
  download of `tiny` and the speed of the line, not from a 1.6 GB download.
