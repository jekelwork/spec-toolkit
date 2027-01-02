"""Says which Git commands only read and which folders are temporary, for the autonomy hooks
(research R4, risk 3).

The lists name what reads, so a command that nobody listed counts as one that can change
something.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy and autonomy_shell_words.
"""

import re

import autonomy
from autonomy_shell_words import has_dynamic_part, is_expanded_word

# A repository in one of these is scratch work, so a change to it is no risk.
TEMPORARY_FOLDERS = ("/tmp", "/var/tmp", "/var/folders")
# Git commands that only read, whatever their other words are.
READING_GIT_COMMANDS = frozenset(
    """annotate archive blame bugreport cat-file check-attr check-ignore check-mailmap
    check-ref-format cherry clone count-objects describe diagnose diff diff-files diff-index
    diff-tree difftool fast-export fetch for-each-ref fsck grep hash-object log ls-files ls-remote
    ls-tree merge-base merge-tree name-rev patch-id range-diff rev-list rev-parse shortlog show
    show-branch show-ref status var verify-commit verify-pack verify-tag whatchanged""".split()
)
# Subcommand -> the first words of the forms of it that only read.
READING_VERBS = {
    "stash": ("list", "show"),
    "notes": ("list", "show"),
    "worktree": ("list",),
    "sparse-checkout": ("list",),
    "submodule": ("status",),
}
# Those of them that list when no word follows.
COMMANDS_THAT_LIST_ALONE = frozenset(("notes", "submodule"))
# What `git remote` can be followed by, also after `-v`, and still only read or fetch.
READING_REMOTE_VERBS = ("show", "get-url", "update")
# Options of `git branch` and `git tag` that make their operands names or patterns to list.
LISTING_FILTER_OPTIONS = frozenset(
    ("--list", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at")
)
LISTING_OPTIONS = LISTING_FILTER_OPTIONS | frozenset(
    ("--sort", "--no-sort", "--format", "--column", "--no-column", "--color", "--no-color",
     "--ignore-case", "--omit-empty")
)
BRANCH_AND_TAG_LISTING_OPTIONS = {
    "branch": LISTING_OPTIONS
    | frozenset(("--all", "--remotes", "--verbose", "--abbrev", "--no-abbrev", "--show-current")),
    "tag": LISTING_OPTIONS,
}
# The same as short letters, which can stand in one word: `-av`, or `-ln3` for a tag.
BRANCH_AND_TAG_LISTING_LETTERS = {
    "branch": re.compile(r"-[arvli]+"),
    "tag": re.compile(r"-(?:[li]+|[li]*n[0-9]*)"),
}
# Of these letters, the ones that make the operands patterns, as LISTING_FILTER_OPTIONS do.
LISTING_FILTER_LETTERS = {"branch": frozenset("l"), "tag": frozenset("ln")}
# Without an `=`, git takes the next word as their value.
LISTING_OPTIONS_TAKING_A_WORD = frozenset(("--sort", "--format"))
CONFIG_READ_OPTIONS = frozenset(
    ("--get", "--get-all", "--get-regexp", "--get-urlmatch", "--get-color", "--get-colorbool",
     "--list", "-l")
)
CONFIG_OPTIONS_WITH_VALUE = frozenset(
    ("--file", "-f", "--blob", "--type", "--default", "--comment")
)
# `git config` options that take no word and can stand before a reading option.
CONFIG_FLAGS = frozenset(
    """--global --system --local --worktree --show-origin --show-scope --show-names --name-only
    --includes --no-includes --null -z --bool --int --bool-or-int --path --expiry-date
    --no-type""".split()
)


def is_in_a_temporary_folder(path):
    """True when the absolute `path` is or lies in a temporary folder, both after realpath."""
    return any(autonomy.is_inside_folder(path, folder) for folder in TEMPORARY_FOLDERS)


def shortens_an_output_option(option):
    """True for `--output` or `--output-directory`, or a shortened option git takes for one."""
    return option.startswith("--ou") and "--output-directory".startswith(option)


def lists_branches_or_tags(subcommand, arguments):
    """True when `git branch` or `git tag` with these `arguments` only lists."""
    has_operands = operands_are_patterns = False
    words = iter(arguments)
    for word in words:
        option, has_equals, _value = word.partition("=")
        if not word.startswith("-"):
            has_operands = True
        elif BRANCH_AND_TAG_LISTING_LETTERS[subcommand].fullmatch(word):
            if LISTING_FILTER_LETTERS[subcommand] & set(word):
                operands_are_patterns = True
        elif option not in BRANCH_AND_TAG_LISTING_OPTIONS[subcommand]:
            return False
        elif option in LISTING_FILTER_OPTIONS:
            operands_are_patterns = True
        elif option in LISTING_OPTIONS_TAKING_A_WORD and not has_equals:
            next(words, "")
    return operands_are_patterns or not has_operands


def is_one_config_key(word):
    """True when `git config <word>` reads the key `word`, which has a dot or cannot be read."""
    if word.startswith("-"):
        return False
    return "." in word or has_dynamic_part(word) or is_expanded_word(word)


def reads_git_config(arguments):
    """True when `git config` with these `arguments` only reads."""
    if arguments[:1] in (["get"], ["list"]):
        return True
    if len(arguments) == 1 and is_one_config_key(arguments[0]):
        return True
    words = iter(arguments)
    for word in words:
        if word in CONFIG_READ_OPTIONS:
            return True
        option, has_equals, _value = word.partition("=")
        if word in CONFIG_OPTIONS_WITH_VALUE:
            next(words, "")
        elif word not in CONFIG_FLAGS and not (has_equals and option in CONFIG_OPTIONS_WITH_VALUE):
            # Git reads no option after the first operand, and a shortened one can take a word.
            return False
    return False


def deletes_a_symbolic_ref(option):
    """True for the delete option of `git symbolic-ref`, also bundled or shortened."""
    if option.startswith("--"):
        return len(option) > 2 and "--delete".startswith(option)
    return "d" in option


def reads_symbolic_ref(arguments):
    """True when `git symbolic-ref` with these `arguments` only prints one ref."""
    options = [word for word in arguments if word.startswith("-")]
    names_one = len(arguments) - len(options) == 1
    return names_one and not any(map(deletes_a_symbolic_ref, options))


def git_reads_only(subcommand, arguments):
    """True when `git <subcommand> <arguments>` is a reading command or a reading form.

    A word the hooks cannot read counts as a name or a value, and words from `xargs` or
    `find -exec` count as nothing. A file that an option writes is not checked here.
    """
    if subcommand in READING_GIT_COMMANDS:
        return True
    if subcommand in BRANCH_AND_TAG_LISTING_OPTIONS:
        return lists_branches_or_tags(subcommand, arguments)
    if subcommand == "remote":
        verbs = arguments[1:] if arguments[:1] in (["-v"], ["--verbose"]) else arguments
        return not verbs or verbs[0] in READING_REMOTE_VERBS
    if subcommand == "reflog":
        # Before any other word, an option belongs to `show`.
        return not arguments or arguments[0] == "show" or arguments[0].startswith("-")
    if subcommand == "symbolic-ref":
        return reads_symbolic_ref(arguments)
    if subcommand == "config":
        return reads_git_config(arguments)
    if not arguments:
        return subcommand in COMMANDS_THAT_LIST_ALONE
    return arguments[0] in READING_VERBS.get(subcommand, ())
