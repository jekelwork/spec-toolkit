"""Gives a `git` command its classes for the autonomy hooks (research R4).

It reads the person's aliases and push settings, so a short alias or a configured push gets the
class of what it does; what cannot be read is unclassified, which asks. It also names the classes
and holds what the other classifier modules share.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy and autonomy_shell_words, and starts Git only through
autonomy.run_git.
"""

import os
import re
import shlex

import autonomy
import autonomy_shell_words

COMMIT_CLASS = "commit"
PUSH_CLASS = "push"
PULL_REQUEST_CLASS = "pull-request"
MERGE_CLASS = "merge"
WEAKENING_CLASS = "weakening"
UNCLASSIFIED_CLASS = "unclassified"

# `eval`, `sh -c` and alias texts nested deeper than this are not followed.
MAX_SCRIPT_NESTING = 8
# A call that needs more different Git queries than this asks instead of running them.
MAX_GIT_QUERIES = 16

GIT_COMMIT_SUBCOMMANDS = frozenset(
    ("commit", "commit-tree", "merge", "rebase", "cherry-pick", "am", "revert", "pull")
)
# They publish or rewrite history in ways the classes above do not describe.
GIT_UNCLASSIFIED_SUBCOMMANDS = frozenset(
    ("send-pack", "http-push", "subtree", "filter-branch", "svn", "p4", "cvsexportcommit")
)
# Git's own commands, which no alias can replace. Any other name is looked up as an alias.
GIT_BUILTIN_SUBCOMMANDS = (
    GIT_COMMIT_SUBCOMMANDS
    | GIT_UNCLASSIFIED_SUBCOMMANDS
    | frozenset(
        """add annotate apply archive bisect blame branch bugreport bundle cat-file check-attr
        check-ignore check-mailmap check-ref-format checkout checkout-index cherry clean clone
        column commit-graph config count-objects credential describe diagnose diff diff-files
        diff-index diff-tree difftool fast-export fast-import fetch fetch-pack fmt-merge-msg
        for-each-ref for-each-repo format-patch fsck gc get-tar-commit-id grep hash-object hook
        index-pack init init-db instaweb interpret-trailers log ls-files ls-remote ls-tree
        mailinfo mailsplit maintenance merge-base merge-file merge-index merge-tree mktag mktree
        mv name-rev notes pack-objects pack-refs patch-id prune prune-packed push range-diff
        read-tree reflog remote repack replace request-pull rerere reset restore rev-list
        rev-parse rm send-email shortlog show show-branch show-index show-ref sparse-checkout
        stage stash status stripspace submodule switch symbolic-ref tag unpack-file
        unpack-objects update-index update-ref update-server-info var verify-commit verify-pack
        verify-tag whatchanged worktree write-tree upload-pack upload-archive receive-pack
        send-email""".split()
    )
)
# Subcommand -> (long options, short letters) whose value git runs as a command.
UPLOAD_PACK_OPTIONS = (("--upload-pack",), "u")
COMMAND_RUNNING_OPTIONS = {
    "difftool": (("--extcmd",), "x"),
    "grep": (("--open-files-in-pager",), "O"),
    "fetch": UPLOAD_PACK_OPTIONS,
    "pull": UPLOAD_PACK_OPTIONS,
    "ls-remote": UPLOAD_PACK_OPTIONS,
    "clone": UPLOAD_PACK_OPTIONS,
    "push": (("--receive-pack", "--exec"), ""),
    "archive": (("--exec",), ""),
    "rebase": (("--exec",), "x"),
    "send-email": (("--to-cmd", "--cc-cmd", "--header-cmd", "--sendmail-cmd"), ""),
    "instaweb": (("--httpd", "--browser"), "db"),
}
# The shortest shortened long option taken for one of the above.
SHORTEST_SHORTENED_OPTION = 5
# `git branch`'s options that move or copy a branch: with one name it is the current one.
BRANCH_MOVING_OPTIONS = frozenset(("-m", "-M", "-c", "-C", "--move", "--copy"))
ALIAS_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")

GIT_GLOBAL_FLAGS = frozenset(
    ("-p", "-P", "--paginate", "--no-pager", "--bare", "--no-replace-objects",
     "--literal-pathspecs", "--glob-pathspecs", "--noglob-pathspecs", "--icase-pathspecs",
     "--no-optional-locks", "--no-lazy-fetch", "--no-advice")
)
# The only settings `-c` and `--config-env` may override: none of them runs a program or changes
# where a push goes.
SAFE_OVERRIDE_KEYS = frozenset(("core.abbrev", "core.quotepath"))
SAFE_OVERRIDE_PREFIXES = ("advice.", "color.", "log.", "user.")

COMMIT_LONG_OPTIONS_WITH_VALUE = frozenset(
    ("--reuse-message", "--reedit-message", "--fixup", "--squash", "--file", "--author", "--date",
     "--message", "--template", "--trailer", "--pathspec-from-file")
)
COMMIT_LONG_OPTIONS = COMMIT_LONG_OPTIONS_WITH_VALUE | frozenset(
    ("--all", "--patch", "--reset-author", "--short", "--branch", "--porcelain", "--long",
     "--null", "--signoff", "--no-signoff", "--no-verify", "--verify", "--allow-empty",
     "--allow-empty-message", "--cleanup", "--edit", "--no-edit", "--amend", "--no-post-rewrite",
     "--include", "--only", "--pathspec-file-nul", "--untracked-files", "--verbose", "--quiet",
     "--dry-run", "--status", "--no-status", "--gpg-sign", "--no-gpg-sign", "--interactive")
)
PUSH_LONG_OPTIONS_WITH_VALUE = frozenset(("--repo", "--push-option"))
PUSH_FORCE_OPTIONS = frozenset(("--force", "--force-with-lease"))
PUSH_LONG_OPTIONS = PUSH_LONG_OPTIONS_WITH_VALUE | PUSH_FORCE_OPTIONS | frozenset(
    ("--dry-run", "--porcelain", "--follow-tags", "--no-follow-tags", "--atomic", "--no-atomic",
     "--signed", "--no-signed", "--set-upstream", "--thin", "--no-thin", "--quiet", "--verbose",
     "--progress", "--ipv4", "--ipv6", "--verify", "--no-verify", "--force-if-includes",
     "--recurse-submodules", "--no-recurse-submodules")
)
# With these values of push.default a push without a refspec sends only the current branch.
CURRENT_BRANCH_PUSH_DEFAULTS = frozenset(("simple", "current"))
PUSH_CONFIG_PATTERN = r"^(push\.default|remote\..*\.(push|mirror))$"

CONFIG_WRITE_OPTIONS = frozenset(
    ("--add", "--unset", "--unset-all", "--replace-all", "--rename-section", "--remove-section",
     "--edit", "-e")
)
CONFIG_READ_OPTIONS = frozenset(
    ("--get", "--get-all", "--get-regexp", "--get-urlmatch", "--get-color", "--get-colorbool",
     "--list", "-l")
)
CONFIG_OPTIONS_WITH_VALUE = frozenset(("--file", "-f", "--blob", "--type", "--default", "--comment"))

def runs_option_values(subcommand, arguments):
    """Returns the values of the options of `git <subcommand>` that git runs as commands."""
    long_options, short_letters = COMMAND_RUNNING_OPTIONS.get(subcommand, ((), ""))
    values = []
    for index, word in enumerate(arguments):
        if word == "--":
            break
        if word.startswith("--"):
            name, has_equals, attached = word.partition("=")
            is_runner = len(name) >= SHORTEST_SHORTENED_OPTION and any(
                option.startswith(name) for option in long_options
            )
        elif word.startswith("-"):
            positions = [word.find(letter, 1) for letter in short_letters]
            position = min((found for found in positions if found > 0), default=0)
            is_runner = position > 0
            attached = word[position + 1 :]
            has_equals = attached
        else:
            continue
        if is_runner:
            values.append(attached if has_equals else " ".join(arguments[index + 1 : index + 2]))
    return values


# Subcommand -> its options that create a branch and switch to it.
BRANCH_CREATING_OPTIONS = {
    "checkout": ("-b", "-B"),
    "switch": ("-c", "-C", "--create", "--force-create"),
}

def has_dynamic_part(word):
    """True when the word holds a variable or a substitution."""
    return "$" in word or "`" in word


def is_expanded_word(word):
    """True when the shell replaces the word, as with a glob or braces."""
    return getattr(word, "expands", False)


def change_directory(directory, target):
    """Returns the folder `target` names from `directory`, or None when it cannot be known."""
    if target.startswith("~"):
        target = os.path.expanduser(target)
    if target.startswith("~") or target == "-" or has_dynamic_part(target):
        return None
    if os.path.isabs(target):
        return target
    return None if directory is None else os.path.join(directory, target)


class GitClassifier:
    """Classifies the `git` commands of one tool call for `classifier`, which collects them."""

    def __init__(self, classifier, project_root):
        self.classifier = classifier
        self.project_root = project_root
        # (folder, arguments) -> the finished Git process.
        self.query_results = {}
        # None until a command switches branches; then ((folder, git_dir), branch) for a branch
        # created in the call, or "unknown".
        self.switched_branch = None
        self.environment = autonomy.clean_git_environment(
            autonomy.home_dir_from_password_database(), protected_folders=[project_root]
        )

    def ask_as_unclassified(self):
        self.classifier.ask_as_unclassified()

    def add_class(self, class_name):
        self.classifier.classes.add(class_name)

    def query(self, directory, arguments):
        """Returns the finished `git <arguments>` in `directory`, or None past the query limit."""
        key = (directory, tuple(arguments))
        if key not in self.query_results:
            if len(self.query_results) >= MAX_GIT_QUERIES:
                self.ask_as_unclassified()
                return None
            self.query_results[key] = autonomy.run_git(directory, arguments, self.environment)
        return self.query_results[key]

    def query_text(self, directory, arguments):
        result = self.query(directory, arguments)
        if result is None or result.returncode != 0:
            return None
        return result.stdout.strip()

    def classify(self, invocation, arguments, directory, git_dir=None, work_tree=None):
        """Classifies `git <arguments>` run in `directory`."""
        index = 0
        while index < len(arguments) and arguments[index].startswith("-"):
            option, has_equals, value = arguments[index].partition("=")
            index += 1
            if option in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"):
                if not has_equals:
                    value = arguments[index] if index < len(arguments) else ""
                    index += 1
                if option == "-C":
                    directory = change_directory(directory, value)
                elif option == "--git-dir":
                    git_dir = value
                elif option == "--work-tree":
                    work_tree = value
                elif option in ("-c", "--config-env"):
                    self.classify_config_override(value)
            elif option in ("--version", "--help", "-h", "-v"):
                return
            elif option not in GIT_GLOBAL_FLAGS:
                self.ask_as_unclassified()
        if index >= len(arguments):
            # `xargs git`: the subcommand comes from elsewhere.
            if invocation.has_unknown_arguments:
                self.ask_as_unclassified()
            return
        subcommand, rest = arguments[index], arguments[index + 1 :]
        if subcommand in ("help", "version"):
            return
        if has_dynamic_part(subcommand) or is_expanded_word(subcommand):
            self.ask_as_unclassified()
            return
        if not self.targets_project(directory, git_dir, work_tree):
            self.ask_as_unclassified()
        if subcommand in GIT_BUILTIN_SUBCOMMANDS:
            self.classify_subcommand(invocation, subcommand, rest, directory, git_dir)
        else:
            self.classify_alias(invocation, subcommand, rest, directory, git_dir, work_tree)

    def classify_config_override(self, assignment):
        key = assignment.partition("=")[0].lower()
        if key == "core.hookspath":
            self.add_class(WEAKENING_CLASS)
        elif key not in SAFE_OVERRIDE_KEYS and not key.startswith(SAFE_OVERRIDE_PREFIXES):
            self.ask_as_unclassified()

    def common_git_dir(self, directory, git_dir=None):
        selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
        return self.query_text(
            directory, [*selection, "rev-parse", "--path-format=absolute", "--git-common-dir"]
        )

    def targets_project(self, directory, git_dir, work_tree):
        """True when the folders git would use share the project's common Git folder."""
        if directory is None or any(has_dynamic_part(part or "") for part in (git_dir, work_tree)):
            return False
        project = self.common_git_dir(self.project_root)
        targets = [self.common_git_dir(directory, git_dir)]
        if work_tree is not None:
            targets.append(self.common_git_dir(change_directory(directory, work_tree) or directory))
        return all(
            target is not None and os.path.exists(target) and os.path.samefile(target, project)
            for target in targets
        )

    def classify_alias(self, invocation, name, arguments, directory, git_dir, work_tree):
        """Classifies what the alias `name` runs; a name that is no readable alias asks."""
        value = None
        if directory is not None and ALIAS_NAME.fullmatch(name):
            selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
            value = self.query_text(directory, [*selection, "config", "--get", f"alias.{name}"])
        if not value or invocation.nesting >= MAX_SCRIPT_NESTING:
            self.ask_as_unclassified()
            return
        if value.startswith("!"):
            script = f"{value[1:]} {shlex.join(arguments)}"
            self.classifier.classify_script(script, directory, invocation.nesting + 1, True)
            return
        try:
            commands = autonomy_shell_words.split_shell_commands(value)
        except autonomy_shell_words.UnparsedShellText:
            commands = []
        if len(commands) != 1:
            self.ask_as_unclassified()
            return
        invocation.nesting += 1
        self.classify(
            invocation, [*commands[0].words, *arguments], directory, git_dir, work_tree
        )
        invocation.nesting -= 1

    def classify_subcommand(self, invocation, subcommand, arguments, directory, git_dir):
        for script in runs_option_values(subcommand, arguments):
            self.classifier.classify_script(script, directory, invocation.nesting + 1, True)
        if subcommand in GIT_COMMIT_SUBCOMMANDS:
            self.add_class(COMMIT_CLASS)
            if invocation.has_unknown_arguments:
                self.ask_as_unclassified()
            if subcommand == "commit":
                self.classify_commit_options(arguments)
            else:
                self.classify_history_options(arguments)
        elif subcommand == "push":
            self.add_class(PUSH_CLASS)
            if invocation.has_unknown_arguments:
                self.ask_as_unclassified()
            self.classify_push(arguments, directory, git_dir)
        elif subcommand == "update-ref":
            self.add_class(WEAKENING_CLASS)
        elif subcommand == "config":
            self.classify_config_command(arguments)
        elif subcommand in GIT_UNCLASSIFIED_SUBCOMMANDS:
            self.ask_as_unclassified()
        elif subcommand in BRANCH_CREATING_OPTIONS:
            self.note_branch_switch(subcommand, arguments, (directory, git_dir))
        elif subcommand in ("submodule", "bisect"):
            self.classify_run_command(invocation, subcommand, arguments, directory)
        elif subcommand == "branch":
            names = [word for word in arguments if not word.startswith("-")]
            if len(names) < 2 and BRANCH_MOVING_OPTIONS & set(arguments):
                self.switched_branch = "unknown"
        elif subcommand == "symbolic-ref":
            names = [word for word in arguments if not word.startswith("-")]
            if len(names) > 1 and names[0] == "HEAD":
                self.switched_branch = "unknown"

    def classify_history_options(self, arguments):
        """Reads a skipped check of a command that creates commits."""
        for word in arguments:
            # Git accepts a shortened long option.
            if word.startswith("--no-veri") and "--no-verify".startswith(word):
                self.add_class(WEAKENING_CLASS)

    def classify_run_command(self, invocation, subcommand, arguments, directory):
        """Reads the command of `submodule foreach` and `bisect run`."""
        for index, word in enumerate(arguments):
            if word in ("foreach", "run"):
                start = index + 1
                while start < len(arguments) and arguments[start].startswith("-"):
                    start += 1
                command = arguments[start:]
                # One word is a script for the shell; several are a command and its arguments.
                script = command[0] if len(command) == 1 else shlex.join(command)
                if subcommand == "submodule":
                    # It runs in other repositories.
                    self.ask_as_unclassified()
                self.classifier.classify_script(script, directory, invocation.nesting + 1, True)
                return

    def read_options(self, arguments, long_options, long_with_value, short_flags, short_with_value,
                     short_with_attached_value=""):
        """Returns (options, positionals); an option git's list does not hold is unclassified.

        `options` holds long names and `-x` letters.
        """
        options, positionals = set(), []
        index = 0
        while index < len(arguments):
            word = arguments[index]
            index += 1
            if word == "--":
                positionals.extend(arguments[index:])
                break
            if word.startswith("--"):
                name, has_equals, _value = word.partition("=")
                options.add(name)
                if name not in long_options:
                    self.ask_as_unclassified()
                elif name in long_with_value and not has_equals:
                    index += 1
            elif word.startswith("-") and len(word) > 1:
                for position, letter in enumerate(word[1:], start=1):
                    options.add(f"-{letter}")
                    if letter in short_with_value:
                        index += 1 if position == len(word) - 1 else 0
                        break
                    if letter in short_with_attached_value:
                        break
                    if letter not in short_flags:
                        self.ask_as_unclassified()
                        break
            else:
                positionals.append(word)
        return options, positionals

    def classify_commit_options(self, arguments):
        options, _paths = self.read_options(
            arguments, COMMIT_LONG_OPTIONS, COMMIT_LONG_OPTIONS_WITH_VALUE,
            short_flags="apsvqeiozn", short_with_value="cCFtm", short_with_attached_value="uS",
        )
        if options & {"--no-verify", "-n"}:
            self.add_class(WEAKENING_CLASS)
        # A word standing where an option could: a variable or braces there can add one.
        before_paths = arguments[: arguments.index("--")] if "--" in arguments else arguments
        for previous, word in zip(["", *before_paths], before_paths):
            is_option_value = previous.startswith("-") and "=" not in previous
            adds_words = has_dynamic_part(word) and not word.startswith("-")
            if (adds_words and not is_option_value) or (is_expanded_word(word) and "{" in word):
                self.ask_as_unclassified()

    def classify_push(self, arguments, directory, git_dir):
        options, positionals = self.read_options(
            arguments, PUSH_LONG_OPTIONS, PUSH_LONG_OPTIONS_WITH_VALUE,
            short_flags="vqnfu46", short_with_value="o",
        )
        if options & (PUSH_FORCE_OPTIONS | {"-f", "--no-verify", "-n"}):
            self.add_class(WEAKENING_CLASS)
        if any(has_dynamic_part(word) or is_expanded_word(word) for word in arguments):
            self.ask_as_unclassified()
        if directory is None:
            return
        selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
        if self.switched_branch is None:
            current = self.query_text(
                directory, [*selection, "symbolic-ref", "--quiet", "--short", "HEAD"]
            )
        elif self.switched_branch != "unknown" and self.switched_branch[0] == (directory, git_dir):
            current = self.switched_branch[1]
        else:
            self.ask_as_unclassified()
            return
        refspecs = positionals[1:]
        if not refspecs:
            self.check_push_config(directory, selection)
        for refspec in refspecs:
            self.classify_refspec(refspec, current)

    def check_push_config(self, directory, selection):
        """Asks when the settings can make a push without a refspec send another branch."""
        result = self.query(
            directory, [*selection, "config", "--get-regexp", PUSH_CONFIG_PATTERN]
        )
        # Exit code 1 means neither setting exists.
        if result is None or result.returncode not in (0, 1):
            self.ask_as_unclassified()
            return
        push_default = "simple"
        for line in result.stdout.splitlines():
            key, _separator, value = line.partition(" ")
            if key == "push.default":
                push_default = value
            else:
                self.ask_as_unclassified()
        if push_default not in CURRENT_BRANCH_PUSH_DEFAULTS:
            self.ask_as_unclassified()

    def classify_refspec(self, refspec, current):
        if refspec.startswith("+"):
            self.add_class(WEAKENING_CLASS)
        source, has_colon, destination = refspec.removeprefix("+").partition(":")
        if not has_colon:
            destination = source
        elif not source:
            # It deletes the destination.
            self.ask_as_unclassified()
        if has_dynamic_part(destination) or "{}" in destination:
            self.ask_as_unclassified()
            return
        if destination in ("HEAD", "@"):
            destination = current
        if destination is None or destination.removeprefix("refs/heads/") != current:
            self.add_class(WEAKENING_CLASS)

    def note_branch_switch(self, subcommand, arguments, target):
        """Records the branch a later push goes from after `git checkout` or `git switch`."""
        creating = BRANCH_CREATING_OPTIONS[subcommand]
        branch = None
        for index, word in enumerate(arguments):
            if word == "--":
                break
            option, has_equals, value = word.partition("=")
            if word in creating:
                branch = " ".join(arguments[index + 1 : index + 2])
            elif has_equals and option in creating:
                branch = value
            elif word[:2] in creating and len(word) > 2 and not word.startswith("--"):
                branch = word[2:]
        # `checkout -- <paths>` restores files and leaves the branch.
        if branch is None and subcommand == "checkout" and "--" in arguments[:-1]:
            return
        known_target = self.switched_branch is None or (
            self.switched_branch != "unknown" and self.switched_branch[0] == target
        )
        if branch and known_target and not has_dynamic_part(branch):
            self.switched_branch = (target, branch)
        else:
            self.switched_branch = "unknown"

    def classify_config_command(self, arguments):
        options, positionals = set(), []
        index = 0
        while index < len(arguments):
            word = arguments[index]
            index += 1
            if word in CONFIG_OPTIONS_WITH_VALUE:
                index += 1
            elif word.startswith("-"):
                options.add(word.partition("=")[0])
            else:
                positionals.append(word)
        verb = positionals[0] if positionals else ""
        if verb in ("get", "list"):
            return
        if verb in ("set", "unset", "rename-section", "remove-section", "edit"):
            positionals = positionals[1:]
        elif options & CONFIG_READ_OPTIONS:
            return
        elif not options & CONFIG_WRITE_OPTIONS and len(positionals) < 2:
            return
        key = positionals[0].lower() if positionals else ""
        # Writing these changes a local control; the local-control rule blocks it.
        if key == "autonomy" or key.startswith(("autonomy.", "include")):
            self.ask_as_unclassified()
        else:
            self.add_class(WEAKENING_CLASS)
