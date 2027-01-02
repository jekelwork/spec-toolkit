"""Gives a `git push` command its classes for the autonomy hooks (research R4).

It reads the push settings and follows the branch switches of the call, so a push is judged by the
branch it can send.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy_shell_words and autonomy_call_notes. Git runs through the
GitClassifier it works for.
"""

from autonomy_call_notes import WEAKENING_CLASS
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


class PushClassifier:
    """Classifies the `git push` commands of one tool call for `git`, its GitClassifier."""

    def __init__(self, git):
        self.git = git
        # None until a command switches branches; then ((folder, git_dir), branch) for a branch
        # created in the call, or "unknown".
        self.switched_branch = None

    def classify_push(self, arguments, directory, git_dir):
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
        if refspec.startswith("+"):
            self.git.add_class(WEAKENING_CLASS)
        source, has_colon, destination = refspec.removeprefix("+").partition(":")
        if not has_colon:
            destination = source
        elif not source:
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
