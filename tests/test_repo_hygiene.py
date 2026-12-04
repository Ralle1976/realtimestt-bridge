"""Repository security, hygiene, and plugin metadata validation tests (100% offline)."""

import ast
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Directories that hold no repository content of their own. "tests" is left out
# on purpose: the rules below are written down here, so the test file would
# report itself.
SKIP_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    "tests",
    ".venv",
    "venv",
    "env",
}

PII_PATTERNS = {
    "unix_home_path": re.compile(r"/home/[A-Za-z0-9._-]+"),
    "windows_user_path": re.compile(r"[A-Za-z]:\\Users\\[^\\'\"]+"),
}

SECRET_PATTERNS = {
    "openai_key": re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    "github_pat": re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    "google_api_key": re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    "hf_token": re.compile(r"hf_[A-Za-z0-9]{20,}"),
    "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "private_key": re.compile(r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY"),
}


def _repo_source_files(root: Path = REPO_ROOT):
    """Return the source, doc, and config files the hygiene gate covers.

    The list comes from the gate itself, so the test and
    scripts/check_public_hygiene.py look at the same files: the tracked ones plus
    the untracked ones that .gitignore does not hide. A local virtual environment
    in the checkout is therefore not scanned.
    """
    from scripts.check_public_hygiene import list_working_tree_files

    files = []
    for path in list_working_tree_files(root):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.suffix in {".pyc", ".pyo"}:
            continue
        files.append(path)
    return sorted(files)


def test_plugin_json_valid_and_complete():
    """The manifest uses the documented component format.

    The host documents `commands` as a path, an array of paths, or a name map
    of flat `.md` files (or directories of them), and `agents` as a path or an
    array of paths to `.md` files. The manifest used to offer arrays of objects
    with `input_schema`, a shape the host does not document: a plugin install
    then carried no commands at all.
    """
    plugin_file = REPO_ROOT / ".claude-plugin" / "plugin.json"
    data = json.loads(plugin_file.read_text(encoding="utf-8"))

    assert data["name"] == "realtimestt-bridge"

    commands = data["commands"]
    assert isinstance(commands, list) and commands, "commands must be a non-empty array"
    for entry in commands:
        assert isinstance(entry, str), "commands entries must be paths"
        assert entry.startswith("./"), f"{entry} must start with ./"
        target = REPO_ROOT / entry
        assert target.exists(), f"{entry} does not exist"

    commands_dir = REPO_ROOT / "commands"
    md_commands = sorted(path.stem for path in commands_dir.glob("*.md"))
    cjs_wrappers = sorted(path.stem for path in commands_dir.glob("*.cjs"))
    assert md_commands, "no .md command files: the plugin would register nothing"
    # Every slash command is a .md file that runs the wrapper of the same name.
    assert set(md_commands) <= set(cjs_wrappers)

    agents = data["agents"]
    assert isinstance(agents, list) and agents, "agents must be a non-empty array"
    for entry in agents:
        assert isinstance(entry, str), "agents entries must be paths"
        assert entry.startswith("./") and entry.endswith(".md"), entry
        assert (REPO_ROOT / entry).is_file(), f"{entry} does not exist"

    # The undocumented object form is what broke the registration.
    assert "input_schema" not in json.dumps(data)


def test_no_hardcoded_user_paths_or_secrets():
    findings = []
    for file_path in _repo_source_files():
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        rel = file_path.relative_to(REPO_ROOT).as_posix()
        for lineno, line in enumerate(content.splitlines(), start=1):
            for name, pattern in {**PII_PATTERNS, **SECRET_PATTERNS}.items():
                if pattern.search(line):
                    findings.append(f"{name} at {rel}:{lineno}")
    assert findings == [], f"Detected PII/secret patterns: {findings}"


def test_no_unsafe_shell_execution_or_hardcoded_tmp_ipc():
    unsafe_hits = []
    for file_path in _repo_source_files():
        rel = file_path.relative_to(REPO_ROOT).as_posix()
        content = file_path.read_text(encoding="utf-8", errors="ignore")

        if file_path.suffix == ".py":
            tree = ast.parse(content, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    for kw in node.keywords:
                        if (
                            kw.arg == "shell"
                            and isinstance(kw.value, ast.Constant)
                            and kw.value.value is True
                        ):
                            unsafe_hits.append(f"shell=True at {rel}:{node.lineno}")
            if "/tmp/stt_" in content:
                unsafe_hits.append(f"hardcoded /tmp/stt_ in {rel}")

        if file_path.suffix == ".cjs":
            if re.search(r"\bexecSync\s*\(", content):
                unsafe_hits.append(f"execSync in {rel}")
            if '"/tmp/stt_' in content or "'/tmp/stt_" in content:
                unsafe_hits.append(f"hardcoded /tmp/stt_ in {rel}")

    assert unsafe_hits == [], f"Unsafe patterns detected: {unsafe_hits}"


def test_source_files_skip_local_virtualenv(tmp_path):
    """A virtual environment in the checkout must not be reported as a leak.

    CONTRIBUTING.md tells contributors to install the dev requirements, and
    .gitignore lists .venv, venv and env. The packages installed there are not
    repository content and must not end the test run with red findings.
    """
    package = tmp_path / ".venv" / "Lib" / "site-packages" / "pkg"
    package.mkdir(parents=True)
    (package / "mod.py").write_text("run(cmd, shell=True)\n", encoding="utf-8")

    assert _repo_source_files(tmp_path) == []


def test_source_files_are_the_files_of_the_hygiene_gate():
    """The test must scan what the gate scans: the same files, no more."""
    from scripts.check_public_hygiene import list_working_tree_files

    gate_files = {
        path.relative_to(REPO_ROOT).as_posix() for path in list_working_tree_files(REPO_ROOT)
    }
    expected = {
        name
        for name in gate_files
        if not name.startswith("tests/") and not name.endswith((".pyc", ".pyo"))
    }
    scanned = {path.relative_to(REPO_ROOT).as_posix() for path in _repo_source_files()}

    assert scanned == expected
