"""Tells the autonomy hooks' classifier when a program could run a git or gh command that a
shell variable or substitution holds.

Only what the script itself sets counts, because variables do not last from one of an agent's
shell calls to the next. A variable holds git text when the script assigns it a value naming git
or gh, or one taken from such a variable or substitution. A substitution can print git text when a
program besides git and gh in it is given words or input that name git or gh, or that take from
such a variable.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy_shell_words and autonomy_git_classes.
"""

import os
import re

import autonomy_shell_words
from autonomy_git_classes import has_dynamic_part

GIT_MENTION = re.compile(r"(?<![a-z0-9_])(?:git|gh)(?![a-z0-9_])", re.IGNORECASE)
# `git`, `git-<name>` or `gh` as a word of its own in some text, such as an argument of a program;
# a path such as `.git/config` or `name.git` is none.
GIT_WORD_IN_TEXT = re.compile(
    r"(?<![A-Za-z0-9_.])(?:git(?:\.exe)?(?![A-Za-z0-9_./])|gh(?:\.exe)?(?![A-Za-z0-9_./-]))",
    re.IGNORECASE,
)
SHELL_ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\+?=(.*)", re.DOTALL)
RESERVED_WORDS = frozenset(
    ("!", "{", "}", "if", "then", "else", "elif", "fi", "do", "done", "while", "until", "coproc")
)
EXPORT_COMMANDS = frozenset(("export", "declare", "typeset", "readonly", "local"))
# `declare -x`, `set -a` and zsh's `setopt` also pass variables on to the programs started later.
EXPORTING_DECLARE_OPTION = re.compile(r"-[A-Za-z]*x[A-Za-z]*")
EXPORT_ALL_FLAG = re.compile(r"-[A-Za-z]*a[A-Za-z]*")
# The programs an unknown program's arguments are searched for.
CLASSIFIED_PROGRAM_NAMES = frozenset({"git", "gh"})
# Their plain words are only text to print.
PRINTING_COMMANDS = frozenset(("echo", "printf"))
# They have no option that runs a command, so their plain words and input are only data.
READER_COMMANDS = frozenset(
    """cat grep head tail wc ls which type whereis touch mkdir rmdir rm cp mv""".split()
)
# Shell words that run nothing a variable holds; the two sets below evaluate one after an option.
BUILTINS_THAT_RUN_NO_WORD = frozenset(
    "cd pushd popd exit return shift set true false : wait for case select".split()
)
TEST_COMMANDS = frozenset(("test", "[", "[["))
# `-i` makes a declared value arithmetic and `-n` a reference, and both can run a substitution.
EVALUATING_DECLARE_OPTION = re.compile(r"-[A-Za-z]*[in][A-Za-z]*")
# Expansions that run code a variable holds.
EVALUATED_EXPANSIONS = ("${(", "@P}", "$((")
# Stands for what `read` gets from the input of a `done`; no variable can have the name.
LOOP_INPUT = "<loop input>"


def mentions_git_or_gh(text):
    """True when `git` or `gh` stands in `text`, also as part of a path."""
    return GIT_MENTION.search(text) is not None


def program_name(word):
    """Returns the name of the program `word` runs, without its folder and `.exe`."""
    name = os.path.basename(word)
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return name.lower() if name.lower() in CLASSIFIED_PROGRAM_NAMES else name


def evaluates_a_word(arguments):
    return any(mark in word for word in arguments for mark in EVALUATED_EXPANSIONS)


def assigns_with_printf(name, arguments):
    """True for `printf -v`, where the variable's name can hold a substitution."""
    return name == "printf" and any(word.startswith("-v") for word in arguments)


def takes_only_data(name, arguments):
    """True for a printing or reading program that does nothing but that with its words."""
    if name in PRINTING_COMMANDS:
        return not assigns_with_printf(name, arguments) and not evaluates_a_word(arguments)
    return name in READER_COMMANDS


def evaluates_its_words(name, arguments):
    """True when the shell runs what a variable in one of the words holds."""
    if evaluates_a_word(arguments) or assigns_with_printf(name, arguments):
        return True
    if name in TEST_COMMANDS:
        return "-v" in arguments
    return name in EXPORT_COMMANDS and any(map(EVALUATING_DECLARE_OPTION.fullmatch, arguments))


def exports_all_variables(option):
    """True for an option of `set` or `setopt` that exports every variable set after it."""
    # zsh ignores case and underscores in an option's name.
    name = option.replace("_", "").lower()
    return name == "allexport" or EXPORT_ALL_FLAG.fullmatch(option) is not None


def command_words(words):
    """Returns `words` from the program or shell word on, and the assignments before it."""
    assignments = []
    for index, word in enumerate(words):
        if SHELL_ASSIGNMENT.fullmatch(word):
            assignments.append(word)
        elif word not in RESERVED_WORDS:
            return words[index:], assignments
    return [], assignments


def own_text(word):
    """Returns `word` without the substitutions in it."""
    return getattr(word, "literal_text", word)


def literal_value(word):
    """Returns the value of the assignment `word`, without the substitutions in it."""
    assignment = SHELL_ASSIGNMENT.fullmatch(own_text(word))
    return "" if assignment is None else assignment.group(2)


def process_inputs(command):
    """Returns the scripts `command` reads its input from through `< <(...)`."""
    return [
        target[2:-1]
        for operator, target in command.redirects
        if operator == "<" and target.startswith("<(")
    ]


class GitTextVariables:
    """The variables of one call's scripts that can hold git text."""

    def __init__(self):
        self.names = set()
        # Substitution text -> what `substitution_sources` returned for it.
        self.substitutions = {}

    def may_run(self, name, arguments, input_texts):
        """True when the program could run a git command a variable or substitution holds."""
        if takes_only_data(name, arguments):
            return False
        if evaluates_its_words(name, arguments):
            return any(map(has_dynamic_part, (*arguments, *input_texts)))
        if name in BUILTINS_THAT_RUN_NO_WORD | TEST_COMMANDS | EXPORT_COMMANDS:
            return False
        return any(self.holds_git_text(word) for word in (*arguments, *input_texts))

    def reaches_the_environment(self, name, arguments, assignments):
        """True when git text the script set is passed on in the environment: by the
        `assignments` before the program `name`, or by exporting a variable that holds it."""
        if not takes_only_data(name, arguments) and any(
            GIT_WORD_IN_TEXT.search(literal_value(word)) or self.holds_git_text(word)
            for word in assignments
        ):
            return True
        if name in ("set", "setopt"):
            return bool(self.names) and any(map(exports_all_variables, arguments))
        exports = name == "export" or (
            name in EXPORT_COMMANDS
            and any(map(EXPORTING_DECLARE_OPTION.fullmatch, arguments))
        )
        return exports and any(
            word.partition("=")[0].removesuffix("+") in self.names for word in arguments
        )

    def holds_git_text(self, word):
        """True when an expansion in `word` can give git text."""
        gives_it, sources = self.word_sources(word)
        return gives_it or self.takes_from_a_holder(sources)

    def takes_from_a_holder(self, sources):
        # `!` is `${!name}`, which can be any variable.
        return bool(self.names) and ("!" in sources or not self.names.isdisjoint(sources))

    def word_sources(self, word):
        """Returns whether a substitution in `word` can print git text by itself, and the
        variables the word can take such text from."""
        gives_it, sources = False, set(getattr(word, "variables", ()))
        for text in getattr(word, "substitutions", ()):
            if text not in self.substitutions:
                self.substitutions[text] = self.substitution_sources(text)
            prints_it, from_variables = self.substitutions[text]
            gives_it = gives_it or prints_it
            sources |= from_variables
        return gives_it, sources

    def substitution_sources(self, text):
        """`word_sources` for the substitution of the script `text`: what git and gh print is no
        command, so only the words and input of the other programs count."""
        words = []
        for command in autonomy_shell_words.split_shell_commands(text):
            program, _assignments = command_words(command.words)
            name = program_name(program[0]).split("-")[0] if program else ""
            if name not in CLASSIFIED_PROGRAM_NAMES:
                words.extend((*program, *command.input_texts))
        gives_it = any(GIT_WORD_IN_TEXT.search(own_text(word)) for word in words)
        sources = frozenset(name for word in words for name in getattr(word, "variables", ()))
        return gives_it, sources

    def read_script(self, commands):
        """Notes the variables that the `commands` of a script give git text."""
        holders, taken_by = [], {}
        for target, gives_it, sources in self.assignments(commands):
            if gives_it or self.takes_from_a_holder(sources):
                holders.append(target)
            for source in sources:
                taken_by.setdefault(source, []).append(target)
        # Each name is followed once, so a long chain takes linear time.
        while holders:
            name = holders.pop()
            if name not in self.names:
                self.names.add(name)
                holders.extend(taken_by.get(name, ()))
                holders.extend(taken_by.pop("!", ()))

    def assignment(self, target, word, literal):
        """Returns (target, whether `word` itself gives git text, the variables it takes from),
        where `literal` is the word's own text of the value."""
        prints_it, sources = self.word_sources(word)
        return target, prints_it or bool(GIT_WORD_IN_TEXT.search(literal)), sources

    def assignments(self, commands):
        """Yields `assignment` for each value the `commands` give a variable."""
        for command in commands:
            words, assignments = command_words(command.words)
            program, arguments = (words[0], words[1:]) if words else ("", [])
            if program in EXPORT_COMMANDS:
                assignments += [word for word in arguments if SHELL_ASSIGNMENT.fullmatch(word)]
            for word in assignments:
                name = SHELL_ASSIGNMENT.fullmatch(word).group(1)
                yield self.assignment(name, word, literal_value(word))
            targets, values, printers = [], [], []
            if program in ("for", "select") and arguments[1:2] == ["in"]:
                targets, values = arguments[:1], arguments[2:]
            elif program == "read":
                targets = [word for word in arguments if not word.startswith("-")]
                values = command.input_texts
                printers = process_inputs(command)
                for target in targets:
                    yield target, False, frozenset((LOOP_INPUT,))
            elif program == "printf" and arguments[:1] == ["-v"]:
                targets, values = arguments[1:2], arguments[2:]
            elif command.words[:1] == ["done"]:
                targets, values = [LOOP_INPUT], command.input_texts
                printers = process_inputs(command)
            for target in targets:
                for value in values:
                    yield self.assignment(target, value, own_text(value))
                for script in printers:
                    yield (target, *self.substitution_sources(script))
