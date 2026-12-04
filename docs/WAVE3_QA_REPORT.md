# Wave 3 QA, Zero-Leak & Buyer-Veto Report

Base branch: `origin/fleet/job-mx939jdm-b5b795` (`795b215`)
QA branch: `fleet/job-mx97ubjd-d69b6c`
Target: `realtimestt-bridge` (Public Repo)

## 1. Project Gates Summary

All gates were executed on `fleet/job-mx97ubjd-d69b6c` after applying the Windows test-portability fixes below:

| Gate | Command | Result | Notes |
|------|---------|--------|-------|
| Lint | `ruff check` | PASS | 0 warnings/errors |
| Node wrapper tests | `node --test tests/commands.test.cjs` | PASS | 10/10 tests passed (387 lines, ~2.8s) |
| Public hygiene gate | `python scripts/check_public_hygiene.py` | PASS | 0 findings |
| Python test suite | `pytest` | PASS | 697 passed, 8 skipped on Windows (6 POSIX install-script tests + 2 symlink tests) |

## 2. Windows Test-Portability Fixes Applied

Running the full `pytest` suite on Windows uncovered 8 failures (3 root causes) that were masked by the Linux-only CI runner (`ubuntu-latest`):

1. **`tests/test_arm_wrapper.py` (`test_arm_ignores_stale_pid_file`)**: Replaced `subprocess.Popen(["true"])` (missing on Windows) with `[sys.executable, "-c", "pass"]`.
2. **`tests/test_hotkey_dependencies.py` (`test_missing_recording_packages_lists_the_package`)**: Isolated `stt_common.RECORDING_PACKAGES` via `monkeypatch` so the test does not fail when `faster-whisper` is absent from the host environment.
3. **`tests/test_install_scripts.py`**: Skipped POSIX `bash` installer tests on `sys.platform == "win32"`, where WSL `bash` cannot execute raw Windows temp paths or create POSIX symlinks in `~/.claude/commands`.

## 3. Zero-Leak Diff Scan (`origin/main..HEAD`)

- `python scripts/check_public_hygiene.py`: **0 findings**.
- Manual diff scan against `origin/main`:
  - No private local filesystem paths (proof transcripts use `<user>` placeholders).
  - No private IP addresses or internal hostnames.
  - No real API keys, tokens, or `.env` secrets.
  - No AI-agent workflow artifacts or `Co-Authored-By` trailers.

## 4. Buyer-Veto, UX & Scope Check

### Substitution Check
- While a minimal script can wrap `faster-whisper` or `openai`, `realtimestt-bridge` combines four transcription backends, a standalone hotkey daemon, a unified model catalog/cache manager, a Node/Python bridge with strict input/PID validation, `/stt-doctor` pre-flight diagnostics, and an automated offline test + public-hygiene suite. Verdict: **PASS**.

### `/stt-doctor` JSON Output & CLI UX
Verified live via `node commands/stt-doctor.cjs` with `{}`, `{"provider":"cloud"}`, and `{"provider":"invalid"}`:
- **Exit-code parity**: `success: false` consistently returns exit code `1`; invalid inputs return structured JSON (`error_type`, `message`, `retryable: false`).
- **Actionable diagnostics**: Reports `python`, `packages_*`, `model`, `microphone`, and `api_key` in one pass, downgrading unrelated provider failures to `warn` with `(not needed for the <provider> provider)`.
- **Environment accuracy**: `fixes` emits the exact `sys.executable -m pip install ...` command and `/stt-models` download payload.
- **Privacy**: Microphone is not opened unless `"microphone": true` is explicitly passed.

### CI & `tests/commands.test.cjs` Scope
- `tests/commands.test.cjs` is 387 lines (10 tests) covering `lib/stt-runtime.cjs` and all `commands/*.cjs` wrappers offline.
- `.github/workflows/ci.yml` runs `ruff check .`, `pytest -q`, and `node --test tests/commands.test.cjs` on `ubuntu-latest` (Python 3.12, Node 20).
- `.github/workflows/hygiene.yml` runs `python scripts/check_public_hygiene.py` on `ubuntu-latest`.
- **Recommendation (non-blocking)**: Consider adding `windows-latest` to `.github/workflows/ci.yml` in a future wave so Windows regressions are caught in PR CI automatically.

## 5. Verdict

**PASS** — Ready for review/merge decision by maintainer. No push or PR was created against `main`.
