"""The shell command of an autonomy agent hook: the shell guard and the loader program it runs.

`agent_setup.py sync` writes this command into each agent's hook file (specs/021-autonomy-modes
research R2), so it names no machine path. Standard library only. The loader program is text here
and starts git itself, because no module can be loaded before git has read it.
"""

import json
import shlex

HOOK_COMMAND_AGENTS = ("claude", "codex", "copilot")
# The loader's own deadline for its Git calls and the script together. It is above every deadline
# inside the script, so a hook file's timeout must be above it.
AUTONOMY_LOADER_DEADLINE_SECONDS = 25
AUTONOMY_DENY_PREFIX = "Autonomy hook could not decide: "
# The fixed program every generated hook runs (specs research R2): it runs the default branch's
# autonomy.py and the modules its HOOK_MODULES names, all from one commit and never the working
# copy, and denies on any failure. Splitting a module does not change this text. With the event
# word it is the after-tool hook; its shell command drops all output and exits 0 whatever happens.
AUTONOMY_LOADER_SOURCE = r"""
import json
import os
import subprocess
import sys
import threading
import time
import types

AGENT = sys.argv[1]
AFTER_TOOL = sys.argv[2:] == ["after-tool"]
REMOTE_PREFIX = "refs/remotes/origin/"
FALLBACK_REF = "refs/remotes/origin/main"
FETCH_FIX = "run `git fetch origin` and `git remote set-head origin --auto`"


class Refusal(Exception):
    pass


def deny_reply(problem):
    escaped = "".join(c if c.isprintable() else ascii(c)[1:-1] for c in problem)
    reason = DENY_PREFIX + escaped
    decision = {"permissionDecision": "deny", "permissionDecisionReason": reason}
    if AGENT != "copilot":
        decision = {"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}}
    output = json.dumps(decision) + "\n"
    if AGENT == "claude":
        return output, reason + "\n", 2
    return output, "", 0


def read_line_after(path, prefix):
    try:
        with open(path, encoding="utf-8") as file:
            for line in file.read().splitlines():
                if line.startswith(prefix):
                    return line.removeprefix(prefix).strip()
    except (OSError, UnicodeDecodeError):
        pass
    return None


def find_project_folders(start):
    # The rule of autonomy.find_repository_folders_without_git, read from files because no git
    # can be trusted before PATH is. Returns the top folder (the first one holding .git, or None)
    # and the folders no PATH entry may lie in: start, every folder above it holding .git, their
    # Git folders, main checkouts and linked worktrees. The shell guard protects the same set.
    folder = os.path.realpath(start)
    top_folder, protected = None, [folder]
    while True:
        dot_git = os.path.join(folder, ".git")
        if os.path.exists(dot_git):
            top_folder = top_folder or folder
            protected.append(folder)
            git_dir = dot_git
            if os.path.isfile(dot_git):
                target = read_line_after(dot_git, "gitdir:")
                git_dir = target and os.path.realpath(os.path.join(folder, target))
            if git_dir:
                shared = read_line_after(os.path.join(git_dir, "commondir"), "")
                common_dir = os.path.realpath(os.path.join(git_dir, shared or ""))
                protected += [git_dir, common_dir]
                if os.path.basename(common_dir) == ".git":
                    protected.append(os.path.dirname(common_dir))
                protected += find_listed_worktrees(common_dir)
        if os.path.dirname(folder) == folder:
            return top_folder, protected
        folder = os.path.dirname(folder)


def find_listed_worktrees(common_dir):
    # Each worktrees/<name>/gitdir names the .git file of one linked worktree.
    listed = os.path.join(common_dir, "worktrees")
    worktrees = []
    for name in os.listdir(listed) if os.path.isdir(listed) else []:
        dot_git = read_line_after(os.path.join(listed, name, "gitdir"), "")
        if dot_git:
            worktrees.append(os.path.dirname(os.path.join(listed, name, dot_git)))
    return worktrees


def folder_identity(path):
    # Device and inode name a folder whatever its spelling: symlinks and, on macOS, letter case.
    status = os.stat(path)
    return status.st_dev, status.st_ino


def is_trusted_path_entry(entry, protected):
    # An entry that cannot be entered or read is dropped too.
    if not (os.path.isabs(entry) and os.path.isdir(entry) and os.access(entry, os.R_OK | os.X_OK)):
        return False
    folder = os.path.realpath(entry)
    while folder_identity(folder) not in protected:
        if os.path.dirname(folder) == folder:
            return True
        folder = os.path.dirname(folder)
    return False


def trusted_git_environment(protected_folders):
    protected = {folder_identity(path) for path in protected_folders if os.path.isdir(path)}
    entries = os.environ.get("PATH", "").split(os.pathsep)
    trusted_entries = os.pathsep.join(
        entry for entry in entries if is_trusted_path_entry(entry, protected)
    )
    environment = {"PATH": trusted_entries or "/usr/bin:/bin", "LC_ALL": "C"}
    try:
        import pwd

        home = pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError):
        home = ""
    if os.path.isabs(home):
        environment["HOME"] = home
    return environment


def run_git(environment, folder, *arguments):
    try:
        result = subprocess.run(
            ["git", "--no-replace-objects", "-C", folder, *arguments],
            capture_output=True,
            env=environment,
            stdin=subprocess.DEVNULL,
            check=False,
            timeout=max(deadline - time.monotonic(), 0.01),
        )
    except OSError:
        raise Refusal("No git on PATH outside the project; install Git") from None
    return result.returncode, result.stdout.decode()


def find_project_root(input_text):
    # Returns the root and the environment every git call of this loader runs with.
    if AGENT == "claude":
        source, start = "CLAUDE_PROJECT_DIR", os.environ.get("CLAUDE_PROJECT_DIR", "")
    else:
        source = "the cwd in the hook input"
        try:
            start = json.loads(input_text)["cwd"]
        except (ValueError, KeyError, TypeError):
            start = None
    if isinstance(start, str) and os.path.isabs(start):
        top_folder, protected_folders = find_project_folders(start)
        if top_folder:
            environment = trusted_git_environment(protected_folders)
            status, reported = run_git(environment, start, "rev-parse", "--show-toplevel")
            if status == 0 and os.path.samefile(reported.removesuffix("\n"), top_folder):
                return top_folder, environment
            raise Refusal(
                f"git reports another top folder than {top_folder}, where .git is; "
                "check core.worktree"
            )
    raise Refusal(
        f"cannot find the project root from {source}; start the session inside the project"
    )


def resolve_default_branch(environment, root):
    status, target = run_git(environment, root, "symbolic-ref", "refs/remotes/origin/HEAD")
    ref = target.strip() if status == 0 else FALLBACK_REF
    if not ref.startswith(REMOTE_PREFIX):
        raise Refusal(f"refs/remotes/origin/HEAD points outside {REMOTE_PREFIX}; {FETCH_FIX}")
    status, commit = run_git(environment, root, "show-ref", "--verify", "--hash", ref)
    if status != 0:
        raise Refusal(f"{ref} does not exist; {FETCH_FIX}")
    status, common_dir = run_git(
        environment, root, "rev-parse", "--path-format=absolute", "--git-common-dir"
    )
    if status != 0:
        raise Refusal(f"cannot find the common Git folder; {FETCH_FIX}")
    is_symbolic_ref = run_git(environment, root, "symbolic-ref", "--quiet", ref)[0] == 0
    if is_symbolic_ref or os.path.islink(os.path.join(common_dir.removesuffix("\n"), ref)):
        raise Refusal(f"{ref} is a symbolic ref or a symlink; run `git fetch origin`")
    return ref, commit.strip()


def load_module(environment, root, ref, commit, name):
    path = f"scripts/{name}.py"
    status, source = run_git(environment, root, "cat-file", "blob", f"{commit}:{path}")
    if status != 0:
        raise Refusal(f"cannot read {path} on {ref}; run `git fetch origin`")
    if not source.strip():
        raise Refusal(f"{path} on {ref} is empty; run `git fetch origin`")
    # A module object has no __file__. It is registered before its code runs, so dataclasses
    # find it and a later import gets this copy.
    module = types.ModuleType(name)
    sys.modules[name] = module
    exec(compile(source, f"<default branch {path}>", "exec"), module.__dict__)
    return module


def run_default_branch_hook(input_text):
    root, environment = find_project_root(input_text)
    ref, commit = resolve_default_branch(environment, root)
    autonomy = load_module(environment, root, ref, commit, "autonomy")
    # Set before any hook module runs, so autonomy.run_git stops at the same deadline.
    autonomy.GIT_DEADLINE_MONOTONIC = deadline
    # autonomy builds each git environment from this PATH. The shell guard filtered it from the
    # working directory, which for Codex and Copilot may be outside the project.
    os.environ["PATH"] = environment["PATH"]
    for name in autonomy.HOOK_MODULES:
        load_module(environment, root, ref, commit, name)
    hooks = sys.modules["autonomy_hooks"]
    hooks.PROJECT_ROOT, hooks.DEFAULT_BRANCH_REF = root, ref
    if AFTER_TOOL:
        # A default branch from before the merge check has nothing to run.
        after_tool_hook = getattr(hooks, "after_tool_hook", None)
        if after_tool_hook is not None:
            after_tool_hook(AGENT, input_text, commit)
        return "", "", 0
    output, error_output, exit_code = hooks.hook(AGENT, input_text, commit)
    if not (isinstance(output, str) and isinstance(error_output, str) and exit_code in (0, 2)):
        raise TypeError("hook() did not answer with two texts and exit code 0 or 2")
    return output, error_output, exit_code


def main():
    global deadline
    input_bytes = sys.stdin.buffer.read()
    # One deadline for the whole call, from before the first Git call to the answer of hook().
    deadline = time.monotonic() + DEADLINE_SECONDS
    replies = []

    def work():
        try:
            reply = run_default_branch_hook(input_bytes.decode())
        except Refusal as refusal:
            reply = deny_reply(str(refusal))
        except BaseException as error:
            reply = deny_reply(
                f"{type(error).__name__}: {error}; "
                "check the hook modules in scripts/ on the default branch and run `git fetch origin`"
            )
        # A late answer, such as one for a Git call killed at the deadline, does not count.
        if time.monotonic() < deadline:
            replies.append(reply)

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    # One second more, so a Git call stopped at the deadline is killed before this process ends.
    worker.join(DEADLINE_SECONDS + 1)
    if not replies:
        replies.append(
            deny_reply(f"no decision within {DEADLINE_SECONDS} seconds; run the call again")
        )
    output, error_output, exit_code = replies[0]
    sys.stdout.write(output)
    sys.stderr.write(error_output)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(exit_code)


main()
"""


def shell_deny_block(agent, problem):
    """Returns the `{ ...; }` shell block that prints the agent's deny and exits with its code."""
    reason = AUTONOMY_DENY_PREFIX + problem
    decision = {"permissionDecision": "deny", "permissionDecisionReason": reason}
    if agent != "copilot":
        decision = {"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}}
    print_deny = f"printf '%s\\n' {shlex.quote(json.dumps(decision))}"
    if agent == "claude":
        # Claude Code reads the reason on standard error when a hook exits 2.
        return f"{{ {print_deny}; printf '%s\\n' {shlex.quote(reason)} >&2; exit 2; }}"
    return f"{{ {print_deny}; exit 0; }}"


def autonomy_loader_program(deadline_seconds=AUTONOMY_LOADER_DEADLINE_SECONDS):
    """Returns the Python program of the autonomy hook loader; it takes the agent's name."""
    return (
        f"DEADLINE_SECONDS = {deadline_seconds!r}\n"
        f"DENY_PREFIX = {json.dumps(AUTONOMY_DENY_PREFIX)}\n{AUTONOMY_LOADER_SOURCE}"
    )


# Narrows PATH before python3 is looked up, so no interpreter inside the project runs the loader.
# Only shell builtins, because no program can be trusted yet. It starts where the loader does and
# protects the same folders as the loader's find_project_folders, which it collects in "$@". It
# drops relative entries and ones it cannot enter or read, and compares folders with -ef (same
# device and inode), whatever their spelling. An empty PATH would search the working directory.
AUTONOMY_SHELL_PATH_GUARD = """\
folder=$(cd -P -- "$start" 2>/dev/null && pwd -P) || folder=
set --
while [ -n "$folder" ]; do
if [ -e "$folder/.git" ]; then
set -- "$@" "$folder"
git_dir=$folder/.git
if [ -f "$git_dir" ]; then
line=
IFS= read -r line 2>/dev/null <"$git_dir"
case $line in "gitdir: "*) git_dir=${line#gitdir: } ;; *) git_dir= ;; esac
case $git_dir in ""|/*) ;; *) git_dir=$folder/$git_dir ;; esac
fi
if [ -n "$git_dir" ]; then
shared=
[ -f "$git_dir/commondir" ] && IFS= read -r shared 2>/dev/null <"$git_dir/commondir"
case $shared in /*) common=$shared ;; *) common=$git_dir/$shared ;; esac
common=$(cd -P -- "$common" 2>/dev/null && pwd -P) || common=
set -- "$@" "$git_dir" "$common"
case $common in */.git) set -- "$@" "${common%/.git}" ;; esac
for listed in "$common"/worktrees/*/gitdir; do
line=
[ -f "$listed" ] && IFS= read -r line 2>/dev/null <"$listed"
case $line in "") continue ;; /*) ;; *) line=${listed%/gitdir}/$line ;; esac
set -- "$@" "${line%/.git}"
done
fi
fi
folder=${folder%/*}
done
kept=
set -f
IFS=:
for entry in $PATH; do
case $entry in /*) ;; *) continue ;; esac
folder=$(cd -P -- "$entry" 2>/dev/null && [ -r . ] && pwd -P) || continue
while [ -n "$folder" ]; do
for protected; do
[ "$folder" -ef "$protected" ] && continue 3
done
folder=${folder%/*}
done
kept=${kept:+$kept:}$entry
done
unset IFS
set +f
PATH=${kept:-/usr/bin:/bin}
export PATH
"""


# The after-tool hook runs after every tool call, so without a merge record it ends here, with
# shell builtins only and before python3. It reads the common Git folder as the loader does.
AUTONOMY_SHELL_RECORD_GUARD = """\
folder=$(cd -P -- "$start" 2>/dev/null && pwd -P) || exit 0
while [ -n "$folder" ] && ! [ -e "$folder/.git" ]; do folder=${folder%/*}; done
[ -n "$folder" ] || exit 0
git_dir=$folder/.git
if [ -f "$git_dir" ]; then
line=
IFS= read -r line 2>/dev/null <"$git_dir"
case $line in "gitdir: "*) git_dir=${line#gitdir: } ;; *) exit 0 ;; esac
case $git_dir in /*) ;; *) git_dir=$folder/$git_dir ;; esac
fi
shared=
[ -f "$git_dir/commondir" ] && IFS= read -r shared 2>/dev/null <"$git_dir/commondir"
case $shared in /*) common=$shared ;; *) common=$git_dir/$shared ;; esac
set -- "$common"/autonomy/*.json
[ -e "$1" ] || exit 0
"""


def autonomy_hook_command(agent, deadline_seconds=AUTONOMY_LOADER_DEADLINE_SECONDS, after_tool=False):
    """Returns the shell command of the autonomy hook of `agent`; it names no machine path.

    The shell part runs in /bin/sh whatever shell the agent uses, takes the project's entries off
    PATH, and runs python3 from /, so no version manager reads the project's settings. It denies
    when python3 is missing or ends with another exit code than the loader's (0, and 2 for Claude
    Code), because the agent would otherwise let the tool run. With `after_tool` it is the
    after-tool hook: it prints nothing, exits 0 whatever happens and starts python3 only when a
    merge record waits for its audit comment.
    """
    if agent not in HOOK_COMMAND_AGENTS:
        raise ValueError(f"Autonomy hook command has no agent {agent!r}")
    start = "${CLAUDE_PROJECT_DIR:-.}" if agent == "claude" else "."
    loader = autonomy_loader_program(deadline_seconds)
    if after_tool:
        script = (
            f'start="{start}"\n{AUTONOMY_SHELL_RECORD_GUARD}{AUTONOMY_SHELL_PATH_GUARD}'
            "command -v python3 >/dev/null || exit 0; cd /; "
            f"python3 -I -S -c {shlex.quote(loader)} {agent} after-tool >/dev/null 2>&1; exit 0"
        )
        return f"/bin/sh -c {shlex.quote(script)}"
    missing = shell_deny_block(
        agent, "python3 was not found; install Python 3.11 or later and put it on PATH"
    )
    failed = shell_deny_block(
        agent, "python3 failed to run the hook; check that Python 3.11 or later works"
    )
    loader_answered = "[ $code -eq 0 ]"
    if agent == "claude":
        loader_answered += " || [ $code -eq 2 ]"
    script = (
        f'start="{start}"\n{AUTONOMY_SHELL_PATH_GUARD}'
        f"command -v python3 >/dev/null || {missing}; "
        f"cd /; python3 -I -S -c {shlex.quote(loader)} {agent}; "
        f"code=$?; {loader_answered} || {failed}; exit $code"
    )
    return f"/bin/sh -c {shlex.quote(script)}"
