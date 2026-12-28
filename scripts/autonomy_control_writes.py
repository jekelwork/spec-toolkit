"""Works out the paths a write target names and whether writing them reaches a local control.

A write that reaches one is the class local-control. A target the hooks cannot work out, in a call
that names a control, asks, and so does writing many files into a working copy's root or the home
folder. autonomy_program_writes and autonomy_git_writes say what programs and git write.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy_shell_words, autonomy_controls, autonomy_harmless_calls and
autonomy_git_classes.
"""

import os
import re

import autonomy_controls
import autonomy_shell_words
from autonomy_controls import MAX_PATH_LENGTH
from autonomy_git_classes import UNCLASSIFIED_CLASS, local_control
from autonomy_harmless_calls import control_parts_of, leads_to_a_control, parts_name_a_control

# A word or script that names a control, for the targets that cannot be worked out.
CONTROL_NAME = re.compile(
    r"\.(?:git|claude|codex)(?![A-Za-z])|gitconfig|git[-_](?:common[-_])?dir|packed-refs"
    r"|reftable|lefthook-local|gh/config\.yml|hooks/autonomy\.json",
    re.IGNORECASE,
)
# The words that ask Git for the path of a control without naming it.
GIT_CONTROL_PATH_REQUEST = re.compile(r"--git-path|core\.hooksPath", re.IGNORECASE)
# The other file and folder names that lead to a control, as a whole part of a path: what stands
# beside a part that cannot be known.
CONTROL_SEGMENT = re.compile(
    r"(?:^|/)(?:config(?:\.worktree|\.toml|\.yml)?|HEAD|refs|packed-refs|hooks(?:\.json)?"
    r"|settings(?:\.local)?\.json|autonomy(?:\.json)?|gitdir|commondir|\.github)(?=/|$)",
    re.IGNORECASE,
)
# A substitution stays plain only when each command in it is one of these: what they print
# cannot be a control's path. Any other asks.
SAFE_SUBSTITUTION_PROGRAMS = frozenset(
    ("pwd", "uname", "hostname", "whoami", "id", "uuidgen", "basename")
)
# The only `mktemp` calls that take no part of the printed name from the caller.
SAFE_MKTEMP_ARGUMENTS = frozenset(((), ("-d",)))
# The `git describe` options that put no text of the caller's into what it prints.
PLAIN_DESCRIBE_OPTION = re.compile(r"--tags|--always|--long|--dirty|--abbrev=[0-9]+")
# The folder of the script itself, the only one `dirname` may be asked for.
SAFE_DIRNAME_ARGUMENTS = frozenset((("$0",), ("${BASH_SOURCE[0]}",)))
# A `date` format that prints no name: codes, digits, spaces and this punctuation.
PLAIN_DATE_FORMAT = re.compile(r"\+(?:%[A-Za-z]|[0-9 \-_:.T])*")
PWD_SUBSTITUTION = re.compile(r"\$\(\s*pwd\s*\)|`\s*pwd\s*`")
# The `git ls-files` options whose value is the next word.
LISTING_OPTIONS_WITH_VALUE = frozenset(
    ("-x", "-X", "--exclude", "--exclude-from", "--exclude-per-directory", "--with-tree",
     "--format")
)
SEARCH_PROGRAMS = frozenset(("grep", "egrep", "fgrep"))
# The options of `grep` and `git grep` that take the next word.
SEARCH_OPTIONS_WITH_VALUE = (
    "-e", "--regexp", "-f", "--file", "-m", "--max-count", "-A", "-B", "-C", "-d", "-D",
    "--include", "--exclude", "--exclude-dir", "--label", "--max-depth", "--threads",
)
# With one of these a search prints file names and none of their text.
NAMES_ONLY_FLAGS = frozenset(
    ("-l", "-L", "--files-with-matches", "--files-without-match", "--name-only")
)
SAFE_GIT_SUBSTITUTIONS = frozenset(
    (
        ("rev-parse", "--show-toplevel"),
        ("rev-parse", "--short", "HEAD"),
        ("rev-parse", "HEAD"),
        ("rev-parse", "--abbrev-ref", "HEAD"),
        ("branch", "--show-current"),
    )
)
# `$name`, `${name...`, `$1` or `$@`: a use of a variable, however its value is changed.
VARIABLE_USE = re.compile(r"\$\{?[#!]?([A-Za-z_]\w*|[0-9]+|[@*])")
# What `find -exec sh -c` and `xargs sh -c` fill in with names the hook cannot see.
POSITIONAL_PARAMETERS = frozenset((*"0123456789", "@", "*"))
# The words that can stand before the command of a line.
WORDS_BEFORE_A_COMMAND = frozenset(("while", "until", "if", "then", "do", "!", "{", "elif", "else"))
VARIABLE_READERS = frozenset(("read", "mapfile", "readarray"))
# The commands whose assignments, with no option, set variables as a statement of its own does.
ASSIGNING_COMMANDS = frozenset(("export", "declare", "local", "readonly"))
# What the shell splits an unquoted value at, or matches to file names.
BLANK_OR_GLOB = re.compile(r"[ \t\n*?\[]")
# The one substitution whose result the hook knows: the root of the worktree it runs in.
TOPLEVEL_SUBSTITUTION = re.compile(
    r"\$\(\s*git\s+rev-parse\s+--show-toplevel\s*\)|`\s*git\s+rev-parse\s+--show-toplevel\s*`"
)
# `apply_patch` also takes a header with leading space or in another case. The space is matched
# within the line: across lines, a long run of blank ones would take quadratic time.
PATCH_PATH = re.compile(
    r"^[^\S\n]*\*\*\* (?:Add File|Update File|Delete File|Move to):[^\S\n]*(.*)",
    re.MULTILINE | re.IGNORECASE,
)
# More globs, `find` names and pathspecs in one call than this are not matched: the call asks.
MAX_PATTERN_WORDS = 1_000
# Variables that move a settings folder: the hook's own environment has a value for them too.
FOLDER_VARIABLES = frozenset(
    ("HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME", "GH_CONFIG_DIR")
)
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_]\w*|[0-9]+|[@*])\}|([A-Za-z_]\w*|[0-9@*]))")
# `${1:-x}`, `${@:2}`, `${1#a}` or `${!1}`: a positional parameter changed in a way the hook
# does not follow.
CHANGED_POSITIONAL = re.compile(r"\$\{(?:!|(?:[0-9]+|[@*])(?![0-9}]))|\$\{?BASH_ARG[VC](?!\w)")
# The positional parameters that are bound one by one, at most.
MAX_POSITIONALS = 256
# Moves the positional parameters, so that any of them can then hold any of the words.
SHIFTING_COMMAND = re.compile(r"(?<![\w-])shift(?![\w-])")
ASSIGNMENT_WORD = re.compile(r"([A-Za-z_]\w*)(\+?)=(.*)", re.DOTALL)
IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
# Commands that set a variable they are given by its bare name.
NAME_SETTING_COMMANDS = frozenset(("read", "getopts", "unset", "mapfile", "readarray"))
USER_TILDE = re.compile(r"~[A-Za-z_][A-Za-z0-9_.-]*")
CURRENT_FOLDER_PREFIX = re.compile(r"^\$(?:PWD|\{PWD\})(?=/|$)")
# A variable's values and a word's readings past these are not followed: the call asks.
MAX_VALUES = 8
MAX_READINGS = 16


def user_home(name):
    """Returns the home folder of the user `name`, or None when there is no such user."""
    try:
        import pwd

        return pwd.getpwnam(name).pw_dir
    except (ImportError, KeyError, ValueError):
        return None


def has_substitution(word):
    """True when the shell puts what a command prints into the word."""
    return "$(" in word or "`" in word


def names_a_control(text):
    """True when `text` holds the name of a control file or folder."""
    return bool(CONTROL_NAME.search(text) or CONTROL_SEGMENT.search(text))


def outside_substitutions(word):
    """Returns `word` without the substitutions in it."""
    kept, depth, in_backticks = [], 0, False
    for index, letter in enumerate(word):
        if letter == "`":
            in_backticks = not in_backticks
        elif in_backticks:
            continue
        elif depth:
            depth += {"(": 1, ")": -1}.get(letter, 0)
        elif word.startswith("$(", index):
            continue
        elif letter == "(" and word[index - 1 : index] == "$":
            depth = 1
        else:
            kept.append(letter)
    return "".join(kept)


def specs_name_no_control(specs, controls):
    """True when the paths `specs` a listing is narrowed to are named, and hold no control."""
    for spec in specs:
        path = spec.removeprefix("./").rstrip("/")
        if (
            path in ("", ".")
            or path.startswith((":", "/", "~"))
            or any(part in path for part in ("..", "$", "`"))
            or names_a_control(path)
            or controls.could_list_a_control(path, lists_tracked_files=True)
        ):
            return False
    return bool(specs)


def lists_no_control(arguments, controls, directory):
    """True when `git ls-files`, run in `directory` with `arguments`, names what it lists, and
    no control is in it, nor a symbolic link."""
    specs, words, options_ended = [], iter(arguments), False
    for word in words:
        if options_ended or not word.startswith("-"):
            specs.append(word)
        elif word == "--":
            options_ended = True
        elif word in LISTING_OPTIONS_WITH_VALUE:
            next(words, "")
    if not specs_name_no_control(specs, controls):
        return False
    # `-o` and `-k` also list files Git does not track.
    untracked = any(
        word in ("--others", "--killed") or re.fullmatch(r"-[a-z]*[ok][a-z]*", word)
        for word in arguments
    )
    return directory is not None and not controls.lists_a_link(directory, specs, untracked)


def search_lists_no_control(arguments, controls, directory, is_git):
    """True when a `grep`, or with `is_git` a `git grep`, run in `directory` with `arguments`
    prints only file names, from paths it names that hold no control."""
    flags, _values, operands = split_options(arguments, SEARCH_OPTIONS_WITH_VALUE)
    if not flags & NAMES_ONLY_FLAGS:
        return False
    # The first operand is the pattern, unless an option gave it.
    has_pattern = flags & {"-e", "-f", "--regexp", "--file"}
    specs = operands if has_pattern else operands[1:]
    if not specs_name_no_control(specs, controls):
        return False
    # `git grep` reads the tracked files and follows no link, unless it is told to skip Git.
    if is_git and "--no-index" not in flags:
        return True
    # With these `grep` follows the links it finds, else only those it is named.
    walks = not is_git and bool(flags & {"-R", "-S", "--dereference-recursive"})
    return directory is not None and not any(
        controls.may_follow_a_link(directory, spec, walks) for spec in specs
    )


def prints_names_of_no_control(command, controls, directory):
    """True when the `command` words, run in `directory`, are a listing that can only print
    names of no control."""
    program = os.path.basename(command[0]) if command else ""
    if program in SEARCH_PROGRAMS:
        return search_lists_no_control(command[1:], controls, directory, False)
    if len(command) < 2 or program != "git":
        return False
    if command[1] == "ls-files":
        return lists_no_control(command[2:], controls, directory)
    return command[1] == "grep" and search_lists_no_control(
        command[2:], controls, directory, True
    )


def is_a_safe_command(words, controls=None, directory=None):
    """True for a command whose output can stand in a path without asking.

    A listing of file names is one only with the clone's `controls` to check it against.
    """
    command = [word for word in words if not ASSIGNMENT_WORD.fullmatch(word)]
    if not command:
        return False
    program, arguments = os.path.basename(command[0]), tuple(command[1:])
    if controls and prints_names_of_no_control(command, controls, directory):
        return True
    if program == "git":
        if arguments[:1] == ("describe",):
            return all(map(PLAIN_DESCRIBE_OPTION.fullmatch, arguments[1:]))
        return arguments in SAFE_GIT_SUBSTITUTIONS
    if program == "mktemp":
        return arguments in SAFE_MKTEMP_ARGUMENTS
    if program == "dirname":
        return arguments in SAFE_DIRNAME_ARGUMENTS
    if program == "date":
        formats = [PLAIN_DATE_FORMAT.fullmatch(argument) for argument in arguments]
        return len(formats) <= 1 and all(formats)
    return program in SAFE_SUBSTITUTION_PROGRAMS


def has_unlisted_substitution(word, controls=None, directory=None):
    """True when a substitution in `word` runs anything but the safe commands."""
    try:
        commands = autonomy_shell_words.split_shell_commands(word)
    except autonomy_shell_words.UnparsedShellText:
        return True
    inner = [command for command in commands if command.scope]
    if not inner:
        # Arithmetic runs no command.
        return "$((" not in word
    return not all(is_a_safe_command(command.words, controls, directory) for command in inner)


def substitution_asks(word, controls=None, directory=None):
    """True when the unknown part of `word` can put it on a control."""
    return (
        has_unlisted_substitution(word, controls, directory)
        or names_a_control(outside_substitutions(word))
        or bool(CONTROL_NAME.search(word))
    )


def tilde_as_variable(word, user_homes):
    """Returns `word` with its leading tilde written as what the shell reads it as, or None when
    that cannot be known, such as `~-` and `~2`. `user_homes` keeps the users looked up."""
    if not word.startswith("~"):
        return word
    head, slash, rest = word.partition("/")
    if head == "~":
        head = "${HOME}"
    elif head == "~+":
        head = "${PWD}"
    elif USER_TILDE.fullmatch(head):
        if head not in user_homes:
            user_homes[head] = user_home(head[1:])
        head = user_homes[head]
    else:
        head = None
    return None if head is None else head + slash + rest


def split_options(arguments, with_value):
    """Returns (flags, option -> values, operands) of a program's `arguments`."""
    flags, values, operands = set(), {}, []
    words = iter(arguments)
    for word in words:
        if word == "--":
            operands.extend(words)
        elif word.startswith("--"):
            name, has_equals, attached = word.partition("=")
            flags.add(name)
            if name in with_value:
                values.setdefault(name, []).append(attached if has_equals else next(words, ""))
        elif word.startswith("-") and len(word) > 1:
            for position, letter in enumerate(word[1:], start=2):
                flags.add(f"-{letter}")
                if f"-{letter}" in with_value:
                    value = word[position:] or next(words, "")
                    values.setdefault(f"-{letter}", []).append(value)
                    break
        else:
            operands.append(word)
    return flags, values, operands


def values_of(values, *options):
    """Returns the values that split_options read for any of `options`."""
    return [value for option in options for value in values.get(option, ())]


def words_set_gives(arguments):
    """Returns the words `set` with `arguments` makes the positional parameters."""
    words = iter(arguments)
    for word in words:
        if word == "--":
            return list(words)
        if not word.startswith(("-", "+")):
            return [word, *words]
        # `-o` and a bundle that ends in it take the option's name.
        if len(word) > 1 and word.endswith("o"):
            next(words, "")
    return []


def is_a_loop_head(words, index):
    """True when the `for` or `select` at `index` starts a loop over a named variable."""
    if len(words) < index + 2:
        return False
    after_name = words[index + 2 : index + 3]
    if after_name == ["in"]:
        return True
    # A `for` among a program's words is only text.
    return after_name in ([], ["do"]) and all(
        word in WORDS_BEFORE_A_COMMAND for word in words[:index]
    )


class ControlWrites:
    """Checks the writes of one tool call against the local controls of `project_root`."""

    # A tool's path is taken as it is written; a shell word can hold a substitution.
    reads_shell_words = False

    def __init__(self, project_root):
        self.project_folder = os.path.join(os.path.realpath(project_root), "")
        self.controls = autonomy_controls.LocalControls(project_root)
        self.pattern_words = 0
        # `~name` -> that user's home folder, or None.
        self.user_homes = {}
        # Variable the call's scripts set -> the literal values they give it.
        self.literal_values = {}
        # Variables they set to something that cannot be read.
        self.unread_variables = set()
        # Those of them that can hold any path, so a target or `cd` that uses one asks.
        self.tainted_variables = set()
        # Whether a script of the call moves the positional parameters.
        self.shifts = False
        # The folder of the script being read, None when it changes it.
        self.script_directory = None
        # The parts of a local control's name that any value given to a variable holds.
        self.value_parts = set()
        # Whether the whole text of the call names a local control.
        self.call_names_control = False
        # Variable -> the scopes where an earlier statement of this script gave it a fixed value.
        self.fixed_names = {}
        # Variables an earlier statement gave a value that is not fixed.
        self.unfixed_names = set()
        # The scope of the command being classified.
        self.call_scope = ()

    def begin_script(self):
        """Starts a script's own record of fixed values; end_script takes what this returns."""
        outer_record = self.fixed_names, self.unfixed_names, self.call_scope
        self.fixed_names, self.unfixed_names = {}, set()
        return outer_record

    def end_script(self, outer_record):
        """Goes back to the record of the script around the one that ends."""
        self.fixed_names, self.unfixed_names, self.call_scope = outer_record

    def note_fixed_values(self, command):
        """Notes what a `for` loop, or a statement that only assigns, sets for later commands."""
        # A command of a pipeline sets nothing for the commands after it.
        if command.reads_pipe:
            return
        words = [word for word in command.words if word not in WORDS_BEFORE_A_COMMAND]
        if words[:1] == ["for"] and words[2:3] == ["in"]:
            literal = not any("$" in item or "`" in item for item in words[3:])
            self.note_fixed_name(words[1], literal)
            return
        if words[:1] and words[0] in ASSIGNING_COMMANDS:
            words = words[1:]
        assignments = [ASSIGNMENT_WORD.fullmatch(word) for word in words]
        if all(assignments):
            for assignment in assignments:
                name, _adds, value = assignment.groups()
                # An empty value can be the start of an array.
                self.note_fixed_name(name, bool(value) and self.uses_only_fixed_names(value))

    def note_fixed_name(self, name, is_fixed):
        if is_fixed:
            self.fixed_names.setdefault(name, set()).add(self.call_scope)
        else:
            self.unfixed_names.add(name)

    def has_fixed_values(self, name):
        """True when an earlier statement that reaches this command set `name`, and nothing
        gives it a value that the hooks cannot read."""
        scopes = self.fixed_names.get(name, ())
        return (
            name not in self.unfixed_names
            and name not in self.tainted_variables
            and name not in self.unread_variables
            and any(self.call_scope[:depth] in scopes for depth in range(len(self.call_scope) + 1))
        )

    def uses_only_fixed_names(self, text):
        """True when each variable `text` uses plainly has fixed values. A changed form or a
        substitution is seen in what `text` expands to."""
        return all(self.has_fixed_values(use[1] or use[2]) for use in VARIABLE.finditer(text))

    def passes_only_fixed_values(self, word):
        """True when each variable in the argument `word` has fixed values, and no value can
        make the word an option or several words."""
        if not VARIABLE.search(word) or not self.uses_only_fixed_names(word):
            return False
        readings, unknown = self.expansions(word)
        splits = getattr(word, "splits", True)
        return not unknown and not any(
            "$" in reading
            or "`" in reading
            or "=" in reading
            or reading.startswith("-")
            or (splits and BLANK_OR_GLOB.search(reading))
            for reading in readings
        )

    def read_call_text(self, text):
        """Notes whether the text of the whole tool call names a local control or asks Git for
        the path of one."""
        self.call_names_control = bool(
            CONTROL_NAME.search(text) or GIT_CONTROL_PATH_REQUEST.search(text)
        )

    def names_a_control_path(self, arguments):
        """True when one of the `arguments` names a local control."""
        return any(map(CONTROL_NAME.search, arguments))

    def runs_beside_a_control(self, directory, codes):
        """True when code run in `directory` can reach a local control: the call names one
        anywhere, the folder is or leads to one, or the code and the values the call gives to
        variables hold the parts of one."""
        if self.call_names_control:
            return True
        if directory is not None and leads_to_a_control(self.controls, str(directory)):
            return True
        parts = set(self.value_parts)
        for code in codes:
            parts |= control_parts_of(code, CONTROL_NAME)
        return parts_name_a_control(parts)

    def read_script(self, commands, directory=None):
        """Notes what the `commands` of a script set, before any of them is checked: a loop can
        use a variable above the line that sets it. The script starts in `directory`."""
        moves = any(word in ("cd", "pushd", "popd") for command in commands
                    for word in command.words)
        self.script_directory = None if moves else directory
        self.shifts = self.shifts or any("shift" in command.words for command in commands)
        for command in commands:
            self.read_variables(command.words)

    def read_variables(self, words):
        # One loop and one `printf` per command: looking again for each word takes quadratic time.
        looks_for_a_loop, has_printf = True, "printf" in words
        for index, word in enumerate(words):
            assignment = ASSIGNMENT_WORD.fullmatch(word)
            if assignment:
                name, adds, value = assignment.groups()
                self.note_taint(name, value)
                if adds or getattr(word, "expands", False):
                    self.unread_variables.add(name)
                else:
                    self.note_value(name, value)
            elif looks_for_a_loop and word in ("for", "select") and is_a_loop_head(words, index):
                looks_for_a_loop = False
                # Without `in`, the loop takes the positional parameters.
                has_list = words[index + 2 : index + 3] == ["in"]
                for value in words[index + 3 :] if has_list else ["$@"]:
                    self.note_taint(words[index + 1], value)
                    if getattr(value, "expands", False):
                        self.unread_variables.add(words[index + 1])
                    else:
                        self.note_value(words[index + 1], value)
            elif word == "-v" and has_printf:
                self.unread_variables.update(words[index + 1 : index + 2])
                for value in words[index + 2 :]:
                    self.note_taint("".join(words[index + 1 : index + 2]), value)
                has_printf = False
        if not NAME_SETTING_COMMANDS.isdisjoint(words):
            self.unread_variables.update(filter(IDENTIFIER.fullmatch, words))
        program = next(
            (
                word
                for word in words
                if word not in WORDS_BEFORE_A_COMMAND and not ASSIGNMENT_WORD.fullmatch(word)
            ),
            "",
        )
        if program in VARIABLE_READERS:
            self.tainted_variables.update(filter(IDENTIFIER.fullmatch, words))
        if program == "set":
            given = words_set_gives(words[words.index(program) + 1 :])
            # An expansion outside quotes can be split into any words.
            if any(getattr(word, "splits", False) for word in given):
                self.tainted_variables.update(POSITIONAL_PARAMETERS)
            if given:
                # `set` leaves `$0` alone.
                self.bind_positional_parameters("", [None, *given], False)

    def bind_positional_parameters(self, code, words, are_unseen):
        """Gives the script `code` of a shell's `-c` the `words` after it as `$0`, `$1` and so
        on; with `are_unseen`, or too many to follow, they can also hold anything."""
        shifts = self.shifts or SHIFTING_COMMAND.search(code) is not None
        # After `shift`, spreading many words over every position would take too long.
        if are_unseen or len(words) > MAX_POSITIONALS or (shifts and len(words) > MAX_VALUES):
            self.tainted_variables.update(POSITIONAL_PARAMETERS)
            shifts = False
        words = words[:MAX_POSITIONALS]
        for position, word in enumerate(words):
            if word is None:
                continue
            names = [str(position)]
            if position:
                names += ["@", "*"]
                if shifts:
                    names += map(str, range(1, len(words)))
            for name in dict.fromkeys(names):
                self.note_taint(name, word)
                self.note_value(name, word)
                # A word past the values that are kept could be any of them.
                if len(self.literal_values[name]) >= MAX_VALUES and name in self.unread_variables:
                    self.tainted_variables.add(name)

    def note_taint(self, name, value):
        """Notes `name` as able to hold any path when `value` comes from an unlisted source,
        and which parts of a control's name the value holds."""
        self.value_parts |= control_parts_of(value, CONTROL_NAME)
        unlisted = has_substitution(value) and has_unlisted_substitution(
            value, self.controls, self.script_directory
        )
        if unlisted or self.uses_tainted_variable(value) or self.uses_changed_positional(value):
            self.tainted_variables.add(name)

    def uses_changed_positional(self, word):
        """True when `word` changes a positional parameter and the call gives any of them a
        word, or one that cannot be seen."""
        return CHANGED_POSITIONAL.search(word) is not None and any(
            name in known
            for known in (self.literal_values, self.unread_variables, self.tainted_variables)
            for name in POSITIONAL_PARAMETERS
        )

    def uses_tainted_variable(self, word):
        return any(
            match[1] in self.tainted_variables
            # Any position past `$9` can hold what `$@` can.
            or (match[1].isdigit() and len(match[1]) > 1 and "@" in self.tainted_variables)
            for match in VARIABLE_USE.finditer(word)
        )

    def note_value(self, name, value):
        readings, unknown = self.expansions(value)
        values = self.literal_values.setdefault(name, [])
        for reading in readings:
            unreadable = "$" in reading or "`" in reading or len(values) >= MAX_VALUES
            if unreadable:
                unknown = True
            elif reading not in values:
                values.append(reading)
        if unknown:
            self.unread_variables.add(name)

    def values_of_variable(self, name):
        """Returns what `name` can hold, and whether it can also hold something unknown."""
        values = list(self.literal_values.get(name, ()))
        if name not in FOLDER_VARIABLES:
            return values, False
        own = os.environ.get(name)
        if own and own not in values:
            values.append(own)
        return values, name in self.unread_variables or not values

    def expansions(self, word):
        """Returns the words `word` can become with the values the variables can have, and
        whether it can also become something unknown. A variable without a value stays."""
        if "$" not in word and not word.startswith("~"):
            return [word], False
        word = tilde_as_variable(word, self.user_homes)
        if word is None:
            return [], True
        readings, unknown, position = [""], False, 0
        for match in VARIABLE.finditer(word):
            values, can_be_unknown = self.values_of_variable(match[1] or match[2])
            unknown = unknown or can_be_unknown
            before = word[position : match.start()]
            position = match.end()
            readings = [
                reading + before + value
                for reading in readings
                for value in values or [match[0]]
                if len(reading) + len(before) + len(value) <= MAX_PATH_LENGTH
            ]
            if len(readings) > MAX_READINGS or not readings:
                return readings[:MAX_READINGS], True
        return [reading + word[position:] for reading in readings], unknown

    def within_pattern_limit(self, count):
        """Counts `count` pattern words; False once the call holds too many to match in time."""
        self.pattern_words += count
        return self.pattern_words <= MAX_PATTERN_WORDS

    def resolve(self, directory, word):
        """Returns the absolute path the expanded `word` names from `directory`, or None when
        unknown."""
        prefix = CURRENT_FOLDER_PREFIX.match(word)
        if prefix is not None and directory is not None:
            word = str(directory) + word[prefix.end() :]
        if "$" in word or "`" in word or (directory is None and not os.path.isabs(word)):
            return None
        path = os.path.join(directory or os.sep, word)
        # Resolving a longer one takes too long, and no file system would take it.
        return path if len(path) <= MAX_PATH_LENGTH else None

    def name_root(self, directory, word):
        """Returns the shell `word` with `$(pwd)` written out as `directory`, and
        `$(git rev-parse --show-toplevel)` when `directory` lies in a worktree of the clone."""
        if not (self.reads_shell_words and directory):
            return word
        word = PWD_SUBSTITUTION.sub(lambda _match: str(directory), word)
        if not TOPLEVEL_SUBSTITUTION.search(word):
            return word
        root = self.controls.worktree_of(directory)
        return word if root is None else TOPLEVEL_SUBSTITUTION.sub(lambda _match: root, word)

    def paths_of(self, directory, word):
        """Returns the absolute paths `word` can name, and whether it can name others."""
        readings, unknown = self.expansions(self.name_root(directory, word))
        paths = [self.resolve(directory, reading) for reading in readings]
        return [path for path in paths if path is not None], unknown or None in paths

    def write(self, directory, word, beside_control, many=False, creates=False):
        """Returns the classes of a write to `word`: of one path, of `many` files into it, or
        of one that only `creates` or touches it. `beside_control` says that the script the
        write stands in names a control."""
        if not word or len(word) > MAX_PATH_LENGTH:
            return set()
        if self.reads_shell_words and has_substitution(word):
            word = self.name_root(directory, word)
            if has_substitution(word):
                asks = substitution_asks(word, self.controls, directory)
                return {UNCLASSIFIED_CLASS} if asks else set()
        if "{}" in word:
            return self.write_replaced(directory, word, beside_control)
        readings, unknown = self.expansions(word)
        asks = unknown or (
            self.reads_shell_words
            and (self.uses_tainted_variable(word) or self.uses_changed_positional(word))
        )
        found = {UNCLASSIFIED_CLASS} if asks else set()
        names_control = beside_control or names_a_control(word)
        sets_unread = any((m[1] or m[2]) in self.unread_variables for m in VARIABLE.finditer(word))
        if sets_unread and names_control:
            found.add(UNCLASSIFIED_CLASS)
        for reading in readings:
            found |= self.write_reading(directory, reading, names_control, many, creates)
        return found

    def write_reading(self, directory, word, names_control, many, creates):
        path = self.resolve(directory, word)
        if path is None:
            # A relative target in a folder that cannot be known can be anything.
            in_unknown_folder = directory is None and not os.path.isabs(word)
            asks = in_unknown_folder or names_control or CONTROL_NAME.search(word)
            return {UNCLASSIFIED_CLASS} if asks else set()
        if autonomy_controls.GLOB_CHARACTERS.search(path) or autonomy_controls.BRACE_GROUP.search(
            path
        ):
            if not self.within_pattern_limit(1):
                return {UNCLASSIFIED_CLASS}
            if self.controls.reaches_pattern(path):
                return {local_control(f"the files that {self.describe_path(path)} matches")}
            return set()
        reaches = self.controls.holds if creates else self.controls.reaches
        if reaches(path):
            return {local_control(f"the file {self.describe_path(path)}")}
        if self.controls.asks_about(path) or (many and self.controls.is_a_top_folder(path)):
            return {UNCLASSIFIED_CLASS}
        return set()

    def describe_path(self, path):
        """Names `path` from the project folder when it is inside it, else in full."""
        return path.removeprefix(self.project_folder)

    def write_replaced(self, directory, word, beside_control):
        """Returns the classes of a target with a `{}` that `find` or `xargs` fills in with
        names the hook does not know: it asks when what stands before it can lead to a control."""
        prefix = word.partition("{}")[0]
        if not prefix:
            return {UNCLASSIFIED_CLASS} if beside_control else set()
        paths, unknown = self.paths_of(directory, prefix)
        if unknown and (beside_control or CONTROL_NAME.search(prefix)):
            return {UNCLASSIFIED_CLASS}
        for path in paths:
            if prefix.endswith("/"):
                leads = self.controls.reaches(path) or self.controls.is_a_top_folder(path)
            else:
                leads = self.controls.reaches(path) or self.controls.reaches(os.path.dirname(path))
            if leads:
                return {UNCLASSIFIED_CLASS}
        return set()

    def redirects(self, command, directory, beside_control):
        """Returns the classes of the files the redirections of `command` write."""
        found = set()
        for operator, target in command.redirects:
            duplicates = operator == ">&" and (target.isdigit() or target == "-")
            if ">" in operator and not duplicates:
                found |= self.write(directory, target, beside_control)
        return found

    def patch(self, directory, text):
        """Returns the classes of the files an `apply_patch` text writes."""
        found = set()
        for path in PATCH_PATH.findall(text):
            found |= self.write(directory, path.strip(), False)
        return found
