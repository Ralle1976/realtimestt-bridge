"""Behavior tests for scripts/check_public_hygiene.py, the "zero leak" gate.

These tests cover the gate as a whole: which files it scans, how it judges
file names, its exit codes and its output. The rules it applies to file
content live in test_check_public_hygiene_content.py.

The gate scans the repository it lives in: it derives the root from its own
location, not from the working directory. Each test therefore copies the
script into a temporary git repository and runs that copy as a subprocess, so
the real exit code is observable and the real repository is never modified.

Samples that look like a secret are assembled at runtime and written into the
temporary repositories only. The gate scans this file too: a literal sample
would fail it on the public repository.
"""

import os
import pathlib
import shutil
import subprocess
import sys

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "check_public_hygiene.py"
DENYLIST_VAR = "HYGIENE_EXTRA_DENYLIST_FILE"
PASSED = "Hygiene check PASSED: 0 findings across "
ENV_FILE = "forbidden environment file"
KEY_FILE = "forbidden private key/certificate file"
# Assembled from fragments at runtime, never written down as a whole.
TOKEN = "".join(["gh", "p_", "K" * 36])


def gate_env():
    """Process environment without the user's git configuration or denylist."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.pop(DENYLIST_VAR, None)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def git(root, *args):
    """Run git in a temporary repository, isolated from the user's git setup."""
    if shutil.which("git") is None:
        pytest.skip("the temporary repositories are set up with git")
    subprocess.run(["git", *args], cwd=root, env=gate_env(), check=True, capture_output=True)


def write(root, relative, content):
    """Create a file inside a repository; `content` may be text or bytes."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def run_gate(root, *, script=None, denylist=None, path=None):
    """Run the gate from `root` the way CI does and return the finished process.

    `path` replaces PATH; a directory without git forces the gate's fallback.
    """
    env = gate_env()
    if denylist is not None:
        env[DENYLIST_VAR] = str(denylist)
    if path is not None:
        env["PATH"] = str(path)
    script = SCRIPT if script is not None else root / "scripts" / SCRIPT.name
    return subprocess.run(
        [sys.executable, str(script)], cwd=root, env=env, capture_output=True, text=True
    )


def assert_passes(result, files):
    """Exit code 0, `files` files scanned, nothing on stderr."""
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{PASSED}{files} file(s).\n"
    assert result.stderr == ""


def assert_findings(result, *expected):
    """Exit code 1 and exactly the `expected` findings, reported on stderr."""
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == ""
    lines = result.stderr.splitlines()
    assert lines[0] == f"Hygiene check FAILED with {len(expected)} finding(s):"
    assert sorted(lines[1:]) == sorted(f"  - {finding}" for finding in expected)


def make_repo(tmp_path):
    """Create a git repository that holds a copy of the gate under test."""
    root = tmp_path / "repo"
    write(root, f"scripts/{SCRIPT.name}", SCRIPT.read_bytes())
    git(root, "init", "-q")
    git(root, "add", "-A")
    return root


@pytest.fixture
def repo(tmp_path):
    """A temporary git repository holding a copy of the gate under test."""
    return make_repo(tmp_path)


def test_clean_repo_passes(repo):
    """A clean repository passes; the count is the number of published files.

    The ignored log file exists on disk but is not part of that count.
    """
    write(repo, "README.md", "# demo\n")
    write(repo, ".gitignore", "*.log\n")
    write(repo, ".env.example", "API_KEY=\n")
    write(repo, "debug.log", "never published\n")

    result = run_gate(repo)

    assert_passes(result, files=4)


@pytest.mark.parametrize("tracked", [False, True], ids=["untracked", "tracked"])
def test_leak_found_before_commit(repo, tracked):
    """A leak is caught while the file is new, not only once it is committed."""
    write(repo, "notes.txt", f"token={TOKEN}\n")
    if tracked:
        git(repo, "add", "notes.txt")

    result = run_gate(repo)

    assert_findings(result, "notes.txt:1: potential secret (github-token)")


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        (".env", ENV_FILE),
        (".env.local", ENV_FILE),
        ("config/.env.production", ENV_FILE),
        (".ENV.backup", ENV_FILE),
        (".env.example", None),
        (".env.sample", None),
        (".env.template", None),
    ],
)
def test_env_file_names(repo, name, reason):
    """Real environment files carry credentials; only example variants may ship."""
    write(repo, name, "API_KEY=\n")

    result = run_gate(repo)

    if reason is None:
        assert_passes(result, files=2)
    else:
        assert_findings(result, f"{name}: {reason}")


@pytest.mark.parametrize(
    "name",
    [
        ".clauderc",
        ".cursorrules",
        ".windsurfrules",
        ".aider.conf.yml",
        ".aider.chat.history.md",
        ".aider.input.history",
        "AGENTS.md",
        "docs/agents.md",
        "claude.local.md",
        "id_rsa",
        "id_ed25519",
        "id_dsa",
        "id_ecdsa",
    ],
)
def test_agent_artifact_names(repo, name):
    """Agent, editor and SSH identity files belong to one machine, not to the repo."""
    write(repo, name, "local notes\n")

    result = run_gate(repo)

    assert_findings(result, f"{name}: forbidden local/agent artifact filename")


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("server.pem", KEY_FILE),
        ("tls/cert.key", KEY_FILE),
        ("keystore.p12", KEY_FILE),
        ("bundle.pfx", KEY_FILE),
        ("server.ppk", KEY_FILE),
        ("latest.pem", KEY_FILE),
        ("server.example.pem", None),
        ("cert.sample.key", None),
        ("ca.template.p12", None),
        ("my-test.pem", None),
    ],
)
def test_key_file_names(repo, name, reason):
    """Key and certificate stores are never published, placeholders excepted."""
    write(repo, name, "key material\n")

    result = run_gate(repo)

    if reason is None:
        assert_passes(result, files=2)
    else:
        assert_findings(result, f"{name}: {reason}")


@pytest.mark.parametrize(
    "name", ["__pycache__/app.cpython-312.pyc", "pkg/__pycache__/util.pyo", "legacy.pyc"]
)
def test_bytecode_files(repo, name):
    """Bytecode is build output: machine specific and impossible to review."""
    write(repo, name, b"\x00\x00\x00\x00")

    result = run_gate(repo)

    assert_findings(result, f"{name}: tracked Python bytecode cache")


def test_ignored_files_not_scanned(repo):
    """What .gitignore keeps out of the repository cannot leak through it."""
    write(repo, ".gitignore", ".env\n*.log\n__pycache__/\nprivate/\n")
    write(repo, ".env", f"TOKEN={TOKEN}\n")
    write(repo, "debug.log", f"token={TOKEN}\n")
    write(repo, "__pycache__/mod.pyc", b"\x00\x01")
    write(repo, "private/server.pem", "key material\n")

    result = run_gate(repo)

    assert_passes(result, files=2)


def test_tracked_ignored_file_flagged(repo):
    """A .env committed before it was ignored is still in the published tree."""
    write(repo, ".env", "TOKEN=\n")
    git(repo, "add", ".env")
    write(repo, ".gitignore", ".env\n")

    result = run_gate(repo)

    assert_findings(result, f".env: {ENV_FILE}")


def test_symlinks_not_followed(repo, tmp_path):
    """A link publishes the path it points to, never the content of the target."""
    write(tmp_path, "outside.txt", f"token={TOKEN}\n")
    try:
        (repo / "link.txt").symlink_to(tmp_path / "outside.txt")
    except OSError as exc:
        # Windows only grants symlink creation to privileged users or in
        # developer mode; the gate behaves the same wherever the link exists.
        pytest.skip(f"symlinks are not available here: {exc}")

    result = run_gate(repo)

    assert_passes(result, files=1)


def test_without_git_ignore_unknown(repo, tmp_path):
    """Without git (a source archive) no ignore rules exist, so everything is scanned."""
    write(repo, ".gitignore", "local/\n")
    write(repo, "local/notes.txt", f"token={TOKEN}\n")

    result = run_gate(repo, path=tmp_path)

    assert_findings(result, "local/notes.txt:1: potential secret (github-token)")


def test_without_git_skips_generated(repo, tmp_path):
    """The walk without git leaves out caches and dependencies, which nobody writes."""
    write(repo, "__pycache__/mod.cpython-312.pyc", b"\x00\x01")
    write(repo, "node_modules/dep/index.js", f"var token = '{TOKEN}';\n")
    write(repo, ".venv/lib/site.py", f"token = '{TOKEN}'\n")
    write(repo, "venv/lib/site.py", f"token = '{TOKEN}'\n")
    # A CI run leaves tool caches behind; they hold test ids and file contents
    private_ip = ".".join(["192", "168", "1", "50"])
    write(repo, ".pytest_cache/v/cache/nodeids", f"tests/test_ip[{private_ip}]\n")
    write(repo, ".ruff_cache/0.9.1/x", f"token = '{TOKEN}'\n")
    write(repo, "README.md", "# demo\n")

    result = run_gate(repo, path=tmp_path)

    assert_passes(result, files=2)


def test_real_repository_is_clean():
    """The gate must pass on this repository itself: this is what gets published."""
    root = SCRIPT.parent.parent

    result = run_gate(root, script=SCRIPT)

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(PASSED)
