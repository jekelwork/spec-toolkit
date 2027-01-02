"""Gives a `git push` command its classes and notes its risks for the autonomy hooks (research R4).

It reads the push settings and follows the branch switches of the call, so a push is judged by the
branch it can send. The classes and the risks are read apart: where the class is unclassified, the
words of the command can still name a risk.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy_shell_words, autonomy_call_notes and autonomy_git_reading.
Git runs through the GitClassifier it works for.
"""

import os
import re

from autonomy_call_notes import NO_VERIFY_RISK, WEAKENING_CLASS, note_risk
from autonomy_git_reading import is_in_a_temporary_folder
from autonomy_shell_words import has_dynamic_part, is_expanded_word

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

# Subcommand -> its options that create a branch and switch to it.
BRANCH_CREATING_OPTIONS = {
    "checkout": ("-b", "-B"),
    "switch": ("-c", "-C", "--create", "--force-create"),
}
# `git branch`'s options that move or copy a branch: with one name it is the current one.
BRANCH_MOVING_OPTIONS = frozenset(("-m", "-M", "-c", "-C", "--move", "--copy"))

# Every long option of `git push` that a shortened one can mean, as far as the risks need: a
# prefix stands for an option only when it starts no other one.
PUSH_ALL_LONG_OPTIONS = PUSH_LONG_OPTIONS | frozenset(
    ("--all", "--branches", "--mirror", "--tags", "--delete", "--prune", "--receive-pack",
     "--exec", "--no-verbose", "--no-dry-run")
)
# Those whose value can be the next word.
PUSH_OPTIONS_TAKING_A_WORD = PUSH_LONG_OPTIONS_WITH_VALUE | frozenset(
    ("--receive-pack", "--exec", "--recurse-submodules")
)
FORCE_RISK = "force-pushes"
# Option -> the risk it is by itself.
PUSH_OPTION_RISKS = {
    "--no-verify": NO_VERIFY_RISK,
    "--all": "pushes every branch (--all)",
    "--branches": "pushes every branch (--all)",
    "--tags": "pushes every tag (--tags)",
    "--mirror": "mirrors to the remote (--mirror)",
    "--prune": "deletes branches on the remote (--prune)",
}
MATCHING_RISK = "pushes every matching branch (:)"
# With these a push without a refspec does not follow the push settings.
OPTIONS_THAT_NAME_WHAT_IS_PUSHED = frozenset(
    ("--all", "--branches", "--mirror", "--tags", "--delete", "-d")
)
# With these values of push.default a push without a refspec sends no other branch.
HARMLESS_PUSH_DEFAULTS = CURRENT_BRANCH_PUSH_DEFAULTS | {"nothing"}
# The places of a push that is a risk by where it runs.
TEMPORARY_REPOSITORY = "a repository in a temporary folder"
NO_REPOSITORY = "a folder without a repository"
TAG_REFS = "refs/tags/"
REMOTE_ADDRESS_PATTERN = r"^remote\..*\.(pushurl|url)$"
# What the words say of a remote that the hooks cannot read.
UNREADABLE_ADDRESS = "another repository"
# `git clone`'s options whose value is the next word.
CLONE_OPTIONS_WITH_VALUE = frozenset(
    """-b --branch --revision -o --origin -c --config -u --upload-pack -j --jobs --depth --filter
    --reference --reference-if-able --separate-git-dir --server-option --shallow-since
    --shallow-exclude --template --bundle-uri --ref-format""".split()
)


def full_option(name, options):
    """Returns the one of `options` that git reads the long option `name` as, else None."""
    if name in options:
        return name
    matches = [option for option in options if option.startswith(name)]
    return matches[0] if len(matches) == 1 else None


def push_words(arguments):
    """Returns (options, operands, the value of --repo or None) of `git push`, a shortened long
    option written out."""
    options, operands, repository = set(), [], None
    words = iter(arguments)
    for word in words:
        if word == "--":
            operands.extend(words)
        elif word.startswith("--"):
            name, has_equals, value = word.partition("=")
            option = full_option(name, PUSH_ALL_LONG_OPTIONS)
            options.add(option)
            if option in PUSH_OPTIONS_TAKING_A_WORD and not has_equals:
                value = next(words, "")
            if option == "--repo":
                repository = value
        elif word.startswith("-") and len(word) > 1:
            for position, letter in enumerate(word[1:], start=1):
                if letter == "o":
                    # Its value is the rest of the word, else the next word.
                    if position == len(word) - 1:
                        next(words, None)
                    break
                options.add(f"-{letter}")
        else:
            operands.append(word)
    return options, operands, repository


def is_a_url(address):
    """True when `address` is a URL or `host:path`, and no folder of this computer."""
    return "://" in address or ":" in address.partition("/")[0]


def shown_address(address):
    """Returns a remote's address as the words of a risk show it, without login and query."""
    if "::" in address:
        # Git runs a program with the rest, which can hold anything.
        return UNREADABLE_ADDRESS
    if not is_a_url(address):
        return address
    scheme, separator, rest = address.partition("://") if "://" in address else ("", "", address)
    location = re.split("[?#]", rest)[0]
    host, slash, path = location.partition("/")
    shown = f"{scheme}{separator}{host.rpartition('@')[2]}{slash}{path}"
    # Another `@` can end a login that holds a `/`, `?` or `#`.
    return UNREADABLE_ADDRESS if "@" in shown + rest[len(location) :] else shown


def is_a_temporary_address(address, directory):
    """True when a remote's `address`, used from `directory`, is a folder in a temporary one."""
    path = address.removeprefix("file://")
    if is_a_url(path) or path.startswith("~"):
        return False
    return is_in_a_temporary_folder(os.path.join(directory, path))


def split_refspec(refspec):
    """Returns (forced, source, destination); a refspec without a colon names both."""
    plain = refspec.removeprefix("+")
    source, has_colon, destination = plain.partition(":")
    return plain != refspec, source, destination if has_colon else source


def shown_branch(name):
    """Returns the branch `name` as the words of a risk show it, else None: a URL can hold a
    login, and a variable, braces or the `{}` of `xargs` name no branch."""
    if not name or ":" in name or "//" in name or "{" in name or has_dynamic_part(name):
        return None
    return name.removeprefix("refs/heads/")


def other_branch_risk(name):
    """Returns the words of a push to `name`, which is not the current branch."""
    branch = shown_branch(name)
    if branch is None:
        return "pushes to a branch that is not the current one"
    if "*" in branch:
        return f"pushes every branch or tag that matches {name}"
    return f"pushes to {branch}, which is not the current branch"


def pushed_tag_risk(name):
    """Returns the words of a push to `name`, a ref below `refs/tags/`."""
    tag = (shown_branch(name) or "").removeprefix(TAG_REFS)
    if "*" in tag:
        return other_branch_risk(name)
    return f"pushes the tag {tag}" if tag else "pushes a tag"


def deletion_risk(name):
    branch = shown_branch(name)
    if branch is None:
        return "deletes a branch on the remote"
    if branch.startswith(TAG_REFS):
        return f"deletes a tag on the remote ({branch.removeprefix(TAG_REFS)})"
    return f"deletes a branch on the remote ({branch})"


def setting_risk(key):
    """Returns the words of a push setting. The middle of a key is a remote's name, which can hold
    a login, so it is not shown."""
    first, *middle, last = key.split(".")
    return f"can push another branch through the Git setting {first}.{'….' if middle else ''}{last}"


def sends_nothing(options):
    """True when `git push` with these `options`, as push_words reads them, is only tried out."""
    return bool(options & {"-n", "--dry-run"}) and "--no-dry-run" not in options


def only_tries_out_a_push(subcommand, arguments):
    """True when `git <subcommand> <arguments>` is a push that sends nothing (`--dry-run`)."""
    return subcommand == "push" and sends_nothing(push_words(arguments)[0])


class PushClassifier:
    """Classifies the `git push` commands of one tool call for `git`, its GitClassifier."""

    def __init__(self, git):
        self.git = git
        # None until a command switches branches; then ((folder, git_dir), branch) for a branch
        # created in the call, or "unknown".
        self.switched_branch = None
        # The same for the risks, which follow more switches and each repository apart: its key ->
        # the branch HEAD is on now, None when unknown.
        self.branch_for_repository = {}
        # The lookups of those keys, so that they leave the other risks theirs.
        self.repository_lookups = {}
        # True once a command switched branches in a folder the hooks cannot work out.
        self.switched_in_unknown_folder = False
        # True once the call clones a repository from outside the temporary folders.
        self.clones_from_outside = False

    def classify_push(self, arguments, directory, git_dir, place):
        self.classify_push_command(arguments, directory, git_dir)
        # After the classes, so that it reuses their Git queries.
        self.note_push_risks(arguments, directory, git_dir, place)

    def classify_push_command(self, arguments, directory, git_dir):
        options, positionals = self.git.read_options(
            arguments, PUSH_LONG_OPTIONS, PUSH_LONG_OPTIONS_WITH_VALUE,
            short_flags="vqnfu46", short_with_value="o",
        )
        if options & (PUSH_FORCE_OPTIONS | {"-f", "--no-verify", "-n"}):
            self.git.add_class(WEAKENING_CLASS)
        if any(has_dynamic_part(word) or is_expanded_word(word) for word in arguments):
            self.git.ask_as_unclassified()
        if directory is None:
            return
        selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
        if self.switched_branch is None:
            current = self.git.query_text(
                directory, [*selection, "symbolic-ref", "--quiet", "--short", "HEAD"]
            )
        elif self.switched_branch != "unknown" and self.switched_branch[0] == (directory, git_dir):
            current = self.switched_branch[1]
        else:
            self.git.ask_as_unclassified()
            return
        # With `--repo` no operand has to name the remote, so each can be a refspec.
        refspecs = positionals if "--repo" in options else positionals[1:]
        if not refspecs:
            self.check_push_config(directory, selection)
        for refspec in refspecs:
            self.classify_refspec(refspec, current)

    def check_push_config(self, directory, selection):
        """Asks when the settings can make a push without a refspec send another branch."""
        result = self.git.query(
            directory, [*selection, "config", "--get-regexp", PUSH_CONFIG_PATTERN]
        )
        # Exit code 1 means neither setting exists.
        if result is None or result.returncode not in (0, 1):
            self.git.ask_as_unclassified()
            return
        push_default = "simple"
        for line in result.stdout.splitlines():
            key, _separator, value = line.partition(" ")
            if key == "push.default":
                push_default = value
            else:
                self.git.ask_as_unclassified()
        if push_default not in CURRENT_BRANCH_PUSH_DEFAULTS:
            self.git.ask_as_unclassified()

    def classify_refspec(self, refspec, current):
        forced, source, destination = split_refspec(refspec)
        if forced:
            self.git.add_class(WEAKENING_CLASS)
        if not source and ":" in refspec:
            # It deletes the destination.
            self.git.ask_as_unclassified()
        if has_dynamic_part(destination) or "{}" in destination:
            self.git.ask_as_unclassified()
            return
        if destination in ("HEAD", "@"):
            destination = current
        if destination is None or destination.removeprefix("refs/heads/") != current:
            self.git.add_class(WEAKENING_CLASS)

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
        if branch is None:
            self.note_switch_to_operand(arguments, target)
        else:
            self.record_branch(target, None if has_dynamic_part(branch) else branch)

    def repository_key(self, directory, git_dir):
        """Returns what stands for the working copy at `directory`: its Git folder, or the folder
        itself when no repository is there yet."""
        selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
        result = self.git.risk_query(
            directory, [*selection, "rev-parse", "--absolute-git-dir"], self.repository_lookups
        )
        found = result is not None and result.returncode == 0
        return result.stdout.strip() if found else (directory, git_dir)

    def record_branch(self, target, branch):
        """Records for the risks that HEAD at `target` is on `branch` now, None when unknown."""
        if target[0] is None or has_dynamic_part(target[1] or ""):
            # It can have been any repository.
            self.branch_for_repository.clear()
            self.switched_in_unknown_folder = True
        else:
            self.branch_for_repository[self.repository_key(*target)] = branch

    def note_switch_to_operand(self, arguments, target):
        """Records for the risks where `git checkout <name>` or `git switch <name>` leaves HEAD."""
        operands = [word for word in arguments if not word.startswith("-")]
        detaches = any(word == "-d" or word.startswith("--det") for word in arguments)
        directory, git_dir = target
        branch = None
        if len(operands) == 1 and not detaches and directory is not None:
            name = operands[0]
            if name in ("HEAD", "@"):
                return
            found = name != "." and self.is_a_branch(name, directory, git_dir)
            if found:
                branch = name
            elif found is not None and os.path.exists(os.path.join(directory, name)):
                # It restores that path and leaves the branch.
                return
        self.record_branch(target, branch)

    def is_a_branch(self, name, directory, git_dir):
        """True when a local branch or a branch of a remote is called `name`; None when the
        hooks cannot tell."""
        if has_dynamic_part(name) or is_expanded_word(name) or set(name) & set("*?["):
            return None
        selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
        result = self.git.risk_query(
            directory,
            [*selection, "for-each-ref", "--format=%(refname)", f"refs/heads/{name}",
             f"refs/remotes/*/{name}"],
        )
        if result is None or result.returncode != 0:
            return None
        # A pattern also lists the refs below it.
        return any(
            ref == f"refs/heads/{name}"
            or (ref.startswith("refs/remotes/") and ref.split("/", 3)[3:] == [name])
            for ref in result.stdout.splitlines()
        )

    def note_branch_rename(self, old_name, new_name, target):
        """Records for the risks that `git branch -m` renamed a branch, which can be the current
        one."""
        known, current = self.branch_for_risks(*target)
        if known and current == old_name:
            self.record_branch(target, None if has_dynamic_part(new_name) else new_name)

    def forget_branch(self, target=(None, None)):
        """Records that a command moved HEAD at `target` to where the hooks cannot follow."""
        self.switched_branch = "unknown"
        self.record_branch(target, None)

    def note_clone(self, arguments, directory):
        """Records a `git clone` from outside the temporary folders; a source that the hooks
        cannot read does not count."""
        words = iter(arguments)
        source = None
        for word in words:
            if word in CLONE_OPTIONS_WITH_VALUE:
                next(words, None)
            elif not word.startswith("-"):
                source = word
                break
        if source is None or is_expanded_word(source):
            return
        readings, unknown = self.git.classifier.writes.expansions(source)
        if unknown or any(has_dynamic_part(reading) for reading in readings):
            return
        if not all(is_a_temporary_address(reading, directory or "/") for reading in readings):
            self.clones_from_outside = True

    def note_push_risks(self, arguments, directory, git_dir, place):
        options, operands, repository = push_words(arguments)
        if sends_nothing(options):
            return
        if options & (PUSH_FORCE_OPTIONS | {"-f"}):
            note_risk(FORCE_RISK)
        for option, risk in PUSH_OPTION_RISKS.items():
            if option in options:
                note_risk(risk)
        remote = repository if repository is not None else next(iter(operands), None)
        if place == TEMPORARY_REPOSITORY:
            for address in self.outside_addresses(remote, directory, git_dir):
                note_risk(f"pushes from a temporary folder to {address}")
        elif place == NO_REPOSITORY and self.clones_from_outside:
            note_risk("pushes from a repository that this call clones")
        # As the classes read them: with `--repo` each operand can be a refspec.
        refspecs = operands if "--repo" in options else operands[1:]
        deletes = bool(options & {"--delete", "-d"})
        words = iter(refspecs)
        for refspec in words:
            if refspec == "tag":
                # `tag <name>` is git's short way to write the tag's ref.
                refspec = f"{TAG_REFS}{next(words, '')}"
            self.note_refspec_risks(refspec, deletes, directory, git_dir)
        if not refspecs and not options & OPTIONS_THAT_NAME_WHAT_IS_PUSHED:
            self.note_setting_risks(remote, directory, git_dir)

    def outside_addresses(self, remote, directory, git_dir):
        """Returns what a push to `remote`, or to any configured one when it is None, can reach
        outside the temporary folders, as the words of a risk show it."""
        if remote is not None and (has_dynamic_part(remote) or is_expanded_word(remote)):
            return [UNREADABLE_ADDRESS]
        selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
        result = self.git.risk_query(
            directory, [*selection, "config", "--get-regexp", REMOTE_ADDRESS_PATTERN]
        )
        # Exit code 1 means no remote is configured.
        if result is None or result.returncode not in (0, 1):
            return [UNREADABLE_ADDRESS]
        configured = {}
        for line in result.stdout.splitlines():
            key, _separator, address = line.partition(" ")
            name, _dot, setting = key.removeprefix("remote.").rpartition(".")
            configured.setdefault(name, {}).setdefault(setting, []).append(address)
        if remote is None:
            settings = configured.values()
        elif remote in configured:
            settings = [configured[remote]]
        elif "/" in remote or os.path.exists(os.path.join(directory, remote)):
            settings = [{"url": [remote]}]
        else:
            # A name that only a later Git setting explains.
            return [UNREADABLE_ADDRESS]
        addresses = [
            address
            for setting in settings
            for address in setting.get("pushurl") or setting.get("url", ())
        ]
        return [
            shown_address(address)
            for address in addresses
            if not is_a_temporary_address(address, directory)
        ]

    def note_refspec_risks(self, refspec, deletes, directory, git_dir):
        forced, source, destination = split_refspec(refspec)
        if forced:
            note_risk(FORCE_RISK)
        empty_source = not source and ":" in refspec
        if empty_source and not destination:
            note_risk(MATCHING_RISK)
        elif empty_source or deletes:
            note_risk(deletion_risk(destination))
        elif destination.startswith(TAG_REFS):
            note_risk(pushed_tag_risk(destination))
        elif not (
            has_dynamic_part(destination) or "{}" in destination or is_expanded_word(destination)
        ):
            known, current = self.branch_for_risks(directory, git_dir)
            if destination in ("HEAD", "@"):
                destination = current
            if known and (
                destination is None or destination.removeprefix("refs/heads/") != current
            ):
                note_risk(other_branch_risk(destination))

    def branch_for_risks(self, directory, git_dir):
        """Returns (known, branch) for HEAD in `directory`; a known None is a detached HEAD."""
        if directory is None:
            return False, None
        if self.branch_for_repository:
            key = self.repository_key(directory, git_dir)
            if key in self.branch_for_repository:
                branch = self.branch_for_repository[key]
                return branch is not None, branch
        if self.switched_in_unknown_folder:
            return False, None
        selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
        result = self.git.risk_query(
            directory, [*selection, "symbolic-ref", "--quiet", "--short", "HEAD"]
        )
        # Exit code 1: HEAD is on no branch. Any other failure: no repository is there.
        if result is None or result.returncode not in (0, 1):
            return False, None
        return True, result.stdout.strip() if result.returncode == 0 else None

    def note_setting_risks(self, remote, directory, git_dir):
        """Notes the settings that make a push without a refspec send another branch."""
        if directory is None:
            return
        selection = [] if git_dir is None else [f"--git-dir={git_dir}"]
        result = self.git.risk_query(
            directory, [*selection, "config", "--get-regexp", PUSH_CONFIG_PATTERN]
        )
        if result is None or result.returncode != 0:
            return
        push_default = "simple"
        for line in result.stdout.splitlines():
            key, _separator, value = line.partition(" ")
            if key == "push.default":
                push_default = value
                continue
            name, _dot, setting = key.removeprefix("remote.").rpartition(".")
            if remote in (None, name) and (setting, value) != ("mirror", "false"):
                note_risk(setting_risk(key))
        if push_default not in HARMLESS_PUSH_DEFAULTS:
            note_risk(setting_risk("push.default"))
