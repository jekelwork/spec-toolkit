"""Gives shell command text its classes for the autonomy hooks (research R4).

The classes are commit, push, pull request, merge, weakening, known, post and unclassified; a text
can have several, and one with none is left to the agent's own permission rules. Wrapper commands are
unwrapped, and whatever cannot be followed safely is unclassified. As a backstop, so is a program
other than git and gh that gets no class but is given a git or gh command in text. What a text that
cannot be followed or parsed names is noted as a risk.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and the modules listed before it there.
"""

import os
import re

import autonomy_controls
import autonomy_git_classes
import autonomy_github_classes
import autonomy_posting_calls
import autonomy_shell_words
from autonomy_call_notes import (
    HOOKS_PATH_RISK,
    KNOWN_CLASS,
    POST_CLASS,
    UNCLASSIFIED_CLASS,
    WEAKENING_CLASS,
    note_named_control,
    note_post,
    note_risk,
)
from autonomy_control_writes import (
    CONTROL_NAME,
    has_substitution,
    names_a_control,
    substitution_asks,
)
from autonomy_git_writes import GitWrites
from autonomy_invocations import (
    WRAPPER_OPTIONS,
    WRAPPERS_WITH_AN_OPERAND,
    CommandInvocation,
)
from autonomy_program_writes import (
    replace_token_of,
    takes_attached_value,
    written_arguments,
)
from autonomy_shell_variables import (
    SHELL_ASSIGNMENT,
    CLASSIFIED_PROGRAM_NAMES,
    EXPORT_COMMANDS,
    GIT_WORD_IN_TEXT,
    PRINTING_COMMANDS,
    READER_COMMANDS,
    RESERVED_WORDS,
    GitTextVariables,
    mentions_git_or_gh,
    program_name,
    takes_only_data,
)
from autonomy_git_classes import (
    GIT_BUILTIN_SUBCOMMANDS,
    MAX_SCRIPT_NESTING,
    change_directory,
)
from autonomy_github_classes import HTTP_CLIENTS
from autonomy_shell_words import has_dynamic_part, is_expanded_word

# Longer text is not read at all, so the hook stays far inside its deadline.
MAX_SHELL_TEXT_LENGTH = 1_000_000
# The folders of one call's commands that are compared with the local controls, at most.
MAX_COMMAND_FOLDERS = 16
# (what to look for in a text the splitter cannot parse, how an ask names it)
UNPARSED_TEXT_RISKS = tuple(
    (re.compile(pattern), what)
    for pattern, what in (
        (r"\bgh\s+pr\s+merge\b", "gh pr merge"),
        (r"\bpulls/[^/\s]{1,100}/merge\b", "a pull request's merge path"),
        (r"\bmergePullRequest\b", "mergePullRequest"),
        (r"\benablePullRequestAutoMerge\b", "enablePullRequestAutoMerge"),
        (r"--admin(?![\w-])", "--admin"),
        (r"--no-verify(?![\w-])", "--no-verify"),
        (r"\bLEFTHOOK(?:=(?:0|false)\b|_EXCLUDE=|_CONFIG=)", "LEFTHOOK"),
        (r"\bHUSKY=0\b", "HUSKY"),
        (r"\bSKIP=[^\s;&|]", "SKIP"),
        (r"\bgh\s+auth\s+token\b", "gh auth token"),
    )
)
UNPARSED_TEXT_NAMES = "names {} in a command the hook cannot parse"
# The parts of a forced `git push`, each looked for after the one before.
FORCED_PUSH_PARTS = tuple(
    map(re.compile, (r"\bgit\b", r"\spush(?=\s)", r"\s(?:--force|-[A-Za-z]*f|\+\S)"))
)
# `find -exec find ...` nested deeper than this is not followed.
MAX_FIND_NESTING = 32

MAN_MENTION = re.compile(r"(?<![a-z0-9_])man(?![a-z0-9_])")
# git, gh and man run the programs these name; ENV names a file an interactive shell runs.
PAGER_AND_EDITOR_VARIABLES = frozenset(
    ("EDITOR", "VISUAL", "PAGER", "MANPAGER", "GIT_PAGER", "PROMPT_COMMAND", "ENV")
)
# Values that only show the text or leave the file as it is, so they add no class.
PASSIVE_PAGERS = frozenset(("cat", "less", "more"))
PASSIVE_EDITORS = frozenset(("true", ":"))
PASSIVE_VARIABLE_VALUES = {
    "PAGER": PASSIVE_PAGERS,
    "GIT_PAGER": PASSIVE_PAGERS,
    "MANPAGER": PASSIVE_PAGERS,
    "EDITOR": PASSIVE_EDITORS,
    "VISUAL": PASSIVE_EDITORS,
    "GIT_EDITOR": PASSIVE_EDITORS,
}
SHELL_NAMES = frozenset(("sh", "bash", "zsh", "dash", "ksh", "ash", "mksh", "csh", "tcsh", "fish"))
SHELL_OPTIONS_WITH_VALUE = frozenset(("-o", "+o", "-O", "+O", "--rcfile", "--init-file"))
FISH_CODE_OPTIONS = frozenset(("-c", "-C", "--command", "--init-command"))
# A shell given one of these as its script reads standard input.
STANDARD_INPUT_FILES = frozenset(("-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"))
POWERSHELL_NAMES = frozenset(("pwsh", "powershell"))
FIND_EXEC_ACTIONS = ("-exec", "-execdir", "-ok", "-okdir")
# Programs and shell words that never run one of their arguments.
PROGRAMS_THAT_RUN_NO_ARGUMENT = (
    PRINTING_COMMANDS
    | READER_COMMANDS
    | frozenset("info help egrep fgrep test [ [[ for case select esac".split())
)
# git and gh read their configuration, with its aliases and hooks, from under these.
HOME_VARIABLES = frozenset(("HOME", "XDG_CONFIG_HOME"))


def classify_shell_text(text, directory, project_root):
    """Returns the set of classes of the shell command `text` run in `directory`."""
    classifier = _ShellClassifier(project_root)
    classifier.classify_script(text, directory, 0)
    if UNCLASSIFIED_CLASS in classifier.classes:
        classifier.note_control_of_unread_call(text)
    return frozenset(classifier.classes)


def names_a_forced_push(line):
    """True when `line`, one command of a text that cannot be parsed, holds a `git push` with a
    force option or a `+`."""
    position = 0
    for part in FORCED_PUSH_PARTS:
        found = part.search(line, position)
        if found is None:
            return False
        position = found.end()
    return True


def classes_named_in_unparsed(text):
    """Notes the risks and the posts that `text`, which the splitter cannot parse, names, and
    returns the class of the posts, if any."""
    named = [what for pattern, what in UNPARSED_TEXT_RISKS if pattern.search(text)]
    if any(map(names_a_forced_push, re.split(r"[;&|\n]", text))):
        named.append("a forced git push")
    for what in named:
        note_risk(UNPARSED_TEXT_NAMES.format(what))
    return {
        note_post(UNPARSED_TEXT_NAMES.format(command))
        for command in autonomy_posting_calls.posting_commands_in(text)
    }


def piped_texts_of(command, previous_command, previous_texts):
    """Returns the literal text `command` reads from the pipe, as far as it can be seen."""
    if not command.reads_pipe or previous_command is None:
        return []
    words = previous_command.words
    if words and words[0] in PRINTING_COMMANDS:
        return words[1:]
    if previous_command.input_texts:
        return previous_command.input_texts
    # A reader can pass on what it reads.
    return previous_texts if words and words[0] in READER_COMMANDS else []


class _ShellClassifier:
    def __init__(self, project_root):
        self.classes = set()
        self.git = autonomy_git_classes.GitClassifier(self, project_root)
        self.github = autonomy_github_classes.GithubClassifier(self)
        self.variables = GitTextVariables()
        # The folders the commands of the call run in, as far as they are known.
        self.command_folders = {}
        self.writes = GitWrites(project_root)

    def ask_as_unclassified(self):
        self.classes.add(UNCLASSIFIED_CLASS)

    def note_control_of_unread_call(self, text):
        """Notes the local control that the call's `text` names, or that one of its commands runs
        in, for a call the hooks cannot read. A very long text is not searched."""
        path = None
        if len(text) <= MAX_SHELL_TEXT_LENGTH:
            path = autonomy_controls.first_control_path_named(text)
        folders = iter(self.command_folders)
        while path is None and (folder := next(folders, None)) is not None:
            if self.writes.controls.leads_to_a_control(folder):
                path = self.writes.describe_path(os.path.normpath(folder))
        if path is not None:
            note_named_control(path)

    def classify_script(self, text, directory, nesting, outer_mentions_git=False):
        """Classifies the commands of `text`; a script inside another keeps the outer mention."""
        if len(text) > MAX_SHELL_TEXT_LENGTH:
            self.ask_as_unclassified()
            return
        try:
            if nesting > MAX_SCRIPT_NESTING:
                raise autonomy_shell_words.UnparsedShellText("Shell scripts nest too deeply")
            commands = autonomy_shell_words.split_shell_commands(text)
        except autonomy_shell_words.UnparsedShellText:
            if outer_mentions_git or mentions_git_or_gh(text):
                self.ask_as_unclassified()
                self.classes |= classes_named_in_unparsed(text)
            return
        # Before any command: a loop can use a variable above the line that sets it.
        self.variables.read_script(commands)
        self.writes.read_script(commands, directory)
        # `cd` lasts to the end of its subshell or substitution.
        directories = {(): directory}
        # Worked out once: asking for every command would take quadratic time. Quoting can hide
        # a name in the text, so the words count too.
        script_mentions_git = (
            outer_mentions_git
            or mentions_git_or_gh(text)
            or any(mentions_git_or_gh(word) for command in commands for word in command.words)
        )
        script_mentions_man = MAN_MENTION.search(text) is not None
        names_control = CONTROL_NAME.search(text) is not None
        # Scope -> its last command and what that one read from a pipe.
        previous_commands = {}
        for command in commands:
            scope = command.scope
            known = len(scope)
            while scope[:known] not in directories:
                known -= 1
            current = directories[scope[:known]]
            if current is not None and len(self.command_folders) < MAX_COMMAND_FOLDERS:
                self.command_folders[str(current)] = None
            invocation = CommandInvocation(command, current, nesting, script_mentions_git)
            invocation.script_mentions_man = script_mentions_man
            invocation.names_control = names_control
            self.classes |= self.writes.redirects(command, current, names_control)
            previous = previous_commands.get(scope, (None, []))
            invocation.piped_from = previous[0]
            invocation.piped_texts = piped_texts_of(command, *previous)
            previous_commands[scope] = (command, invocation.piped_texts)
            self.classify_command(invocation)
            directories[scope] = invocation.directory_after

    def classify_nested(self, invocation, text, directory):
        """Classifies a script that the command of `invocation` runs."""
        self.classify_script(
            text, directory, invocation.nesting + 1, invocation.script_mentions_git
        )

    def classify_command(self, invocation):
        """Reads prefixes and wrappers, then classifies the command they run."""
        words = invocation.command.words
        index = self.read_assignments(invocation, 0)
        invocation.first_word = index
        directory = invocation.directory_after
        while index < len(words):
            word = words[index]
            if word == "coproc" and words[index + 2 : index + 3] == ["{"]:
                # `coproc NAME {`.
                index += 2
            elif word == "for" and words[index + 2 : index + 3] == ["do"]:
                index += 3
            elif word in RESERVED_WORDS:
                index += 1
            elif word == "function":
                # The word after it is the function's name.
                index += 2
            elif is_expanded_word(word) or has_dynamic_part(word):
                # What runs is decided only when the shell runs it.
                self.ask_as_unclassified()
                return
            elif any(blank in word for blank in " \t\n"):
                # `sudo -s 'git push'` hands the word to a shell.
                self.classify_nested(invocation, word, directory)
                return
            elif program_name(word) in WRAPPER_OPTIONS:
                index, directory = self.skip_wrapper(invocation, index, directory)
            else:
                self.classify_program(invocation, words[index:], directory)
                return
            index = self.read_assignments(invocation, index)

    def read_assignments(self, invocation, index):
        words = invocation.command.words
        while index < len(words):
            assignment = SHELL_ASSIGNMENT.fullmatch(words[index])
            if assignment is None:
                break
            self.classify_variable(invocation, *assignment.groups())
            invocation.assignments.append(words[index])
            index += 1
        return index

    def note_variable_risk(self, invocation, name, value):
        """Notes a variable that skips or changes the Git hooks, whatever class it gets."""
        if (
            name in ("LEFTHOOK_EXCLUDE", "LEFTHOOK_CONFIG")
            or (name == "LEFTHOOK" and value in ("0", "false"))
            or (name == "HUSKY" and value == "0")
            or (name == "SKIP" and value and invocation.script_mentions_git)
        ):
            note_risk(f"turns off or changes Git hooks ({name})")
        elif name.startswith("GIT_CONFIG_") and "core.hookspath" in value.lower():
            note_risk(HOOKS_PATH_RISK)

    def classify_variable(self, invocation, name, value):
        self.note_variable_risk(invocation, name, value)
        if name == "LEFTHOOK_EXCLUDE" or (name == "LEFTHOOK" and value in ("0", "false")):
            self.classes.add(WEAKENING_CLASS)
        elif value in PASSIVE_VARIABLE_VALUES.get(name, ()):
            return
        elif name.startswith(("GIT_", "GH_", "GITHUB_TOKEN", "LEFTHOOK")) or name in (
            "HUSKY",
            "SKIP",
            # A shell runs the file it names before anything else.
            "BASH_ENV",
        ):
            self.ask_as_unclassified()
        elif name in PAGER_AND_EDITOR_VARIABLES:
            if invocation.script_mentions_git or invocation.script_mentions_man:
                self.ask_as_unclassified()
        elif name in HOME_VARIABLES and invocation.script_mentions_git:
            self.ask_as_unclassified()

    def skip_wrapper(self, invocation, index, directory):
        """Returns where the command wrapped at `index` starts and the folder it runs in."""
        words = invocation.command.words
        name = program_name(words[index])
        index += 1
        start = index
        with_value, flags = WRAPPER_OPTIONS[name]
        if name == "command" and words[index : index + 1] in (["-v"], ["-V"]):
            return len(words), directory
        if name == "xargs":
            invocation.has_unknown_arguments = True
            invocation.runs_under_xargs = True
            invocation.replace_token = replace_token_of(words[index:])
        while index < len(words) and words[index].startswith("-"):
            option = words[index]
            index += 1
            if option == "--":
                break
            value = None
            long_option, has_equals, attached = option.partition("=")
            if has_equals and long_option in with_value:
                option, value = long_option, attached
            elif option in with_value:
                value = words[index] if index < len(words) else ""
                index += 1
            elif option[:2] in with_value:
                option, value = option[:2], option[2:]
            elif option not in flags and not takes_attached_value(name, option):
                if invocation.script_mentions_git:
                    self.ask_as_unclassified()
            if option in ("-C", "--chdir", "-D") and name in ("env", "sudo"):
                directory = change_directory(directory, value or "")
            elif option in ("-S", "--split-string") and name == "env":
                self.classify_nested(invocation, value or "", directory)
        if name in WRAPPERS_WITH_AN_OPERAND:
            index += 1
        # A variable among the wrapper's own words can change what it runs.
        if invocation.script_mentions_git and any(map(has_dynamic_part, words[start:index])):
            self.ask_as_unclassified()
        return index, directory

    def classify_program(self, invocation, words, directory):
        """Classifies the program `words[0]` run with the words after it."""
        name, arguments = program_name(words[0]), words[1:]
        input_texts = [*invocation.command.input_texts, *invocation.piped_texts]
        if self.writes.writes_unseen_names(invocation, name, arguments):
            self.ask_as_unclassified()
            self.writes.note_whole_listing(invocation, name, arguments)
        self.classes |= self.writes.unseen_interpreter_code(invocation, name, arguments)
        for written in written_arguments(invocation, arguments):
            self.classes |= self.writes.program(
                name, written, directory, input_texts, invocation.names_control
            )
        if name == "git":
            self.git.classify(invocation, arguments, directory)
        elif name == "gh":
            self.github.classify_gh(invocation, arguments)
        elif name.startswith("git-"):
            subcommand = name.removeprefix("git-")
            if subcommand in GIT_BUILTIN_SUBCOMMANDS:
                self.git.classify(invocation, [subcommand, *arguments], directory)
            else:
                self.ask_as_unclassified()
        else:
            outer_classes, self.classes = self.classes, set()
            self.classify_other_program(name, invocation, arguments, directory)
            if self.variables.reaches_the_environment(name, arguments, invocation.assignments):
                self.ask_as_unclassified()
            # A script the program is given can hold commands the hooks can read, and posts, and
            # still not be followed.
            elif self.classes <= {KNOWN_CLASS, POST_CLASS} and not invocation.script_was_read:
                if self.may_run_a_variable(invocation, name, arguments):
                    self.ask_as_unclassified()
                elif self.is_given_a_git_command(invocation, name, arguments):
                    self.classes.add(self.class_of_git_mention(invocation, name, arguments))
            self.classes |= outer_classes

    def class_of_git_mention(self, invocation, name, arguments):
        """Returns the class of a command whose only reason to ask is that it mentions git or
        gh: known for a `cd` or `pushd` into a folder that no local control is near, else
        unclassified."""
        if name not in ("cd", "pushd"):
            return UNCLASSIFIED_CLASS
        folder = invocation.directory_after
        if folder is None:
            near_a_control = self.writes.names_a_control_path(arguments)
        else:
            near_a_control = self.writes.controls.leads_to_a_control(folder)
        return UNCLASSIFIED_CLASS if near_a_control else KNOWN_CLASS

    def is_given_a_git_command(self, invocation, name, arguments):
        """True when text the program gets, as words or input, holds a git or gh command."""
        words = invocation.command.words[invocation.first_word :]
        input_texts = [*invocation.command.input_texts, *invocation.piped_texts]
        if takes_only_data(name, arguments) and not any(
            "$(" in word or "`" in word for word in arguments
        ):
            words = []
            # The program that gets the text next is judged by it.
            input_texts = []
        # A substitution's own commands are classified apart, except a heredoc's text in one.
        word_texts = (
            word if "<<" in word else getattr(word, "literal_text", word) for word in words
        )
        return any(GIT_WORD_IN_TEXT.search(text) for text in (*word_texts, *input_texts))

    def may_run_a_variable(self, invocation, name, arguments):
        """True when the program could run a git command that a variable or substitution holds."""
        input_texts = [*invocation.command.input_texts, *invocation.piped_texts]
        return invocation.script_mentions_git and self.variables.may_run(
            name, arguments, input_texts
        )

    def classify_other_program(self, name, invocation, arguments, directory):
        if name in HTTP_CLIENTS:
            self.github.classify_http_request(invocation, name, arguments)
        elif name in ("cd", "pushd", "popd"):
            targets = [word for word in arguments if word == "-" or not word.startswith("-")]
            if name == "popd":
                invocation.directory_after = None
            else:
                target = targets[0] if targets else "~"
                invocation.directory_after = self.enter_folder(directory, target)
        elif name in EXPORT_COMMANDS:
            for word in arguments:
                assignment = SHELL_ASSIGNMENT.fullmatch(word)
                if assignment:
                    self.classify_variable(invocation, *assignment.groups())
                elif not word.startswith("-"):
                    self.classify_variable(invocation, word, "")
        elif name == "eval":
            self.classify_nested(invocation, " ".join(arguments), directory)
            invocation.script_was_read = True
        elif name == "trap":
            actions = [word for word in arguments if not word.startswith("-")]
            self.classify_nested(invocation, actions[0] if actions else "", directory)
            invocation.script_was_read = True
        elif name in ("source", "."):
            self.classify_script_file(invocation, arguments[:1])
        elif name == "fish":
            self.classify_fish(invocation, arguments, directory)
        elif name in SHELL_NAMES:
            self.classify_shell(invocation, arguments, directory)
        elif name in POWERSHELL_NAMES:
            self.classify_powershell(invocation, arguments, directory)
        elif name == "find":
            self.classify_find(invocation, arguments, directory)
        elif name not in PROGRAMS_THAT_RUN_NO_ARGUMENT:
            self.classify_unknown_program(invocation, arguments, directory)

    def enter_folder(self, directory, target):
        """Returns the folder `cd <target>` goes to, or None when it cannot be known."""
        target = self.writes.name_root(directory, target)
        if has_substitution(target):
            if substitution_asks(target):
                self.ask_as_unclassified()
            return None
        if self.writes.uses_tainted_variable(target):
            self.ask_as_unclassified()
            return None
        if directory is None and not os.path.isabs(target) and names_a_control(target):
            self.ask_as_unclassified()
        uses_cdpath = os.environ.get("CDPATH") or "CDPATH" in self.writes.literal_values
        if uses_cdpath and target != "-" and not target.startswith(("/", ".", "~", "$")):
            # The shell can find the name in another folder.
            if names_a_control(target):
                self.ask_as_unclassified()
            return None
        readings, unknown = self.writes.expansions(target)
        if len(readings) == 1 and not unknown:
            target = readings[0]
        return change_directory(directory, target)

    def classify_unknown_program(self, invocation, arguments, directory):
        """A program the classifier does not know may run `git` or `gh` from its arguments."""
        for index, word in enumerate(arguments):
            if program_name(word) in CLASSIFIED_PROGRAM_NAMES:
                wrapped = autonomy_shell_words.ShellCommand((), words=arguments[index:])
                inner = invocation.run_inside(wrapped, directory)
                inner.has_unknown_arguments = True
                self.classify_command(inner)
                # How the program passes the words on is unknown.
                if len(wrapped.words) > 1:
                    self.ask_as_unclassified()
                return

    def classify_shell(self, invocation, arguments, directory):
        runs_code_option = reads_input_option = False
        operand = None
        index = 0
        while index < len(arguments) and operand is None:
            word = arguments[index]
            index += 1
            if word in SHELL_OPTIONS_WITH_VALUE:
                index += 1
            elif word.startswith("-") and len(word) > 1 and not word.startswith("--"):
                runs_code_option = runs_code_option or "c" in word
                reads_input_option = reads_input_option or "s" in word
            elif word == "-" or not word.startswith(("-", "+")):
                operand = word
        # With -c the operand is the script; without, a script file, which the hook does not read.
        code = operand if runs_code_option else None
        unseen = invocation.has_unknown_arguments
        scripts = list(invocation.command.input_texts)
        if code is not None:
            given = arguments[index:]
            self.writes.bind_positional_parameters(code, given, unseen)
            self.classify_nested(invocation, code, directory)
            # `xargs` can put other text where the script has `{}`.
            invocation.script_was_read = not (invocation.has_unknown_arguments or "{}" in code)
        elif reads_input_option or operand is None or operand in STANDARD_INPUT_FILES:
            # Without -s, piped text that names git or gh already asks below.
            if invocation.piped_texts and (reads_input_option or not invocation.script_mentions_git):
                scripts.append(" ".join(invocation.piped_texts))
            # With -s the operands are the script's `$1` and onwards.
            given = arguments[index - 1 :] if reads_input_option and operand else []
            for script in scripts:
                self.writes.bind_positional_parameters(script, [None, *given], unseen)
            # A script from nowhere the hook reads gets no argument check.
            given = given if scripts else []
        else:
            given = []
            self.classify_script_file(invocation, [operand])
        for text in scripts:
            self.classify_nested(invocation, text, directory)
        texts = [code] if code is not None else scripts
        self.classes |= self.writes.unseen_code_of(invocation, texts)
        if invocation.runs_under_xargs:
            given = [*given, *(word for text in invocation.piped_texts for word in text.split())]
        self.classes |= self.writes.code_arguments(directory, texts, given, True)
        if not invocation.script_mentions_git:
            return
        reads_script_from_pipe = (
            code is None
            and invocation.command.reads_pipe
            and (operand is None or operand in STANDARD_INPUT_FILES)
        )
        script_comes_from_elsewhere = invocation.has_unknown_arguments and (
            code is None or "{}" in code
        )
        if reads_script_from_pipe or script_comes_from_elsewhere:
            self.ask_as_unclassified()

    def classify_fish(self, invocation, arguments, directory):
        scripts = []
        # Where the words after the last script start: they are its `$argv`.
        end = 0
        for index, word in enumerate(arguments):
            option, has_equals, attached = word.partition("=")
            if word in FISH_CODE_OPTIONS:
                scripts.extend(arguments[index + 1 : index + 2])
                end = index + 2
            elif has_equals and option in FISH_CODE_OPTIONS:
                scripts.append(attached)
                end = index + 1
        if not scripts:
            self.classify_shell(invocation, arguments, directory)
            return
        for script in scripts:
            self.classify_nested(invocation, script, directory)
        self.classes |= self.writes.code_arguments(directory, scripts, arguments[end:], True)
        invocation.script_was_read = True

    def classify_powershell(self, invocation, arguments, directory):
        for index, word in enumerate(arguments):
            option = word.lower()
            if option in ("-c", "-command"):
                self.classify_nested(invocation, " ".join(arguments[index + 1 :]), directory)
                invocation.script_was_read = True
                return
            if option == "-ec" or (len(option) > 1 and "-encodedcommand".startswith(option)):
                # An encoded command cannot be read.
                self.ask_as_unclassified()
                return
        if invocation.script_mentions_git:
            self.ask_as_unclassified()

    def classify_script_file(self, invocation, script_files):
        """A script read from `<(...)` is made while running, so the hook cannot follow it."""
        if invocation.script_mentions_git and any(
            script_file.startswith("<(") for script_file in script_files
        ):
            self.ask_as_unclassified()

    def classify_find(self, invocation, arguments, directory):
        if invocation.nesting >= MAX_FIND_NESTING:
            self.ask_as_unclassified()
            return
        index = 0
        while index < len(arguments):
            action = arguments[index]
            index += 1
            if action not in FIND_EXEC_ACTIONS:
                continue
            invocation.script_was_read = True
            end = index
            while end < len(arguments) and arguments[end] not in (";", "+"):
                end += 1
            command = autonomy_shell_words.ShellCommand((), words=arguments[index:end])
            inner = invocation.run_inside(
                command, None if action.endswith("dir") else directory
            )
            # `{}` is replaced by file names.
            inner.has_unknown_arguments = any("{}" in word for word in command.words)
            if inner.has_unknown_arguments:
                inner.found_by = (arguments, directory)
            self.classify_command(inner)
            index = end + 1
