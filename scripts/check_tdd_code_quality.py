#!/usr/bin/env python3
"""Check changed code for the mechanical code-quality rules of a TDD task, in any language.

It compares the working tree, untracked files included, with a base commit and reports:

- new files with bare-role names (utils, helpers, types, config, ...),
- added error messages that start with a value instead of searchable text (not in test files),
- added skipped or focused tests.

All three rules skip documentation; the bare-role rule also skips data and config files.

Usage: python3 scripts/check_tdd_code_quality.py [BASE_REF]

Without BASE_REF the base is the merge base of HEAD and origin/HEAD, or HEAD when there is none.
Exit 0 when clean, 1 when there are findings, 2 on a Git error. It writes nothing.

Standard library only.
"""

from pathlib import Path, PurePosixPath
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gh_git  # noqa: E402

BARE_ROLE_FILE_STEMS = {
    "util", "utils", "helper", "helpers", "type", "types", "config", "configs",
    "handler", "handlers", "common", "misc", "constant", "constants", "shared",
    "stuff", "functions",
}
DOCUMENT_SUFFIXES = {".md", ".markdown", ".mdx", ".txt", ".rst", ".adoc", ".asciidoc"}
# Tools often require these names, such as `config.yml`.
DATA_SUFFIXES = {".json", ".jsonc", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".env",
                 ".xml", ".lock"}
TEST_FOLDER_NAMES = {"test", "tests", "spec", "__tests__"}
TEST_FOLDER_SUFFIXES = (".test", ".tests")  # project folders such as `Billing.Tests`
TEST_FILE_NAME = re.compile(r"^test_|_(test|spec)\.[^.]+$|\.(test|spec)\.[^.]+$")

# `Error(` or a type name ending in it, such as `RefundError(`; not a call such as `isError(`.
ERROR_CALL = r"\b_*(?:[A-Z]\w*)?(?:Error|Exception)\(\s*"

ERROR_STARTS_WITH_VALUE = [
    re.compile(ERROR_CALL + r"`\$\{"),                           # JS/TS template literal
    re.compile(ERROR_CALL + r"f[\"']\{"),                        # Python f-string
    re.compile(ERROR_CALL + r"[\"']\{\}"),                       # Rust/Python format placeholder
    re.compile(r"(errors\.New|fmt\.Errorf)\(\s*\"%"),            # Go
    re.compile(ERROR_CALL + r"[A-Za-z_]\w*\s*\+"),               # string concatenation
    re.compile(r"(panic!|bail!|anyhow!)\(\s*\"\{"),              # Rust macros
]

# A pattern written in two parts would otherwise match its own source line.
SKIPPED_OR_FOCUSED_TEST = [
    re.compile(r"\b(it|test|describe|context)\.(skip|only|todo)\b"),
    # The guards leave alone method calls and definitions whose name merely ends like these.
    re.compile(r"(?<![.\w$])(?<!def )(?<!function )(?<!fun )(?<!func )(?<!fn )[xf](it|describe|test)\s*\("),
    re.compile(r"@pytest\.mark\.(skip|xfail)"),
    re.compile(r"@unittest\.skip"),
    re.compile(r"\bt\.Skip(Now|f)?\("),
    re.compile(r"#\[ignore\]"),
    re.compile(r"@" r"Disabled\b"),
    re.compile(r"\[" r"Ignore\b"),
]


def git_output(root, *args):
    """What `git` prints in `root`; non-ASCII paths stay readable, undecodable bytes are replaced."""
    return gh_git.run_git("-c", "core.quotePath=false", *args, cwd=root, errors="replace").stdout


def git_paths(root, *args):
    """The paths a `git ... -z` command lists."""
    return [path for path in git_output(root, *args).split("\0") if path]


def find_comparison_base(root, base_ref):
    """The `(commit to compare with, line that names it)` for the given or the default base."""
    if base_ref is not None:
        commit = git_output(root, "rev-parse", "--verify", "--end-of-options",
                            f"{base_ref}^{{commit}}").strip()
        return commit, f"Compared with: {base_ref} (given base)"
    try:
        git_output(root, "rev-parse", "--verify", "--quiet", "origin/HEAD^{commit}")
    except gh_git.CommandError:
        return "HEAD", "Compared with: HEAD (HEAD; origin/HEAD not found)"
    try:
        commit = git_output(root, "merge-base", "HEAD", "origin/HEAD").strip()
    except gh_git.CommandError:
        return "HEAD", "Compared with: HEAD (HEAD; no merge base with origin/HEAD)"
    short = git_output(root, "rev-parse", "--short", commit).strip()
    return commit, f"Compared with: {short} (merge base with origin/HEAD)"


def list_untracked_paths(root):
    return git_paths(root, "ls-files", "-z", "--others", "--exclude-standard")


def list_new_file_paths(root, base):
    """Paths added or renamed since `base`, and untracked paths."""
    added = git_paths(root, "diff", "-z", "--name-only", "--find-renames", "--diff-filter=AR",
                      base, "--")
    return sorted(set(added) | set(list_untracked_paths(root)))


def iter_diff_added_lines(diff):
    """Yield `(path, line number, text)` for each added line of a `git diff --unified=0`."""
    path, line_number, in_header = None, 0, True
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            path, in_header = None, True
        elif line.startswith("@@"):
            line_number = int(re.search(r"\+(\d+)", line).group(1))
            in_header = False
        elif in_header and line.startswith("+++ b/"):
            path = line[len("+++ b/"):].rstrip("\t")  # Git ends a path with spaces with a tab
        elif not in_header and line.startswith("+") and path:
            yield path, line_number, line[1:]
            line_number += 1


def iter_added_lines(root, base):
    """Yield `(path, line number, text)` for each line added since `base`, untracked files
    included."""
    diff = git_output(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--no-textconv",
                      "--find-renames", "--src-prefix=a/", "--dst-prefix=b/", base, "--")
    yield from iter_diff_added_lines(diff)
    for path in list_untracked_paths(root):
        file = Path(root, path)
        if file.is_symlink() or not file.is_file():
            continue
        try:
            text = file.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.split("\n"), start=1):
            yield path, number, line


def is_checked_file(path):
    """Whether the rules read `path`: every file that is not documentation."""
    return PurePosixPath(path).suffix.lower() not in DOCUMENT_SUFFIXES


def is_test_file(path):
    """Whether `path` is named as a test file or lies under a test folder."""
    *folders, name = PurePosixPath(path).parts
    in_test_folder = any(folder.lower() in TEST_FOLDER_NAMES
                         or folder.lower().endswith(TEST_FOLDER_SUFFIXES) for folder in folders)
    return in_test_folder or bool(TEST_FILE_NAME.search(name))


def printable_path(path):
    """`path` for a finding line, so a file name cannot send escape codes to the terminal."""
    return "".join(character if character.isprintable() else "?" for character in path)


def find_bare_role_files(paths):
    """Findings for new files whose name is only a role, such as utils.ts or helpers.py."""
    findings = []
    for path in paths:
        if not is_checked_file(path) or PurePosixPath(path).suffix.lower() in DATA_SUFFIXES:
            continue
        stem = PurePosixPath(path).stem.lower().lstrip("_")
        stem = re.sub(r"[._-]?(test|spec)$", "", stem)
        if stem in BARE_ROLE_FILE_STEMS:
            findings.append(f"Bare-role file name: {printable_path(path)} "
                            f"(prefix the domain, for example billing_{stem})")
    return findings


def find_added_line_problems(added_lines):
    """Findings for error messages that start with a value and for skipped or focused tests."""
    findings = []
    for path, number, text in added_lines:
        if not is_checked_file(path):
            continue
        place = f"{printable_path(path)}:{number}"
        if not is_test_file(path) and any(p.search(text) for p in ERROR_STARTS_WITH_VALUE):
            findings.append(f"Error message starts with a value: {place} "
                            "(start it with fixed text that greps back to this line)")
        if any(pattern.search(text) for pattern in SKIPPED_OR_FOCUSED_TEST):
            findings.append(f"Skipped or focused test added: {place}")
    return findings


def main(argv=None, cwd=None):
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) > 1:
        print("Usage: python3 scripts/check_tdd_code_quality.py [BASE_REF]")
        return 2
    base_ref = arguments[0] if arguments else None
    try:
        # Git lists untracked files relative to the folder it runs in, so run at the top.
        root = git_output(cwd or Path.cwd(), "rev-parse", "--show-toplevel").rstrip("\n")
        base, base_line = find_comparison_base(root, base_ref)
        print(base_line)
        findings = find_bare_role_files(list_new_file_paths(root, base))
        findings += find_added_line_problems(iter_added_lines(root, base))
    except gh_git.CommandError as error:
        print(f"Git failed: {error}")
        return 2
    if not findings:
        print("tdd-code-quality check: clean")
        return 0
    print(f"tdd-code-quality check: {len(findings)} finding(s)")
    for finding in findings:
        print(f"- {finding}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
