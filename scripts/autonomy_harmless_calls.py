"""Says which calls the autonomy hooks could not call safe are harmless (research R4, FR-028).

Such a call gets the class harmless, which asks in guarded and auto as unclassified does and
gives no decision in yolo; only autonomy_hooks.choose_decision reads the mode. The lists here
name what is harmless, so a command that nobody listed still asks.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and the modules listed before it there.
"""

import contextlib
import os
import re

HARMLESS_CLASS = "harmless"

# Interpreter -> the option whose next word is the code it runs. awk takes its program as a word.
CODE_OPTION_OF_INTERPRETER = {
    "python": re.compile(r"-[bBdEhiIOqsSuvx]*c"),
    "node": re.compile(r"-e|-p|-pe|--eval|--print"),
    "bun": re.compile(r"-e|-p|-pe|--eval|--print"),
    "deno": re.compile(r"eval"),
    "ruby": re.compile(r"-[acdlnpsvwy]*e"),
    "perl": re.compile(r"-[0-9acflnpsStTuUvwWX]*[eE]"),
    "php": re.compile(r"-r"),
}
# Interpreter -> the options that take no word and load nothing. Any other word before the code,
# or before the script on standard input, can be a script file or a module.
PLAIN_FLAG_OF_INTERPRETER = {
    "python": re.compile(r"-[bBdEhiIOqsSuvx]+|-[WX].+"),
    "node": re.compile(r"--no-warnings|--input-type=[a-z-]+"),
    "bun": re.compile(r"--no-warnings"),
    "deno": re.compile(r"--quiet|-q"),
    "ruby": re.compile(r"-[dlnpsvwy]+"),
    # `-i` edits files in place, with the suffix of a backup after it.
    "perl": re.compile(r"-[0-9flnpsStTuUvwWX]+|-[0-9flnpsStTuUvwWX]*i(?:[.~_][\w.~*-]*)?"),
    "php": re.compile(r"-n"),
}
AWK_NAMES = frozenset(("awk", "gawk", "mawk", "nawk"))
# The names of standard input that an interpreter takes as the script to read.
STANDARD_INPUT_SCRIPTS = frozenset(("-", "/dev/stdin", "/dev/fd/0"))
# Marks of code that can start another program, in any letter case.
STARTS_A_PROGRAM = re.compile(
    r"subprocess|popen|spawn|child_process|open2|open3|proc_open|passthru|shell_exec|pcntl_exec"
    r"|readpipe|pexpect|os\.system|Deno\.Command|Deno\.run|api\.github\.com|octokit|\bpty\b"
    r"|importlib|runpy|__import__|\b(?:system|eval|exec\w*)\s*\(",
    re.IGNORECASE,
)
# Perl and Ruby call these without a parenthesis; also the other ways to run a command.
RUNS_A_COMMAND_IN_PERL_RUBY_PHP = re.compile(
    r"\b(?:system|eval|exec\w*|qx)\b|`|%x|['\"]\|", re.IGNORECASE
)
OPEN_CALL = re.compile(r"\bopen\b", re.IGNORECASE)
STATEMENT_END = re.compile(r"[\n;]")
# A line that goes on, as an import list in brackets does. The bracket or comma stays in the code.
LINE_GOES_ON = re.compile(r"(?:(?<=[({,])|\\)[ \t\r]*\n\s*")
# What follows `import` and its like: the modules and members it names.
NAMES_AFTER_AN_IMPORT = r"([ \t('\"{},*\w./@:-]*)"
PYTHON_IMPORT = re.compile(
    r"(?:^|[\n;:])[ \t]*(?:import|from)\b" + NAMES_AFTER_AN_IMPORT, re.IGNORECASE
)
JAVASCRIPT_IMPORT = re.compile(
    r"\b(?:import\b|from(?=\s*['\"`])|require\s*\()" + NAMES_AFTER_AN_IMPORT, re.IGNORECASE
)
RUBY_IMPORT = re.compile(r"\brequire(?:_relative)?\b" + NAMES_AFTER_AN_IMPORT, re.IGNORECASE)
PERL_PHP_IMPORT = re.compile(
    r"(?:^|[\n;:{}])[ \t]*(?:use|require\w*)\b" + NAMES_AFTER_AN_IMPORT, re.IGNORECASE
)
# Interpreter -> how its code names what it loads. awk loads no module this way.
IMPORT_OF_INTERPRETER = {
    "python": PYTHON_IMPORT,
    "node": JAVASCRIPT_IMPORT,
    "deno": JAVASCRIPT_IMPORT,
    "bun": JAVASCRIPT_IMPORT,
    "ruby": RUBY_IMPORT,
    "perl": PERL_PHP_IMPORT,
    "php": PERL_PHP_IMPORT,
}
# A name that holds `git` or `gh`, or a module that runs commands.
GIT_OR_RUNNER_MODULE = re.compile(r"git|gh|\b(?:sh|plumbum|invoke|rake)\b", re.IGNORECASE)
# The parts of awk code that tell a pipe from a bar in a string, a regex or a condition. An open
# quote takes the rest of its line, so that no text is read twice.
AWK_TOKEN = re.compile(
    # A regex literal, where a value can start.
    r"(?:^|(?<=[(,~!{};&|\n]))[ \t]*/(?:\\.|[^/\\\n])*/"
    r'|"(?:\\.|[^"\\\n])*"?'
    r"|\|\||\|&|\|[ \t]*getline\b|\||\bprintf?\b|[;{}\n]"
)
GIT_OR_GH_WORD = re.compile(r"\b(?:git|gh)\b")
# A pipe into a group, a subshell or a compound command, whose commands all read it.
PIPE_INTO_A_GROUP = re.compile(r"(?<!\|)\|&?\s*(?:[({]|(?:if|while|until|for|case|select)\b)")
# With the shells and PowerShell, the programs that could run what a pipe gives them.
OTHER_PROGRAMS_THAT_RUN_INPUT = frozenset(("source", ".", "su", "xargs", "parallel", "ssh"))
# The shell words that can stand before a command's program.
SHELL_WORDS_BEFORE_A_PROGRAM = frozenset(
    ("!", "{", "if", "then", "else", "elif", "do", "while", "until", "coproc")
)
# The words of groups, loops, conditions and functions, which can span several statements.
COMPOUND_COMMAND_WORDS = frozenset(("{", "do", "then", "case", "function"))

# Git commands that only read, whatever their other words are.
READING_GIT_COMMANDS = frozenset(
    """annotate blame cat-file check-attr check-ignore cherry count-objects describe diff
    diff-files diff-index diff-tree for-each-ref grep log ls-files ls-tree merge-base name-rev
    range-diff rev-list rev-parse shortlog show show-branch show-ref status var
    whatchanged""".split()
)

# Options of `git branch` and `git tag` that make their operands names or patterns to list.
LISTING_FILTER_OPTIONS = frozenset(
    ("--list", "-l", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at")
)
LISTING_OPTIONS = LISTING_FILTER_OPTIONS | frozenset(
    ("--sort", "--format", "--column", "--color", "--ignore-case", "-i")
)
BRANCH_AND_TAG_LISTING_OPTIONS = {
    "branch": LISTING_OPTIONS | frozenset(("-a", "-r", "-v", "-vv", "--show-current")),
    "tag": LISTING_OPTIONS | frozenset(("-n",)),
}
# Without an `=`, git takes the next word as their value.
LISTING_OPTIONS_TAKING_A_WORD = frozenset(("--sort", "--format"))
# `git symbolic-ref` options that neither delete the ref nor take a word.
SYMBOLIC_REF_READING_OPTIONS = frozenset(("-q", "--quiet", "--short", "--recurse", "--no-recurse"))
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


def leads_to_a_control(controls, folder):
    """True when `folder` is a local control, lies inside one or is a folder that leads to one.
    A working copy's root and the home folder do not count.

    `controls` is the call's autonomy_controls.LocalControls.
    """
    return controls.reaches(folder) and not controls.is_a_top_folder(folder)


def git_mention_is_harmless(writes, invocation, name, arguments, directory, git_mention):
    """True when the command that the hooks ask about only because it mentions git or gh is
    harmless: a `cd` or `pushd`, or an interpreter's code that only holds the mention as text,
    with no local control named or led to.

    `writes` is the call's autonomy_control_writes.ControlWrites, `invocation` the command as
    autonomy_invocations.CommandInvocation holds it, `directory` the folder it runs in and
    `git_mention` the pattern that finds git or gh in text.
    """
    if name in ("cd", "pushd"):
        folder = invocation.directory_after
        if folder is None:
            return not writes.names_a_control_path(arguments)
        return not leads_to_a_control(writes.controls, folder)
    interpreter = name.rstrip("0123456789.")
    codes = code_that_only_mentions_git(interpreter, arguments, invocation, git_mention)
    return codes is not None and not writes.runs_beside_a_control(directory, codes)


def control_parts_of(text, control_name):
    """Returns the parts of a local control's name that `text` holds."""
    lowered = text.lower()
    parts = {part for part in (".github", "hooks", ".config") if part in lowered}
    if GIT_OR_GH_WORD.search(lowered):
        parts.add("git or gh")
    if control_name.search(text):
        parts.add("control")
    return parts


def parts_name_a_control(parts):
    """True when the parts that control_parts_of found name a local control together."""
    return (
        "control" in parts
        or {".github", "hooks"} <= parts
        or {".config", "git or gh"} <= parts
    )


def code_it_runs(interpreter, arguments, input_texts):
    """Returns (the code an interpreter runs as its own, the words that hold it), or None when it
    runs a script file, a module or something the hooks cannot tell."""
    if interpreter in AWK_NAMES:
        return awk_program_it_runs(arguments)
    code_option = CODE_OPTION_OF_INTERPRETER.get(interpreter)
    if code_option is None:
        return None
    codes, holders = [], []
    words = iter(arguments)
    for word in words:
        if code_option.fullmatch(word):
            code = next(words, "")
            codes.append(code)
            holders.append(code)
            # Only Perl and Ruby add up the code of several options.
            if interpreter not in ("perl", "ruby"):
                break
        elif interpreter == "python" and word in ("-W", "-X"):
            next(words, "")
        elif interpreter in ("node", "bun") and word.startswith(("--eval=", "--print=")):
            codes.append(word.partition("=")[2])
            holders.append(word)
            break
        elif word in STANDARD_INPUT_SCRIPTS:
            break
        elif not PLAIN_FLAG_OF_INTERPRETER[interpreter].fullmatch(word):
            return (codes, holders) if codes else None
    if codes:
        return codes, holders
    return list(input_texts), list(input_texts)


def awk_program_it_runs(arguments):
    """code_it_runs for awk, whose program is its first word that is no option."""
    words = iter(arguments)
    for word in words:
        if word in ("-F", "-v"):
            next(words, "")
        elif not word.startswith(("-F", "-v")):
            # `-f`, `-e` and `-i` take the program, or part of it, from elsewhere.
            return None if word.startswith("-") else ([word], [word])
    return None


def can_start_a_program(interpreter, code):
    """True when the `code` of an interpreter holds a mark of starting another program."""
    # As written and with its lines joined: joining can put an import behind a comment.
    searched = f"{code}\n{LINE_GOES_ON.sub(' ', code)}"
    if STARTS_A_PROGRAM.search(searched):
        return True
    if interpreter in AWK_NAMES:
        return pipes_in_awk(searched)
    imports = IMPORT_OF_INTERPRETER[interpreter].finditer(searched)
    if any(GIT_OR_RUNNER_MODULE.search(imported[1]) for imported in imports):
        return True
    if interpreter in ("node", "deno", "bun"):
        return "$`" in code
    if interpreter in ("perl", "ruby", "php"):
        return bool(RUNS_A_COMMAND_IN_PERL_RUBY_PHP.search(searched)) or opens_a_pipe(searched)
    return False


def pipes_in_awk(code):
    """True when the awk `code` pipes: `|&`, `| getline` or a bar after `print` or `printf`."""
    printing = False
    for found in AWK_TOKEN.finditer(code):
        token = found[0]
        if token == "|&" or token.endswith("getline") or (token == "|" and printing):
            return True
        if token in ("print", "printf"):
            printing = True
        elif token in (";", "{", "}", "\n"):
            printing = False
    return False


def opens_a_pipe(code):
    """True when a statement of the `code` gives `open` a pipe."""
    for statement in STATEMENT_END.split(code):
        opened = OPEN_CALL.search(statement)
        if opened and "|" in statement[opened.end() :]:
            return True
    return False


def code_that_only_mentions_git(interpreter, arguments, invocation, git_mention):
    """Returns the code of an `interpreter` command that mentions git or gh only as text in it,
    or None when the mention could do something.

    `invocation` is the command as autonomy_invocations.CommandInvocation holds it, and
    `git_mention` the pattern that finds git or gh in text.
    """
    if invocation.output_may_run or invocation.has_unknown_arguments:
        return None
    input_texts = [*invocation.command.input_texts, *invocation.piped_texts]
    found = code_it_runs(interpreter, arguments, input_texts)
    if found is None:
        return None
    codes, holders = found
    held = set(map(id, holders))
    # A substitution's own commands are classified apart, except a heredoc's text in one.
    word_texts = (
        word if "<<" in word else getattr(word, "literal_text", word)
        for word in invocation.command.words
        if id(word) not in held
    )
    unheld_input_texts = (text for text in input_texts if id(text) not in held)
    if any(map(git_mention.search, (*word_texts, *unheld_input_texts))):
        return None
    if not codes or can_start_a_program(interpreter, "\n".join(codes)):
        return None
    return codes


def runs_what_it_reads(words, runners, wrappers):
    """True when a word of the command `words` is the name of one of `runners`. `.` is also a
    folder, so it counts only as the program, also behind `wrappers`."""
    before_the_program = True
    for word in words:
        variable, equals, _value = word.partition("=")
        if word in SHELL_WORDS_BEFORE_A_PROGRAM or (equals and variable.isidentifier()):
            continue
        name = os.path.basename(word)
        if name in runners and (name != "." or before_the_program):
            return True
        before_the_program = before_the_program and name in wrappers
    return False


def outputs_that_could_run(commands, text, shells, wrappers):
    """Returns, for each of the `commands` of the script `text`, whether what it prints can
    reach a program that could run it: a later one in its pipeline, or any with a process
    substitution in the script."""
    runners = shells | OTHER_PROGRAMS_THAT_RUN_INPUT
    if any(command.has_process_substitution for command in commands) and any(
        runs_what_it_reads(command.words, runners, wrappers) for command in commands
    ):
        return [True] * len(commands)
    # A compound command can hold several statements, so then all of them count as one.
    has_compound_command = any(
        command.defines_function or not COMPOUND_COMMAND_WORDS.isdisjoint(command.words)
        for command in commands
    )
    into_a_group = PIPE_INTO_A_GROUP.search(text) is not None
    could_run = [False] * len(commands)
    statements_with_a_later_runner = set()
    for index in reversed(range(len(commands))):
        command = commands[index]
        statement = 0 if has_compound_command else command.statement
        could_run[index] = statement in statements_with_a_later_runner
        if (command.reads_pipe or into_a_group) and runs_what_it_reads(
            command.words, runners, wrappers
        ):
            statements_with_a_later_runner.add(statement)
    return could_run


def renders_markdown(method, endpoint):
    """True when a `gh api` request only renders Markdown: a POST to one of the two Markdown
    paths, written as such or with one leading slash."""
    return method == "POST" and endpoint.removeprefix("/") in ("markdown", "markdown/raw")


def shortens_an_output_option(option):
    """True for `--output` or `--output-directory`, or a shortened option git takes for one."""
    return option.startswith("--ou") and "--output-directory".startswith(option)


def names_a_file_to_write(arguments):
    """True when an option of a `git` command names a file or folder to write."""
    before_paths = arguments[: arguments.index("--")] if "--" in arguments else arguments
    return any(shortens_an_output_option(word.partition("=")[0]) for word in before_paths)


def lists_branches_or_tags(subcommand, arguments):
    """True when `git branch` or `git tag` with these readable `arguments` only lists."""
    options, operands = set(), []
    words = iter(arguments)
    for word in words:
        if not word.startswith("-"):
            operands.append(word)
            continue
        option, has_equals, _value = word.partition("=")
        options.add(option)
        if option in LISTING_OPTIONS_TAKING_A_WORD and not has_equals:
            next(words, "")
    if not options <= BRANCH_AND_TAG_LISTING_OPTIONS[subcommand]:
        return False
    return not operands or bool(options & LISTING_FILTER_OPTIONS)


def reads_git_config(arguments):
    """True when `git config` with these readable `arguments` only reads."""
    if arguments[:1] in (["get"], ["list"]):
        return True
    # One key has a dot; `edit` and the other verbs have none.
    if len(arguments) == 1 and "." in arguments[0] and not arguments[0].startswith("-"):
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


def is_a_reading_form(subcommand, arguments):
    """True when `git <subcommand>` with these readable `arguments` is a form that only reads."""
    if subcommand in BRANCH_AND_TAG_LISTING_OPTIONS:
        return lists_branches_or_tags(subcommand, arguments)
    if subcommand == "remote":
        verbs = arguments[1:] if arguments[:1] == ["-v"] else arguments
        return not verbs or verbs[0] in ("show", "get-url")
    if subcommand == "stash":
        return arguments[:1] in (["list"], ["show"])
    if subcommand == "worktree":
        return arguments[:1] == ["list"]
    if subcommand == "reflog":
        return arguments[:1] in ([], ["show"])
    if subcommand == "symbolic-ref":
        options = {word for word in arguments if word.startswith("-")}
        one_name = sum(not word.startswith("-") for word in arguments) == 1
        return one_name and options <= SYMBOLIC_REF_READING_OPTIONS
    return subcommand == "config" and reads_git_config(arguments)


def is_readable_word(word):
    """True when the hooks know the word: no variable, substitution, glob or brace is in it."""
    return "$" not in word and "`" not in word and not getattr(word, "expands", False)


def only_reads(subcommand, arguments, has_unknown_arguments):
    """True when `git <subcommand> <arguments>` only reads and names no file to write.

    `has_unknown_arguments` says that words come from elsewhere, which the forms do not allow. An
    option that runs a command is not checked here (autonomy_git_classes.runs_option_values).
    """
    if names_a_file_to_write(arguments):
        return False
    if subcommand in READING_GIT_COMMANDS:
        return True
    readable = not has_unknown_arguments and all(map(is_readable_word, arguments))
    return readable and is_a_reading_form(subcommand, arguments)


@contextlib.contextmanager
def ask_unless_harmless(classifier, is_elsewhere):
    """Asks about an alias elsewhere unless what it stands for is classed harmless there.

    `classifier` is the shell classifier whose `classes` the block adds to.
    """
    outer_classes, classifier.classes = classifier.classes, set()
    yield
    if is_elsewhere and HARMLESS_CLASS not in classifier.classes:
        classifier.ask_as_unclassified()
    classifier.classes |= outer_classes
