"""Regressions of the hygiene gate found by the test review of 2026-12-02.

Each test pins a leak or a setup error the gate let through or reported
wrongly. The helpers come from test_check_public_hygiene.py.
"""

import pytest
from test_check_public_hygiene import (
    DENYLIST_VAR,
    TOKEN,
    assert_findings,
    make_repo,
    run_gate,
    write,
)

ENCRYPTED_KEY = "".join(["-----BE", "GIN ENCRYPTED PRI", "VATE KEY-----"])
TRAILER_NO_SPACE = "".join(["Co-", "Authored-", "By:assistant@example.invalid"])


@pytest.fixture
def repo(tmp_path):
    """A temporary git repository holding a copy of the gate under test."""
    return make_repo(tmp_path)


@pytest.mark.parametrize("directory", ["venv", "node_modules", ".pytest_cache"])
def test_fallback_below_skipped_name(tmp_path, directory):
    """Only names below the root decide what the fallback skips.

    The fallback matched the directories above the repository too: checked
    out under a directory called "venv", it skipped every file and passed.
    """
    root = make_repo(tmp_path / directory)
    write(root, "leaked.txt", f"token={TOKEN}\n")

    result = run_gate(root, path=tmp_path)

    assert_findings(result, "leaked.txt:1: potential secret (github-token)")


def test_encrypted_key_block(repo):
    """An encrypted private key is a private key; only the plain headers were known."""
    write(repo, "key.txt", f"{ENCRYPTED_KEY}\nMIIBvTBXBgkqhkiG9w0BBQ0w\n")

    result = run_gate(repo)

    assert_findings(result, "key.txt:1: potential secret (private-key-block)")


def test_denylist_with_bom(repo, tmp_path):
    """A byte order mark turned the first rule into one that matches nothing."""
    write(repo, "notes.txt", "codename project-falcon\n")
    denylist = write(tmp_path, "denylist.txt", "project-falcon\n")
    denylist.write_bytes(b"\xef\xbb\xbf" + denylist.read_bytes())

    result = run_gate(repo, denylist=denylist)

    assert_findings(result, "notes.txt:1: matched extra-denylist:1")


def test_broken_denylist_regex_exits_2(repo, tmp_path):
    """An invalid `regex:` rule ended in a traceback with the exit code of a leak."""
    write(repo, "notes.txt", "notes\n")
    denylist = write(tmp_path, "denylist.txt", "regex:([unclosed\n")

    result = run_gate(repo, denylist=denylist)

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.startswith(f"ERROR: {DENYLIST_VAR} line 1: invalid regex")


@pytest.mark.parametrize("prefix", ["", "\ufeff"], ids=["plain", "bom"])
def test_trailer_without_space(repo, prefix):
    """A trailer needs no blank after the colon, and a BOM does not hide it."""
    write(repo, "CHANGELOG.md", f"{prefix}{TRAILER_NO_SPACE}\n")

    result = run_gate(repo)

    assert_findings(result, "CHANGELOG.md:1: commit trailer artifact")
