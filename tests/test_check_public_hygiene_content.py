"""Content rules of scripts/check_public_hygiene.py, the "zero leak" gate.

What the gate looks for inside text files: credential formats, absolute user
paths, private addresses, the AI co-author trailer and the optional extra
denylist. Which files it scans and how it judges file names is covered by
test_check_public_hygiene.py, which also provides the helpers used here.

All samples are assembled at runtime from fragments and written into the
temporary repositories only. The gate scans these files too, so a literal
sample would fail it on the public repository.
"""

import pytest
from test_check_public_hygiene import (
    DENYLIST_VAR,
    TOKEN,
    assert_findings,
    assert_passes,
    make_repo,
    run_gate,
    write,
)

CO_AUTHOR = "".join(["Co-", "Authored-", "By: assistant <assistant@example.invalid>"])
SECRET_SAMPLES = [
    ("github-token", ["gh", "p_", "K" * 36]),
    ("github-pat", ["github_", "pat_", "A" * 30]),
    ("api-key-sk", ["s", "k-proj-", "b" * 30]),
    ("api-key-sk", ["s", "k-ant-api03-", "c" * 26]),
    ("google-api-key", ["AI", "za", "Q" * 33]),
    ("aws-access-key", ["AK", "IA", "Z" * 16]),
    ("slack-token", ["xo", "xp-", "1" * 20]),
    ("private-key-block", ["-----BE", "GIN OPENSSH PRI", "VATE KEY-----"]),
]
SECRET_IDS = [
    "github-token",
    "github-pat",
    "openai-key",
    "anthropic-key",
    "google-api-key",
    "aws-access-key",
    "slack-token",
    "private-key-block",
]
USER_PATHS = [
    ("absolute Windows user path", ["C:", "\\Users\\", "jdoe", "\\Projects\\demo"]),
    ("absolute Windows user path", ["c:", "\\users\\", "jdoe", "\\demo"]),
    ("absolute Linux home path", ["/ho", "me/jdoe", "/.config/app"]),
    ("absolute macOS home path", ["/Us", "ers/jdoe", "/Library/Preferences"]),
]
# Every user name the gate accepts, written as a Linux home path.
PLACEHOLDER_USERS = (
    "app codespace default dev example me node public runner shared ubuntu user username "
    "vscode your-user your_user yourname youruser"
).split()
PLACEHOLDER_PATHS = [["/ho", "me/", name, "/project"] for name in PLACEHOLDER_USERS]
PLACEHOLDER_PATHS += [
    ["C:", "\\Users\\", "runner", "\\work"],
    ["C:", "\\Users\\", "YourUser", "\\source"],
    ["/ho", "me/<user>/", "project"],
    ["/Us", "ers/.../", "project"],
]
PRIVATE_IPS = [
    ("192", "168", "1", "50"),
    ("10", "20", "30", "40"),
    ("172", "20", "10", "5"),
    ("172", "31", "255", "254"),
]
# Every address the gate accepts as an example.
EXAMPLE_IPS = [
    ".".join(octets)
    for octets in (
        ("10", "0", "0", "0"),
        ("10", "0", "0", "1"),
        ("172", "16", "0", "0"),
        ("172", "16", "0", "1"),
        ("192", "168", "0", "0"),
        ("192", "168", "0", "1"),
        ("192", "168", "1", "0"),
        ("192", "168", "1", "1"),
        ("192", "168", "1", "100"),
    )
]
# Subnet notation of any other private address is documentation as well.
EXAMPLE_IPS += [".".join(["10", "99", "0", "0"]) + cidr for cidr in ("/8", "/12", "/16")]
EXAMPLE_IPS += [".".join(["172", "20", "10", "5"]) + "/24", "8.8.8.8"]


@pytest.fixture
def repo(tmp_path):
    """A temporary git repository holding a copy of the gate under test."""
    return make_repo(tmp_path)


@pytest.mark.parametrize(("rule", "parts"), SECRET_SAMPLES, ids=SECRET_IDS)
def test_secret_format_detected(repo, rule, parts):
    """Each supported credential format is reported with its rule and line."""
    secret = "".join(parts)
    write(repo, "settings.py", f"import os\nTOKEN = '{secret}'\n")

    result = run_gate(repo)

    assert_findings(result, f"settings.py:2: potential secret ({rule})")


@pytest.mark.parametrize("hint", ["xxxx", "example", "your"])
def test_placeholder_key_allowed(repo, hint):
    """READMEs show key-shaped placeholders; those are not credentials."""
    write(repo, "README.md", "".join(["s", "k-proj-", hint, "a" * 30]) + "\n")

    result = run_gate(repo)

    assert_passes(result, files=2)


def test_invalid_utf8_still_scanned(repo):
    """A stray byte must not hide a secret that shares its line."""
    write(repo, "notes.txt", b"caf\xe9 token=" + TOKEN.encode() + b"\n")

    result = run_gate(repo)

    assert_findings(result, "notes.txt:1: potential secret (github-token)")


def test_binary_files_skip_content(repo):
    """Binary formats carry no text; the files still count as scanned."""
    write(repo, "logo.png", f"token={TOKEN}\n")
    write(repo, "blob.dat", b"\x00\x01token=" + TOKEN.encode())

    result = run_gate(repo)

    assert_passes(result, files=3)


@pytest.mark.parametrize(
    ("reason", "parts"), USER_PATHS, ids=["windows", "win-lower", "linux", "mac"]
)
def test_private_user_path(repo, reason, parts):
    """An absolute home path names a private user and breaks on other machines."""
    write(repo, "setup.md", "Edit " + "".join(parts) + "\n")

    result = run_gate(repo)

    assert_findings(result, f"setup.md:1: {reason}")


@pytest.mark.parametrize("parts", PLACEHOLDER_PATHS, ids=lambda parts: "".join(parts))
def test_placeholder_user_path(repo, parts):
    """Placeholder users are the portable way to document a home path."""
    write(repo, "setup.md", "Edit " + "".join(parts) + "\n")

    result = run_gate(repo)

    assert_passes(result, files=2)


def test_mapped_drive_path(repo):
    """A mapped network drive is an absolute path of one specific machine."""
    write(repo, "notes.md", "Backup: " + "".join(["G:", "\\clients", "\\acme"]) + "\n")

    result = run_gate(repo)

    assert_findings(result, "notes.md:1: absolute local drive path")


@pytest.mark.parametrize("octets", PRIVATE_IPS, ids=lambda octets: ".".join(octets))
def test_private_ip_address(repo, octets):
    """A concrete private address maps the author's network; docs need no real one."""
    write(repo, "network.md", "Proxy: " + ".".join(octets) + ":8080\n")

    result = run_gate(repo)

    assert_findings(result, "network.md:1: non-example private IPv4 address")


def test_example_ip_addresses(repo):
    """Example addresses, subnets in CIDR notation and public addresses are text."""
    write(repo, "network.md", "\n".join(EXAMPLE_IPS) + "\n")

    result = run_gate(repo)

    assert_passes(result, files=2)


@pytest.mark.parametrize("variant", [CO_AUTHOR, CO_AUTHOR.lower()], ids=["canonical", "lower"])
def test_coauthor_trailer(repo, variant):
    """The AI co-author trailer is a workflow artifact; inside a sentence it is prose.

    Git and GitHub honor the trailer whatever the letter case, so any case is one.
    """
    write(repo, "CHANGELOG.md", f"A {variant} inside a sentence is prose.\n{variant}\n")

    result = run_gate(repo)

    assert_findings(result, "CHANGELOG.md:2: commit trailer artifact")


def test_all_findings_in_one_run(repo):
    """Every leak is listed at once: fixing one must not reveal the next."""
    write(repo, "deploy.md", f"token={TOKEN}\nProxy: {'.'.join(PRIVATE_IPS[1])}\n")
    write(repo, "docs/setup.md", "Edit " + "".join(["/ho", "me/jdoe"]) + "\n")

    result = run_gate(repo)

    assert_findings(
        result,
        "deploy.md:1: potential secret (github-token)",
        "deploy.md:2: non-example private IPv4 address",
        "docs/setup.md:1: absolute Linux home path",
    )


def test_denylist_match_fails(repo, tmp_path):
    """A denylist names what else must stay private in this specific repository.

    Literal and `regex:` entries match regardless of letter case. The reported
    number is the line of the rule in the denylist file, so the entry that fired
    can be found below comments and blank lines.
    """
    write(repo, "notes.txt", "Client: Acme-Corp-Project\nCodename Project_Falcon\n")
    rules = "# client codenames\n\nacme-corp-project\nregex:project[-_]falcon\n"
    denylist = write(tmp_path, "denylist.txt", rules)

    result = run_gate(repo, denylist=denylist)

    assert_findings(
        result,
        "notes.txt:1: matched extra-denylist:3",
        "notes.txt:2: matched extra-denylist:4",
    )


def test_denylist_without_match(repo, tmp_path):
    """Rules that do not occur in the repository leave the gate green.

    Comment and blank lines are not rules, even when the comment repeats a
    line of the file: an empty line as a rule would match every line.
    """
    write(repo, "notes.txt", "# Public notes\n")
    denylist = write(tmp_path, "denylist.txt", "# Public notes\n\nacme-corp-project\n")

    result = run_gate(repo, denylist=denylist)

    assert_passes(result, files=2)


def test_denylist_entry_is_literal(repo, tmp_path):
    """A plain entry is matched literally; only `regex:` entries are patterns."""
    write(repo, "notes.txt", "host acme-server\n")
    denylist = write(tmp_path, "denylist.txt", "acme.server\n")

    result = run_gate(repo, denylist=denylist)

    assert_passes(result, files=2)


def test_denylist_ignores_surrounding_space(repo, tmp_path):
    """Indentation and trailing blanks around an entry never hide a rule.

    Taken literally, a padded entry would match nothing and a line of only
    blanks would match nearly everything.
    """
    write(repo, "notes.txt", "Client: Acme-Corp-Project\n")
    denylist = write(tmp_path, "denylist.txt", "  # client codenames\n \n  acme-corp-project  \n")

    result = run_gate(repo, denylist=denylist)

    assert_findings(result, "notes.txt:1: matched extra-denylist:3")


@pytest.mark.parametrize("as_directory", [False, True], ids=["missing", "directory"])
def test_missing_denylist_exits_2(repo, tmp_path, as_directory):
    """A broken denylist setup is a configuration error, not a leak: exit code 2."""
    denylist = tmp_path / "denylist.txt"
    if as_directory:
        denylist.mkdir()

    result = run_gate(repo, denylist=denylist)

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == f"ERROR: {DENYLIST_VAR} not found: {denylist}\n"
