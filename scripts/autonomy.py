"""Autonomy modes: works out the active mode from the local mode and the repository ceiling.

Standard library only, and one self-contained command-line script: it imports nothing from this
repository, because `python3 -I` does not put its folder on the import path. The agent hooks run
the default branch's copy of this file before autonomy_hooks.py (research R2).
"""

from dataclasses import dataclass
import argparse
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tomllib
import types

MODES = ("guarded", "auto", "yolo")
GUARDED_MODE = "guarded"
YOLO_MODE = "yolo"
MODE_KEY = "autonomy.mode"
ACCEPTED_SCOPES = ("local", "global", "system")
CONTEXT_FILE = "project-context.toml"
REMOTE_REFS_PREFIX = "refs/remotes/origin/"
FALLBACK_DEFAULT_REF = "refs/remotes/origin/main"
ACTIONS = ("issue", "branch", "commit", "push", "pull-request", "review-fix", "merge")
MERGE_ACTION = "merge"
COMMAND_LINE_DESCRIPTION = "Autonomy modes: print the active mode or answer allowed or ask for an action."
NO_GIT_MESSAGE = "No git was found on the trusted PATH"
CODEX_TRUST_REMINDER = (
    "Codex runs the hooks of .codex/hooks.json only after you trust them; run /hooks in Codex, "
    "and again when the file changes."
)
OWN_SCRIPT_PATH = "scripts/autonomy.py"
MERGE_GATE_PATH = "scripts/autonomy_merge_gate.py"
# The hook loader runs these after this file, in order, each importing only earlier ones (hooks: hook()).
HOOK_MODULES = tuple("""autonomy_shell_words autonomy_call_notes autonomy_controls
autonomy_git_reading autonomy_push_classes autonomy_git_classes autonomy_control_writes
autonomy_program_writes autonomy_git_writes autonomy_shell_variables autonomy_invocations
autonomy_posting_calls autonomy_github_classes autonomy_command_classes autonomy_tool_classes
autonomy_merge_gate autonomy_hooks""".split())
# The time.monotonic() by which a hook call must be answered; only the hook loader sets it.
GIT_DEADLINE_MONOTONIC = None


@dataclass(frozen=True)
class Ceiling:
    """The most the repository allows: `mode` is the max_mode, `decided` is False when unreadable."""

    mode: str
    source: str
    messages: tuple
    decided: bool


@dataclass(frozen=True)
class LocalMode:
    """The person's mode: `mode` is what counts, `value` is the accepted word as written."""

    mode: str
    value: str
    scope: str
    origin: str
    reasons: tuple


@dataclass(frozen=True)
class ConfigEntry:
    """One autonomy.mode line of `git config --show-scope --show-origin`."""

    scope: str
    origin: str
    value: str


def escape_character(character):
    """Returns `character`, or its \\x, \\u or \\U escape when it is not printable."""
    code_point = ord(character)
    if character.isprintable():
        return character
    if code_point <= 0xFF:
        return f"\\x{code_point:02x}"
    if code_point <= 0xFFFF:
        return f"\\u{code_point:04x}"
    return f"\\U{code_point:08x}"


def escape_untrusted_text(text):
    """Escapes non-printable characters in text from files, git or exceptions.

    Raw control characters could move the cursor, set the terminal title or forge lines.
    """
    return "".join(escape_character(character) for character in str(text))


def print_text_lines(lines):
    """Prints `lines` for people with every non-printable character escaped."""
    print("\n".join(escape_untrusted_text(line) for line in lines))


def describe_config_place(entry):
    """Names where a config entry sits, for messages."""
    if entry.scope == "command":
        return "the command line or GIT_CONFIG_* variables"
    return escape_untrusted_text(f"{entry.scope} config {entry.origin}")


def home_dir_from_password_database():
    """Returns the user's home from the password database (never the HOME variable), or None."""
    try:
        import pwd

        home_dir = Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError):
        return None
    return home_dir if home_dir.is_absolute() else None


def is_inside_folder(path, folder):
    """True when `path` is `folder` or lies under it (both compared after realpath)."""
    real_path, real_folder = os.path.realpath(path), os.path.realpath(folder)
    return os.path.commonpath([real_path, real_folder]) == real_folder


def trusted_path_entries(path_variable, protected_folders):
    """Keeps the absolute PATH entries that lie outside `protected_folders`.

    Relative and empty entries, and entries inside the repository, could hand git a planted
    program, so they are dropped.
    """
    entries = [
        entry for entry in path_variable.split(os.pathsep)
        if os.path.isabs(entry) and not any(is_inside_folder(entry, f) for f in protected_folders)
    ]
    return os.pathsep.join(entries)


def clean_git_environment(home_dir, system_config_file=None, protected_folders=()):
    """Builds the only environment any git call here runs with: PATH, HOME, LC_ALL.

    Nothing else is passed on, so GIT_DIR, GIT_CONFIG_*, XDG_CONFIG_HOME and the replace-object
    variables of the caller cannot change what git reads. PATH keeps only absolute entries
    outside `protected_folders`; with none left it is /usr/bin:/bin. `system_config_file` is a
    test seam.
    """
    trusted_path = trusted_path_entries(os.environ.get("PATH", ""), protected_folders)
    environment = {"PATH": trusted_path or "/usr/bin:/bin", "LC_ALL": "C"}
    if home_dir is not None:
        environment["HOME"] = str(home_dir)
    if system_config_file is not None:
        environment["GIT_CONFIG_SYSTEM"] = str(system_config_file)
    return environment


def read_git_file_line(file, prefix):
    """Returns the text after `prefix` on the first matching line of `file`, or None."""
    try:
        for line in file.read_text(encoding="utf-8").splitlines():
            if line.startswith(prefix):
                return line.removeprefix(prefix).strip()
    except (OSError, UnicodeDecodeError):
        return None
    return None


def find_repository_folders_without_git(repository):
    """Returns (top_folder, common_dir, protected_folders) read from files, never by running git.

    Walks up from `repository` through every ancestor holding `.git` (a planted `.git` in a
    subfolder must not hide the real repository above it) and protects each one, its git
    folder and its common folder. When `.git` is a file (a linked worktree) it follows the
    `gitdir:` line and then the `commondir` file. The top folder and common dir returned are
    those of the nearest `.git`, which git must agree with; they are None when there is no
    readable `.git`, and `repository` itself is always protected.
    """
    start = Path(os.path.realpath(repository))
    protected_folders = [start]
    nearest_top_folder, nearest_common_dir = None, None
    for top_folder in (start, *start.parents):
        dot_git = top_folder / ".git"
        if not dot_git.exists():
            continue
        protected_folders.append(top_folder)
        git_dir = dot_git
        if dot_git.is_file():
            target = read_git_file_line(dot_git, "gitdir:")
            if target is None:
                continue
            git_dir = Path(os.path.realpath(top_folder / target))
        common_dir = git_dir
        commondir_text = read_git_file_line(git_dir / "commondir", "")
        if commondir_text:
            common_dir = Path(os.path.realpath(git_dir / commondir_text))
        protected_folders.extend([git_dir, common_dir])
        if common_dir.name == ".git":
            protected_folders.append(common_dir.parent)
        if nearest_top_folder is None:
            nearest_top_folder, nearest_common_dir = top_folder, common_dir
    return nearest_top_folder, nearest_common_dir, protected_folders


def describe_folder_mismatch(what, reported, expected):
    """Words a mismatch between a folder git reports and the one the repository files name."""
    reported, expected = escape_untrusted_text(reported), escape_untrusted_text(expected)
    return f"git reports the {what} {reported}, but the repository files point to {expected}"


def build_git_environment(repository, home_dir, system_config_file=None):
    """Returns (environment, top_folder, common_dir, problem) with PATH cleared of repository entries.

    PATH entries inside the folders named by the repository's own files (see
    find_repository_folders_without_git) are dropped before any git runs, so the git that locates
    the top folder and the common git folder is not a planted one. Both are then checked against
    what the files say: a difference sets `problem` (text starting "git reports"), and the caller
    must not trust the repository. With no git on the trusted PATH `problem` is NO_GIT_MESSAGE and
    the top folder and common dir are None. `common_dir` is None when git cannot find it.
    """
    expected_top, expected_common, protected_folders = find_repository_folders_without_git(repository)
    environment = clean_git_environment(home_dir, system_config_file, protected_folders)
    if shutil.which("git", path=environment["PATH"]) is None:
        return environment, None, None, NO_GIT_MESSAGE
    top_folder = find_top_folder(repository, environment)
    common_dir = find_common_dir(repository, environment)
    problem = None
    if expected_top is not None:
        if os.path.realpath(top_folder) != os.path.realpath(expected_top):
            problem = describe_folder_mismatch("top folder", top_folder, expected_top)
        elif common_dir is None or os.path.realpath(common_dir) != os.path.realpath(expected_common):
            problem = describe_folder_mismatch("common git folder", common_dir, expected_common)
    return environment, top_folder, common_dir, problem


def config_entry_is_from_accepted_file(entry, repository, repository_config_file, home_dir):
    """True when the entry sits in the repository's common config, a global file or the system file.

    `repository` is the repository's top folder (a relative origin is relative to it).
    """
    if entry.scope == "system":
        return True
    if not entry.origin.startswith("file:"):
        return False
    origin_file = os.path.realpath(os.path.join(repository, entry.origin.removeprefix("file:")))
    if entry.scope == "local":
        accepted_files = [repository_config_file]
    else:
        accepted_files = [home_dir / ".gitconfig", home_dir / ".config" / "git" / "config"]
    return origin_file in [os.path.realpath(accepted) for accepted in accepted_files]


def list_mode_entries(repository, environment, extra_arguments=()):
    """Returns (entries, error) for autonomy.mode as Git reads it under `environment`."""
    arguments = ["config", "--null", *extra_arguments, "--show-scope", "--show-origin", "--get-all"]
    result = run_git(repository, [*arguments, MODE_KEY], environment)
    if result.returncode == 1 and not result.stdout:
        return [], None
    if result.returncode != 0:
        detail = escape_untrusted_text(result.stderr.strip())
        return [], f"Cannot read {MODE_KEY}: {detail}; it counts as guarded."
    return parse_mode_entries(result.stdout)


def parse_mode_entries(null_separated_output):
    """Returns (entries, error) from `git config --null --show-scope --show-origin` output."""
    fields = null_separated_output.removesuffix("\0").split("\0")
    if len(fields) % 3 != 0:
        return [], f"Cannot read {MODE_KEY}: unexpected git output; it counts as guarded."
    entries = [ConfigEntry(*fields[start : start + 3]) for start in range(0, len(fields), 3)]
    return entries, None


def find_top_folder(repository, environment):
    """Returns the repository's top folder, which relative config origins are relative to."""
    result = run_git(repository, ["rev-parse", "--show-toplevel"], environment)
    if result.returncode != 0:
        return Path(repository)
    return Path(result.stdout.strip())


def comparison_key(entry, top_folder):
    """Identifies a config entry by scope, resolved origin file and value, not by spelling."""
    origin = entry.origin
    if origin.startswith("file:"):
        origin = os.path.realpath(os.path.join(top_folder, origin.removeprefix("file:")))
    return (entry.scope, origin, entry.value)


def find_common_dir(repository, environment):
    """Returns the git folder shared by every linked worktree of the repository, or None."""
    result = run_git(repository, ["rev-parse", "--path-format=absolute", "--git-common-dir"], environment)
    if result.returncode != 0:
        return None
    return Path(result.stdout.strip())


def read_local_mode(repository, home_dir=None, caller_environment=None, system_config_file=None):
    """Reads autonomy.mode from the config files Git reads by itself, every time it is called.

    Accepts exactly one value, from the repository's common config, the global files or the
    system file. Anything else gives `guarded` with a reason naming the value and the place.
    Test seams (production passes none): `home_dir`, `caller_environment` (the environment the
    person's shell would hand to git) and `system_config_file`.
    """
    home_dir = Path(home_dir) if home_dir else home_dir_from_password_database()
    if home_dir is None:
        cause = "Cannot find your home directory in the password database"
        return refused_local_mode([f"{cause}; {MODE_KEY} counts as guarded."])
    caller_environment = dict(os.environ if caller_environment is None else caller_environment)
    if system_config_file is not None and not any(
        name in caller_environment for name in ("GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM")
    ):
        caller_environment["GIT_CONFIG_SYSTEM"] = str(system_config_file)
    built = build_git_environment(repository, home_dir, system_config_file)
    clean_environment, top_folder, common_dir, problem = built
    if problem is not None:
        return refused_local_mode([f"{MODE_KEY} counts as guarded: {problem}."])
    if common_dir is None:
        cause = "Cannot find the repository's config file"
        return refused_local_mode([f"{cause}; {MODE_KEY} counts as guarded."])
    repository_config_file = common_dir / "config"
    # The caller's run keeps its variables but never its PATH, so no planted git can answer it.
    caller_environment["PATH"] = clean_environment["PATH"]

    entries, error = list_mode_entries(repository, clean_environment)
    entries_as_caller_sees, caller_error = list_mode_entries(repository, caller_environment)
    no_includes = ["--no-includes"]
    entries_without_includes, includes_error = list_mode_entries(repository, clean_environment, no_includes)
    errors = [message for message in (error, caller_error, includes_error) if message]
    if errors:
        return refused_local_mode(errors[:1])

    groups = {"clean": entries, "caller": entries_as_caller_sees, "without_includes": entries_without_includes}
    keys = {name: {comparison_key(entry, top_folder) for entry in group} for name, group in groups.items()}
    problems = []
    for entry in entries_as_caller_sees:
        if comparison_key(entry, top_folder) not in keys["clean"]:
            problems.append(
                f"{MODE_KEY} {entry.value!r} comes from {describe_config_place(entry)}, which "
                "Git reads only because of your environment variables; it counts as guarded."
            )
    for entry in entries:
        if comparison_key(entry, top_folder) not in keys["caller"]:
            problems.append(
                f"{MODE_KEY} {entry.value!r} in {describe_config_place(entry)} is hidden by "
                "your environment variables; it counts as guarded."
            )
        if comparison_key(entry, top_folder) not in keys["without_includes"]:
            problems.append(
                f"{MODE_KEY} {entry.value!r} comes from an included file "
                f"({describe_config_place(entry)}); it counts as guarded."
            )
        elif entry.scope not in ACCEPTED_SCOPES:
            problems.append(
                f"{MODE_KEY} {entry.value!r} comes from {describe_config_place(entry)}; only "
                "local, global and system config count; it counts as guarded."
            )
        elif not config_entry_is_from_accepted_file(entry, top_folder, repository_config_file, home_dir):
            problems.append(
                f"{MODE_KEY} {entry.value!r} comes from {describe_config_place(entry)}, which is "
                "not the repository's config file or your home gitconfig; it counts as guarded."
            )
        elif entry.value not in MODES:
            problems.append(
                f"Unknown {MODE_KEY} {entry.value!r} in {describe_config_place(entry)}; "
                "it counts as guarded."
            )
    if len(entries) > 1:
        places = ", ".join(f"{entry.value!r} ({describe_config_place(entry)})" for entry in entries)
        problems.append(f"{MODE_KEY} is set twice: {places}; it counts as guarded.")
    if problems:
        return refused_local_mode(problems)

    if not entries:
        return LocalMode(GUARDED_MODE, None, None, None, (f"{MODE_KEY} is not set; the default is guarded.",))
    entry = entries[0]
    if entry.value == "yolo" and entry.scope in ("global", "system"):
        reason = f"Your mode yolo comes from {entry.scope} config; a global or system yolo counts as auto."
        return LocalMode("auto", entry.value, entry.scope, entry.origin, (reason,))
    return LocalMode(entry.value, entry.value, entry.scope, entry.origin, ())


def refused_local_mode(reasons):
    """Builds the guarded local mode for a refused source."""
    return LocalMode(GUARDED_MODE, None, None, None, tuple(reasons))


@dataclass(frozen=True)
class ActiveMode:
    """The mode in force: the lower of the local mode and the ceiling, with every reason."""

    mode: str
    local: LocalMode
    ceiling: Ceiling
    reasons: tuple
    decided: bool
    cap_reason: str | None = None


def work_out_active_mode(local, ceiling):
    """Returns the lower of the local mode and the ceiling, so it is never above max_mode.

    `reasons` holds the local mode's reasons, the ceiling's messages and, when the ceiling lowers
    the mode, the cap. `cap_reason` is that cap message, or None when the ceiling does not lower
    the mode. A ceiling that could not be decided counts as guarded.
    """
    max_mode = ceiling.mode if ceiling.decided else GUARDED_MODE
    active_mode = min(local.mode, max_mode, key=MODES.index)
    reasons = [*local.reasons, *ceiling.messages]
    cap_reason = None
    if active_mode != local.mode:
        written = local.mode if local.value == local.mode else f"{local.value} (counted as {local.mode})"
        if ceiling.decided:
            cap_reason = f"Your mode {written} is capped by max_mode {max_mode} ({ceiling.source})."
        else:
            cap_reason = f"Your mode {written} counts as guarded until the ceiling is decided."
        reasons.append(cap_reason)
    return ActiveMode(active_mode, local, ceiling, tuple(reasons), ceiling.decided, cap_reason)


def run_git(repository, arguments, environment):
    """Runs git in `repository` with replace objects off; never raises on a failed command.

    Reads stay local: a missing object is never fetched (`--no-lazy-fetch`, git 2.44 or later).
    Output that is not UTF-8 counts as a failed command (128); so does no git on the PATH of
    `environment` (127, NO_GIT_MESSAGE). Past GIT_DEADLINE_MONOTONIC it kills git and raises
    subprocess.TimeoutExpired.
    """
    command = ["git", "--no-replace-objects", "--no-lazy-fetch", "-C", str(repository), *arguments]
    deadline = GIT_DEADLINE_MONOTONIC
    timeout = None if deadline is None else max(deadline - time.monotonic(), 0.01)
    try:
        result = subprocess.run(command, capture_output=True, env=environment, check=False, timeout=timeout)
    except OSError:
        return subprocess.CompletedProcess(command, 127, "", NO_GIT_MESSAGE)
    try:
        output, errors = result.stdout.decode(), result.stderr.decode()
        return subprocess.CompletedProcess(result.args, result.returncode, output, errors)
    except UnicodeDecodeError:
        return subprocess.CompletedProcess(result.args, 128, "", "git output is not valid UTF-8")


def default_branch_ref(repository, environment):
    """Returns (ref, outside_target): origin's default branch as a full ref, never a local branch.

    Only an absent origin/HEAD falls back to origin/main; an origin/HEAD pointing outside
    refs/remotes/origin/ gives ref None and the target it points to.
    """
    result = run_git(repository, ["symbolic-ref", "refs/remotes/origin/HEAD"], environment)
    target = result.stdout.strip()
    if result.returncode != 0:
        return FALLBACK_DEFAULT_REF, None
    if not target.startswith(REMOTE_REFS_PREFIX):
        return None, target
    return target, None


def own_copy_matches_commit(repository, commit, environment, script_file=None):
    """True when this file is the scripts/autonomy.py stored in `commit`, line endings aside.

    A CRLF checkout matches the LF blob, because line endings cannot change what Python runs.
    A missing or unreadable copy on either side counts as different, so an edited working copy
    can only lower an answer to "could not decide", never raise it.
    """
    own_file = Path(__file__) if script_file is None else Path(script_file)
    try:
        own_text = own_file.read_bytes().decode()
    except (OSError, UnicodeDecodeError):
        return False
    stored = run_git(repository, ["cat-file", "blob", f"{commit}:{OWN_SCRIPT_PATH}"], environment)
    if stored.returncode != 0:
        return False
    return stored.stdout.replace("\r\n", "\n") == own_text.replace("\r\n", "\n")


def undecided_ceiling(source, message):
    """Builds the guarded ceiling that could not be decided, for the reason `message`."""
    return Ceiling(GUARDED_MODE, source, (message,), False)


def resolve_ceiling_commit(repository, environment, common_dir):
    """Returns (ref, commit, None) for the fetched default branch, else (None, None, Ceiling)."""
    ref, outside_target = default_branch_ref(repository, environment)
    source = f"{CONTEXT_FILE} on {ref or outside_target}"
    if ref is None:
        problem = (
            f"refs/remotes/origin/HEAD points to {outside_target}, outside "
            f"{REMOTE_REFS_PREFIX}; run `git remote set-head origin --auto`."
        )
    else:
        resolved = run_git(repository, ["show-ref", "--verify", "--hash", ref], environment)
        symbolic = run_git(repository, ["symbolic-ref", "--quiet", ref], environment).returncode == 0
        if resolved.returncode != 0:
            problem = f"{ref} does not exist; run `git fetch origin` and `git remote set-head origin --auto`."
        elif symbolic or (common_dir is not None and os.path.islink(common_dir / ref)):
            problem = f"{ref} is a symbolic ref or a symlink, not a fetched branch; run `git fetch origin`."
        else:
            return ref, resolved.stdout.strip(), None
    return None, None, undecided_ceiling(source, f"Could not decide: {problem}")


def read_ceiling(
    repository, home_dir=None, system_config_file=None, script_file=None, compare_own_copy=True,
    commit=None, commit_ref=None,
):
    """Reads max_mode from project-context.toml on the default branch as last fetched.

    A missing ref gives `decided=False` (the caller answers "could not decide"), and so does a
    running copy of this script that differs from the default branch's. An absent section or key,
    or an unusable value, gives `guarded`. The hook path passes the `commit` it runs from, which
    is then read instead of the ref, and compare_own_copy False, as a blob has no file. Test seams
    (production passes none): `home_dir`, `system_config_file` and `script_file`.
    """
    home_dir = Path(home_dir) if home_dir else home_dir_from_password_database()
    built = build_git_environment(repository, home_dir, system_config_file)
    environment, _top_folder, common_dir, problem = built
    if problem is not None:
        return undecided_ceiling(f"{CONTEXT_FILE} on {REMOTE_REFS_PREFIX}", f"Could not decide: {problem}.")
    if commit is None:
        ref, commit, undecided = resolve_ceiling_commit(repository, environment, common_dir)
        if undecided is not None:
            return undecided
    else:
        ref = commit_ref or commit
    source = f"{CONTEXT_FILE} on {ref}"
    if compare_own_copy and not own_copy_matches_commit(repository, commit, environment, script_file):
        message = (
            f"Could not decide: {OWN_SCRIPT_PATH} here differs from the copy on {ref}, "
            f"so every answer is ask. Update this branch (for example "
            f"`git merge {ref.removeprefix('refs/remotes/')}`); "
            "on a branch that changes the script this is expected."
        )
        return undecided_ceiling(source, message)
    # cat-file prints the stored bytes; `git show` could run a configured textconv filter on them.
    shown = run_git(repository, ["cat-file", "blob", f"{commit}:{CONTEXT_FILE}"], environment)
    if shown.returncode != 0:
        listed = run_git(repository, ["ls-tree", "--name-only", commit, CONTEXT_FILE], environment)
        if listed.returncode == 0 and not listed.stdout.strip():
            reason = f"{CONTEXT_FILE} is missing on {ref}; it counts as guarded."
        else:
            detail = escape_untrusted_text(shown.stderr.strip())
            reason = f"Cannot read {source}: {detail}; it counts as guarded."
        return Ceiling(GUARDED_MODE, source, (reason,), True)
    try:
        context = tomllib.loads(shown.stdout)
    except tomllib.TOMLDecodeError as error:
        detail = escape_untrusted_text(str(error))
        message = f"Cannot read {source}: {detail}; it counts as guarded."
        return Ceiling(GUARDED_MODE, source, (message,), True)
    section = context.get("autonomy")
    value = section.get("max_mode") if isinstance(section, dict) else None
    if value is None:
        return Ceiling(GUARDED_MODE, source, (), True)
    if value not in MODES:
        message = f"Unknown max_mode {value!r} in {source}; it counts as guarded."
        return Ceiling(GUARDED_MODE, source, (message,), True)
    return Ceiling(value, source, (), True)


def describe_local_mode_source(local):
    """Words for where the person's mode was read, for status and check output."""
    if local.scope is None:
        return f"no accepted setting; counts as {GUARDED_MODE}"
    return f"git config, {local.scope}: {local.origin.removeprefix('file:')}"


def describe_ceiling_source(ceiling):
    """Words for the repository ceiling and where it was read, or that it is not decided."""
    if not ceiling.decided:
        return f"not decided ({ceiling.source}); it counts as {GUARDED_MODE}"
    return f"{ceiling.mode} ({ceiling.source})"


def format_status_text(active):
    """Returns the lines `status` prints, with each reason under the line it affects."""
    active_line = f"Active mode: {active.mode}"
    if not active.decided:
        active_line += " (could not decide)"
    lines = [active_line]
    if active.cap_reason:
        lines.append(f"  {active.cap_reason}")
    lines.append(f"  Your mode: {active.local.mode} ({describe_local_mode_source(active.local)})")
    lines += [f"    {reason}" for reason in active.local.reasons]
    lines.append(f"  Repository ceiling: {describe_ceiling_source(active.ceiling)}")
    lines += [f"    {message}" for message in active.ceiling.messages]
    return lines


def describe_active_mode_as_json(active):
    """Returns the `mode` field of the Answer: the active mode and the sources of both settings."""
    local = active.local
    return {
        "active": active.mode,
        "local": {
            "mode": local.mode,
            "scope": local.scope,
            "origin": local.origin.removeprefix("file:") if local.origin else None,
        },
        "ceiling": {"mode": active.ceiling.mode, "source": active.ceiling.source},
    }


def read_active_mode(repository, home_dir, caller_environment, system_config_file, script_file):
    """Reads the local mode and the ceiling afresh and returns the active mode."""
    local = read_local_mode(repository, home_dir, caller_environment, system_config_file)
    ceiling = read_ceiling(repository, home_dir, system_config_file, script_file)
    return work_out_active_mode(local, ceiling)


def run_status_command(active, as_json, caller_environment):
    """Prints the active mode (exit 0), or exit 2 when the ceiling could not be decided."""
    environment = os.environ if caller_environment is None else caller_environment
    # Codex sets CODEX_* variables; it skips an untrusted hook file without saying so (research R8).
    reminders = [CODEX_TRUST_REMINDER] if any(n.startswith("CODEX_") for n in environment) else []
    if as_json:
        reasons = [*active.reasons, *reminders]
        print_answer_as_json(None, None, describe_active_mode_as_json(active), reasons)
    else:
        print_text_lines([*format_status_text(active), *reminders])
    return 0 if active.decided else 2


@dataclass(frozen=True)
class Answer:
    """What `check` answers: `answer` is allowed or ask; `note` explains an ask in the header line."""

    answer: str
    action: str
    note: str
    active: ActiveMode


def decide_answer(active, action):
    """Applies the FR-007 table: allowed only for a decided auto or yolo and never for a merge."""
    if active.decided and active.mode in ("auto", "yolo") and action != MERGE_ACTION:
        return Answer("allowed", action, "", active)
    if not active.decided:
        return Answer("ask", action, "could not decide", active)
    if active.mode == GUARDED_MODE:
        return Answer("ask", action, "asks before every action", active)
    return Answer("ask", action, "only yolo merges, and only when can-merge passes", active)


def format_check_text(answer):
    """Returns the lines `check` prints: the verdict, then both sources and every reason."""
    active = answer.active
    if not active.decided:
        detail = f"mode {active.mode}, could not decide"
    elif answer.note:
        detail = f"mode {active.mode}: {answer.note}"
    else:
        detail = f"mode {active.mode}"
    lines = [f"{answer.answer}: {answer.action} ({detail})"]
    lines.append(f"  Your mode: {active.local.mode} ({describe_local_mode_source(active.local)})")
    lines.append(f"  Repository ceiling: {describe_ceiling_source(active.ceiling)}")
    lines += [f"  {reason}" for reason in active.reasons]
    return lines


def run_check_command(answer, as_json):
    """Prints the answer; exit 0 allowed, 1 ask, 2 could not decide (the answer is then ask)."""
    active = answer.active
    if as_json:
        note = [answer.note[0].upper() + answer.note[1:] + "."] if answer.note else []
        # An undecided mode lists why it could not decide before anything else.
        causes = [] if active.decided else list(active.ceiling.messages)
        other_reasons = [reason for reason in active.reasons if reason not in causes]
        mode = describe_active_mode_as_json(active)
        print_answer_as_json(answer.answer, answer.action, mode, [*causes, *note, *other_reasons])
    else:
        print_text_lines(format_check_text(answer))
    if not active.decided:
        return 2
    return 0 if answer.answer == "allowed" else 1


def run_default_branch_gate(repository, command_line, as_json, home_dir, system_config_file, script_file):
    """Runs a command with the default branch's merge gate; a changed own copy or no ref is exit 2."""
    ceiling = read_ceiling(repository, home_dir, system_config_file, script_file)
    if not ceiling.decided:
        action = MERGE_ACTION if command_line[0] == "can-merge" else None
        return report_could_not_decide(list(ceiling.messages), action, as_json)
    home_dir = home_dir or home_dir_from_password_database()
    environment, top_folder, common_dir, _ = build_git_environment(repository, home_dir, system_config_file)
    ref, commit, _undecided = resolve_ceiling_commit(repository, environment, common_dir)
    shown = run_git(repository, ["cat-file", "blob", f"{commit}:{MERGE_GATE_PATH}"], environment)
    if shown.returncode != 0:
        raise RuntimeError(f"cannot read {MERGE_GATE_PATH} on {ref}; run `git fetch origin`")
    # The gate imports this file by name; it is the default branch's copy, as checked above.
    sys.modules.setdefault("autonomy", sys.modules[__name__])
    gate = types.ModuleType("autonomy_merge_gate")
    exec(compile(shown.stdout, f"<default branch {MERGE_GATE_PATH}>", "exec"), gate.__dict__)
    return gate.run_by_hand(top_folder, command_line, commit, ref)


def sweep_merge_records(repository, home_dir, system_config_file, script_file):
    """Runs `audit` for merge records left behind, printing to standard error (FR-025)."""
    home_dir = home_dir or home_dir_from_password_database()
    common_dir = build_git_environment(repository, home_dir, system_config_file)[2]
    if common_dir is None or not any(common_dir.glob("autonomy/*.json")):
        return
    with contextlib.redirect_stdout(sys.stderr):
        try:
            run_default_branch_gate(repository, ["audit"], False, home_dir, system_config_file, script_file)
        except Exception as error:
            print_text_lines([f"The merge audit did not run: {error}"])


def build_argument_parser():
    """Builds the command line: `status`, `check`, `record-review`, `can-merge` and `audit`."""
    parser = argparse.ArgumentParser(prog="autonomy.py", description=COMMAND_LINE_DESCRIPTION)
    commands = parser.add_subparsers(dest="command", required=True)
    added = {
        name: commands.add_parser(name, help=help_text)
        for name, help_text in (
            ("status", "print the active mode, your mode and the ceiling"),
            ("check", "answer allowed or ask for one action"),
            ("record-review", "post the review proof of a report on standard input"),
            ("can-merge", "fetch and check the merge rules for a pull request"),
            ("audit", "post the audit comment of a merged pull request"),
        )
    }
    added["check"].add_argument("action", help=f"one of {', '.join(ACTIONS)}")
    added["audit"].add_argument("--finished", metavar="<pr>-<sha>", help="the merge just run")
    for name in ("record-review", "can-merge"):
        added[name].add_argument("pr", help="the pull request's number")
    for name in ("status", "check", "can-merge"):
        added[name].add_argument("--json", action="store_true", help="print the answer as JSON")
    return parser


def main(
    argv=None, repository=None, home_dir=None, caller_environment=None, system_config_file=None,
    script_file=None,
):
    """Runs one command and returns its exit code: 0 success, 1 ask, 2 could not decide.

    Test seams (the command line passes none): `repository`, `home_dir`, `caller_environment`,
    `system_config_file` and `script_file`. The repository defaults to the current folder.
    """
    try:
        # argparse prints help to stdout and exits 0; here 0 means allowed, so every exit is 2.
        with contextlib.redirect_stdout(sys.stderr):
            arguments = build_argument_parser().parse_args(argv)
    except SystemExit:
        return 2
    arguments.command_line = list(sys.argv[1:] if argv is None else argv)
    seams = (repository, home_dir, caller_environment, system_config_file, script_file)
    try:
        return run_parsed_command(arguments, *seams)
    except Exception as error:
        return report_unexpected_error(error, arguments)


def run_parsed_command(arguments, repository, home_dir, caller_environment, system_config_file, script_file):
    """Runs one command for parsed arguments and returns the exit code."""
    if arguments.command == "check" and arguments.action not in ACTIONS:
        message = f"Could not decide: unknown action {arguments.action!r}; use one of {', '.join(ACTIONS)}."
        return report_could_not_decide([message], arguments.action, arguments.json)
    repository = Path.cwd() if repository is None else repository
    if arguments.command not in ("status", "check"):
        as_json = getattr(arguments, "json", False)
        seams = (home_dir, system_config_file, script_file)
        return run_default_branch_gate(repository, arguments.command_line, as_json, *seams)
    active = read_active_mode(repository, home_dir, caller_environment, system_config_file, script_file)
    if arguments.command == "check":
        return run_check_command(decide_answer(active, arguments.action), arguments.json)
    exit_code = run_status_command(active, arguments.json, caller_environment)
    if active.decided:
        sweep_merge_records(repository, home_dir, system_config_file, script_file)
    return exit_code


def report_unexpected_error(error, arguments):
    """Prints the error as could-not-decide (an ask answer with --json) and returns exit code 2."""
    action = {"check": getattr(arguments, "action", None), "can-merge": MERGE_ACTION}
    message = f"Could not decide: {escape_untrusted_text(error)}"
    as_json = getattr(arguments, "json", False)
    return report_could_not_decide([message], action.get(arguments.command), as_json)


def report_could_not_decide(messages, action, as_json):
    """Prints why nothing was decided (an ask answer with --json) and returns exit code 2."""
    if as_json:
        print_answer_as_json("ask", action, None, messages)
    else:
        print_text_lines(messages)
    return 2


def print_answer_as_json(answer, action, mode, reasons):
    """Prints the Answer object of contracts/cli.md, which `status` and `check` share."""
    document = {"answer": answer, "action": action, "mode": mode, "reasons": reasons}
    print(json.dumps(document, indent=2))


if __name__ == "__main__":
    sys.exit(main())
