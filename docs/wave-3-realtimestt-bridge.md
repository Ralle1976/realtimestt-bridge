# Wave 3 → Wave 4: Übergabe realtimestt-bridge

**Datum:** 2026-12-04 · **Job:** `fleet/job-mx9c5kyy-b73c39` (PR-Readiness und Wave-Handover)
**Stand:** `fleet/job-mx9c5kyy-b73c39` @ `d6a15fa`, 48 Commits vor `origin/main`, 0 dahinter, merge-tree konfliktfrei.

## Was die Welle gelandet hat

- `/stt-doctor` prüft Python, Pakete je Provider, Modell, Mikrofon und API-Key
  in einem Lauf, bevor der Nutzer sprechen soll.
- Mikrofon- und API-Key-Fehler werden benannt, bevor die Aufnahme startet.
- Die Modellauswahl folgt dem angeforderten Modell und verweigert ein fehlendes
  Modell, statt still ein anderes zu nehmen.
- Windows-Portabilität der Testsuite, Public-Hygiene-Gate und CI für Lint,
  Tests und Node-Wrapper.

## Gates auf dem Branch-Kopf (Linux, CI-Plattform)

| Gate | Ergebnis |
|------|----------|
| `ruff check .` | 0 Findings |
| `pytest -q` | 705 passed, 0 failed |
| `node --test tests/commands.test.cjs` | 10/10 |
| `python scripts/check_public_hygiene.py` | 0 Findings über 133 Dateien |

Details und Merge-Schritte: [WAVE3_PR_READINESS.md](WAVE3_PR_READINESS.md).

## Behoben in dieser Welle

`is_process_running()` wertet POSIX-`EPERM` und Windows-`ACCESS_DENIED` jetzt
als "nicht unser Prozess": eine PID-Datei, die auf einen fremden Nutzer zeigt,
ist ein Überbleibsel und blockiert den nächsten Start nicht mehr. Zwei Tests in
`tests/test_hotkey_status.py` waren auf Linux rot; der frühere Windows-Lauf
hatte sie über den `OpenProcess`-Pfad maskiert. `upgrade-stt.sh` ist zudem
ausführbar.

## Zero-Leak-Nachweis

Arbeitsbaum, kompletter Branch-Diff `origin/main..HEAD` und Commit-History
wurden auf Secrets, getrackte `.env`-Dateien, absolute lokale Pfade, private
IPv4-Adressen und KI-Trailer geprüft: 0 Findings. Alle 13 Screenshots unter
`docs/visual-proof/` wurden per OCR geprüft: keine lokalen Pfade, Benutzernamen,
Hostnamen, E-Mails, IPs oder Tokens sichtbar. Einziger Personenbezug ist der
gewollte Maintainer-Handle `Ralle1976`.

## Für Wave 4

- PR von `fleet/job-mx9c5kyy-b73c39` nach `main` öffnen; CI und Public Hygiene
  laufen bei `pull_request`. Merge erst nach grünen Checks, danach kein
  Deploy und kein Publish.
- Offene, nicht blockierende Empfehlung: `windows-latest` zusätzlich in
  `.github/workflows/ci.yml` aufnehmen, damit Windows-Regressionen in der
  PR-CI auffallen.
- `WAVE3_QA_REPORT.md` beruht auf dem Windows-Lauf; die Linux-Zahlen und der
  EPERM-Befund stehen in `WAVE3_PR_READINESS.md`.
