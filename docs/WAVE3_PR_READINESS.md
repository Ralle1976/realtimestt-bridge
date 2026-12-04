# Wave 3 PR Readiness: Consolidation Branch to `main`

Branch: `fleet/job-mx9c5kyy-b73c39`
Base: `origin/main` (branch is up to date with `main`, no conflicts)
Target: `main`, maintainer review required, no direct push
Checked: 2026-12-04

## Gate Results

Run on Linux (Ubuntu, Python 3.12.3, Node 22) on the branch head:

| Gate | Command | Result |
|------|---------|--------|
| Lint | `ruff check .` | PASS, 0 findings |
| Python tests | `pytest -q` | PASS, 705 passed, 0 failed |
| Node wrapper tests | `node --test tests/commands.test.cjs` | PASS, 10/10 |
| Public hygiene | `python scripts/check_public_hygiene.py` | PASS, 0 findings across 132 files |

The earlier [Wave 3 QA report](WAVE3_QA_REPORT.md) was produced on Windows.
The Linux run is the one that matches CI (`ubuntu-latest`) and found the
failure below, which the Windows run masked.

## Fix Applied on This Branch

`tests/test_hotkey_status.py` failed on Linux with two tests: a PID file that
names another user's process answered `running: true`, so the status command
reported a daemon that was not there.

- `stt_common.is_process_running()` now answers `False` when the OS refuses
  the signal check (POSIX `EPERM`, Windows `ERROR_ACCESS_DENIED`). The daemon
  runs as the current user, so a PID owned by someone else is a leftover from
  PID reuse and must not block the next start.
- The now unused `_WIN_ERROR_ACCESS_DENIED` constant is gone.
- `upgrade-stt.sh` is executable, like `install-stt-commands.sh`.

## Zero-Leak Evidence

- Working tree, full branch diff (`origin/main..HEAD`) and commit history were
  scanned for secret formats, tracked `.env` files, private key blocks,
  absolute Windows/Linux/macOS home paths, private IPv4 addresses and
  AI/agent trailers: 0 findings.
- All 13 screenshots under `docs/visual-proof/` were OCR-scanned. No local
  paths, usernames, hostnames, e-mail addresses, IP addresses or tokens are
  visible in them.
- The only personal identifier in the tree is the maintainer handle
  `Ralle1976` in the README, the plugin manifest and `CONTRIBUTING.md`, which
  is intentional.

## Merge Instructions

1. Open a pull request from `fleet/job-mx9c5kyy-b73c39` into `main`; the CI and
   Public Hygiene workflows both run on `pull_request`.
2. Review the diff as a whole. The branch carries the wave 1-3 history, so the
   comparison is `origin/main...fleet/job-mx9c5kyy-b73c39`.
3. Merge after both workflows pass. Commits from before the DCO policy are
   grandfathered ([CONTRIBUTING.md](../CONTRIBUTING.md)); the commits added by
   this job are signed off.
4. No deployment or publish step belongs to this branch.

## PR Description Draft

```
Wave 3: doctor, real audio errors, Windows portability and public hygiene

- /stt-doctor reports everything a recording needs before the user speaks
- Microphone and API-key failures are named before recording starts
- Model selection honours the requested model and refuses a missing one
- Windows portability fixes for the test suite
- Zero-leak public hygiene gate plus CI for lint, tests and Node wrappers
- Fix: a foreign PID in the daemon PID file counts as a leftover (Linux CI)
```

Closes no issue; the wave is documented in `docs/WAVE3_QA_REPORT.md` and in
the visual proof folder.
