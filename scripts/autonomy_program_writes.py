"""Says what the programs of a shell command write, other than through redirections.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy_call_notes, autonomy_controls and autonomy_control_writes.
"""

import os
import re

import autonomy_controls
from autonomy_call_notes import LOCAL_CONTROL_CLASS, UNCLASSIFIED_CLASS, local_control
from autonomy_controls import CONTROL_PATH_IN_CODE, MAX_PATH_LENGTH
from autonomy_control_writes import (
    ASSIGNMENT_WORD,
    CONTROL_NAME,
    ControlWrites,
    has_substitution,
    names_a_control,
    note_many_files,
    prints_names_of_no_control,
    split_options,
    values_of,
)

CODE_THAT_WRITES = re.compile(
    r"write|truncate|unlink|remove|rmtree|rmdir|rmSync|rename|replace|copy|move|chmod|symlink"
    r"|appendFile|createWriteStream|cpSync|>{1,2}\s*['\"]|['\"]\s*>{1,2}"
    r"|\.open\(\s*['\"][rbt+]*[wax]"
    # The path before the mode can hold its own brackets.
    r"|open\([^\n]{0,200}?,\s*(?:mode\s*=\s*)?['\"][rbt+]*[wax+]"
)
# Programs that write, and words for writing that CODE_THAT_WRITES leaves out, in code that is
# given file names the hook cannot see.
WRITING_WORDS = re.compile(
    r"(?<![\w.-])(?:cp|mv|ln|link|install|rm|rmdir|unlink|shred|truncate|tee|mkdir|touch|chmod"
    r"|chown|chgrp|sed|gsed|dd|patch|rsync|tar|unzip|gzip|gunzip|bzip2|bunzip2|xz|unxz|zstd|lz4"
    r"|vi|vim|nvim|nano|emacs|eval|source|delete|system|exec|spawn|popen|subprocess"
    r"|git\s+(?:checkout|restore|rm|mv|apply|clean|reset|stash))(?![\w-])"
)
# Redirections that write no file.
HARMLESS_REDIRECTION = re.compile(r"[0-9&]?>{1,2}\s*(?:&[0-9-]|/dev/null(?![\w/.-]))")
AWK_NAMES = frozenset(("awk", "gawk", "mawk", "nawk"))
# The names of standard input that an interpreter takes as the script to read.
STANDARD_INPUT_SCRIPTS = frozenset(("-", "/dev/stdin", "/dev/fd/0"))
INTERPRETER_NAMES = AWK_NAMES | frozenset(("python", "node", "ruby", "perl", "php", "deno", "bun"))
XARGS_OPTIONS_WITH_VALUE = ("-a", "-d", "-E", "-I", "-J", "-L", "-n", "-P", "-R", "-S", "-s")
# The word after one of these is code; a short bundle such as `-Ic` or `-we` ends in one.
CODE_OPTION = re.compile(r"-[A-Za-z]*[ceE]|-[pr]|--eval|--print|eval")
AWK_OPTIONS_WITH_VALUE = (
    "-F", "-v", "-f", "-i", "--include", "-e", "--source", "--file", "--assign",
)
# Brace patterns are written out up to this many words in all.
MAX_BRACE_WORDS = 256
# `xargs -I` whose literal inputs would make more words than this counts them as unknown.
MAX_REPLACED_WORDS = 1_000
# Programs whose every operand is written, moved away or deleted.
REMOVING_PROGRAMS = frozenset(("rm", "rmdir", "unlink", "shred", "truncate", "tee"))
CREATING_PROGRAMS = frozenset(("mkdir", "touch"))
MODE_PROGRAMS = frozenset(("chmod", "chown", "chgrp"))
COPYING_PROGRAMS = frozenset(("cp", "mv", "ln", "link", "install"))
# The options with which `cp` makes a link to its source and no second file.
LINKING_COPY_OPTIONS = frozenset(("-s", "-l", "--symbolic-link", "--link"))
SYMBOLIC_LINK_OPTIONS = frozenset(("-s", "--symbolic", "--symbolic-link"))
TAR_PROGRAMS = frozenset(("tar", "gtar", "bsdtar"))
# They replace each file they are given by its packed or unpacked form.
COMPRESSING_PROGRAMS = frozenset(
    ("gzip", "gunzip", "bzip2", "bunzip2", "xz", "unxz", "zstd", "lz4")
)
# `sed` also under the name GNU sed has beside another one.
SED_PROGRAMS = ("sed", "gsed")
# The options with which a compressor leaves its files alone.
READING_COMPRESSOR_OPTIONS = frozenset(
    ("-c", "--stdout", "--to-stdout", "-l", "--list", "-t", "--test")
)
# Under `xargs` these write names from their input, whatever their options.
INPUT_WRITERS = COPYING_PROGRAMS | TAR_PROGRAMS | frozenset(("dd",))
# Stands for a word `xargs` adds, to ask targets() whether the program would write it.
UNSEEN_NAME = "<unseen>"
# The tests of `find` that pick files by their name or path.
FIND_NAME_TESTS = frozenset(
    ("-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex", "-iregex")
)
# The options with which `git ls-files` still lists every tracked file.
LS_FILES_OPTIONS_FOR_ALL = frozenset(("-z", "-c", "--cached", "--full-name"))
# The `awk -i` libraries gawk ships that write no file of the script's choosing.
HARMLESS_AWK_LIBRARIES = frozenset(
    """assert bits2str cliff_rand ctime getopt gettime join ord quicksort readable readfile
    rewind round strtonum walkarray""".split()
)
# The arguments of one code call that are each checked as writes, at most.
MAX_CODE_ARGUMENTS = 1_000
FIND_EXEC_ACTIONS = frozenset(("-exec", "-execdir", "-ok", "-okdir"))
# With one of these, `find` can print more than its name tests match, or other text.
FIND_WIDENING_WORDS = frozenset(
    ("!", "-not", "-o", "-or", ",", "-printf", "-fprintf", "-fprint", "-fprint0", "-ls", "-fls")
)
# The name tests of one `find` that are matched against the controls, at most.
MAX_FIND_TESTS = 8
# A symbolic mode that starts with a dash, such as `chmod -x`.
REMOVED_MODE = re.compile(r"-[rwxXst]+")
SED_IN_PLACE = re.compile(r"-[^-efl]*[iI]|--in-place")
# The `w` and `W` commands and the `w` flag of `s///`, with the file they name.
SED_WRITE = re.compile(r"(?:^|(?<=[;\n{}/0-9$ !gpIiMme]))[wW][ \t]*([^\s;}][^\n]*)")
# Program -> options that take the next word.
OPTIONS_WITH_VALUE = {
    "cp": ("-t", "--target-directory", "-S", "--suffix"),
    "mv": ("-t", "--target-directory", "-S", "--suffix"),
    "ln": ("-t", "--target-directory", "-S", "--suffix"),
    "link": (),
    "install": ("-t", "--target-directory", "-m", "--mode", "-o", "--owner", "-g", "--group"),
    "truncate": ("-s", "--size", "-r", "--reference"),
    "mkdir": ("-m", "--mode"),
    "touch": ("-t", "-d", "--date", "-r", "--reference"),
    "sed": ("-e", "--expression", "-f", "--file"),
    "perl": ("-e", "-E"),
    "ruby": ("-e",),
    "unzip": ("-d", "-x"),
    "patch": ("-d", "--directory", "-i", "--input", "-o", "--output", "-p"),
    "gzip": ("-S", "--suffix"),
    "gunzip": ("-S", "--suffix"),
    "xz": ("-S", "--suffix"),
    "unxz": ("-S", "--suffix"),
}
# Program -> (options that name a file it writes, options that name a folder it writes into).
OUTPUT_OPTIONS = {
    "sort": (("-o", "--output"), ()),
    "zstd": (("-o",), ()),
    "curl": (
        ("-o", "--output", "-D", "--dump-header", "-c", "--cookie-jar", "--trace",
         "--trace-ascii", "--stderr", "--etag-save", "--hsts", "--alt-svc", "--libcurl"),
        (),
    ),
    "wget": (
        ("-O", "--output-document", "-o", "--output-file", "-a", "--append-output",
         "--save-cookies", "--warc-file"),
        ("-P", "--directory-prefix"),
    ),
    "rsync": (("--log-file", "--write-batch", "--only-write-batch"), ("--backup-dir",)),
}
RSYNC_OTHER_OPTIONS_WITH_VALUE = ("-e", "--rsh", "--exclude", "--include")


def expand_braces(words):
    """Returns `words` with each `{a,b}` written out, for at most MAX_BRACE_WORDS new words."""
    expanded, pending, budget = [], list(reversed(words)), MAX_BRACE_WORDS
    while pending:
        word = pending.pop()
        group = autonomy_controls.BRACE_GROUP.search(word) if budget else None
        choices = word[group.start() + 1 : group.end() - 1].split(",") if group else []
        if not choices or len(choices) > budget or len(word) > MAX_PATH_LENGTH:
            expanded.append(word)
            continue
        budget -= len(choices)
        pending.extend(
            word[: group.start()] + choice + word[group.end() :] for choice in reversed(choices)
        )
    return expanded


def takes_attached_value(wrapper, option):
    """True for an option of `wrapper` whose value, if any, is written together with it."""
    if wrapper == "nice":
        return option[1:].isdigit()
    return wrapper == "xargs" and option.startswith(("-i", "--replace"))


def replace_token_of(arguments):
    """Returns what `xargs` replaces with each input, or None when it appends the input."""
    token = None
    words = iter(arguments)
    for word in words:
        if not word.startswith("-"):
            break
        if word[:2] in ("-I", "-J"):
            token = word[2:] or next(words, "")
        elif word in ("-i", "--replace"):
            token = "{}"
        elif word.startswith("--replace="):
            token = word.partition("=")[2] or "{}"
        elif word.startswith("-i"):
            token = word[2:]
        elif word in XARGS_OPTIONS_WITH_VALUE:
            next(words, "")
    return token or None


def find_cannot_list_a_control(arguments, controls, directory):
    """True when `find`, run in `directory` with `arguments`, prints only names that no control
    has, from folders below that one, and no symbolic link a writer could write through."""
    words = iter(arguments)
    starts, patterns, tests = [], [], []
    for word in words:
        if word in ("-name", "-iname", "-path", "-ipath"):
            patterns.append((next(words, ""), word.startswith("-i")))
            tests.append((word.endswith("path"), word.startswith("-i"), patterns[-1][0]))
        elif word in FIND_WIDENING_WORDS or word.startswith(("-exec", "-ok")):
            return False
        elif not word.startswith("-") and not patterns:
            starts.append(word)
    if any(
        start.startswith(("/", "~", "-"))
        or any(part in start for part in ("..", "$", "`"))
        or names_a_control(start)
        for start in starts
    ):
        return False
    # With -L every link is followed, with -H those named as start points.
    follows_all = "-L" in arguments or "-follow" in arguments
    if any(
        controls.may_follow_a_link(
            directory, start, True, follows_all or "-H" in arguments,
            () if follows_all else tuple(tests),
        )
        for start in starts or ["."]
    ):
        return False
    # Every test must match, so one that no control passes is enough.
    return any(
        "$" not in pattern
        and "`" not in pattern
        and not controls.could_list_a_control(
            pattern.casefold() if ignores_case else pattern, lists_tracked_files=False
        )
        for pattern, ignores_case in patterns[:MAX_FIND_TESTS]
    )


def find_start_folders(arguments):
    """Returns the folders that `find` with these `arguments` starts from, as they are written."""
    starts = []
    for word in arguments:
        if word.startswith("-") or word in ("(", "!"):
            break
        starts.append(word)
    return starts or ["."]


def folders_listed_whole(command):
    """Returns the folders below which the `command` words list every file, as they are written:
    those of a `find` or `git ls-files` that picks no files by name."""
    program, arguments = "".join(command[:1]), command[1:]
    if program == "find":
        picks_by_name = any(
            word in FIND_NAME_TESTS and previous not in ("!", "-not")
            for previous, word in zip(command, arguments)
        )
        return [] if picks_by_name else find_start_folders(arguments)
    lists_tracked_files = program == "git" and arguments[:1] == ["ls-files"]
    if lists_tracked_files and LS_FILES_OPTIONS_FOR_ALL.issuperset(arguments[1:]):
        return ["."]
    return []


def producer_lists_no_control(invocation, controls):
    """True when what feeds the pipe into the command can only print names of no control."""
    producer, directory = invocation.piped_from, invocation.directory_after
    if not (producer and invocation.command.reads_pipe and controls.worktree_of(directory or "")):
        return False
    # `xargs -a` reads a file, not the pipe.
    if any(word.startswith(("-a", "--arg-file")) for word in invocation.command.words):
        return False
    words = [word for word in producer.words if not ASSIGNMENT_WORD.fullmatch(word)]
    if words[:1] == ["find"]:
        return find_cannot_list_a_control(words[1:], controls, directory)
    return prints_names_of_no_control(words, controls, directory)


def interpreter_texts(interpreter, arguments, input_texts):
    """Returns the code an interpreter gets in its words and input."""
    texts = []
    for option, word in zip(["", *arguments], arguments):
        if CODE_OPTION.fullmatch(option):
            texts.append(word)
        elif word.startswith(("--eval=", "--print=")):
            texts.append(word.partition("=")[2])
    if interpreter in AWK_NAMES:
        _flags, values, operands = split_options(arguments, AWK_OPTIONS_WITH_VALUE)
        texts += [] if "-f" in values else operands[:1]
    return [*texts, *input_texts]


def code_could_write(text, redirects):
    """True when the `text` of a script or of code could write: a word for writing, a program
    that writes and, with `redirects`, a redirection to a file."""
    if CODE_THAT_WRITES.search(text) or WRITING_WORDS.search(text):
        return True
    return redirects and ">" in HARMLESS_REDIRECTION.sub("", text)


def words_naming_unseen_files(invocation, controls):
    """Returns the words that say which files the command is given unseen, from `xargs` or
    `find -exec`, or None when it gets none that could be a control."""
    if invocation.runs_under_xargs:
        texts = [*invocation.command.input_texts, *invocation.piped_texts]
        if texts and not any("$" in text or "`" in text for text in texts):
            return None
        if not texts and producer_lists_no_control(invocation, controls):
            return None
        return [*getattr(invocation.piped_from, "words", ()), *texts]
    if invocation.found_by is None:
        return None
    arguments, directory = invocation.found_by
    end = next(
        (index for index, word in enumerate(arguments) if word in FIND_EXEC_ACTIONS),
        len(arguments),
    )
    if controls.worktree_of(directory or "") and find_cannot_list_a_control(
        arguments[:end], controls, directory
    ):
        return None
    return arguments[:end]


def classes_of_unseen_names(texts, names, redirects):
    """Returns the classes of running `texts` on files that the words `names` choose."""
    if not any(code_could_write(text, redirects) for text in texts):
        return set()
    if any(map(names_a_control, names)):
        return {local_control("a local control among the files the command chooses")}
    return {UNCLASSIFIED_CLASS}


def written_arguments(invocation, arguments):
    """Returns the argument lists a program is run with, as far as they can be seen."""
    if not invocation.has_unknown_arguments:
        return [arguments]
    # `echo <file> | xargs rm` names the file in the text piped in.
    piped = [word for text in invocation.piped_texts for word in text.split()]
    token = invocation.replace_token
    if token is None:
        return [[*arguments, *piped]]
    if piped and len(piped) * len(arguments) <= MAX_REPLACED_WORDS:
        return [[word.replace(token, value) for word in arguments] for value in piped]
    return [[word.replace(token, "{}") for word in arguments]]


def is_git_lock_file(word):
    """True for a lock file Git leaves under `refs/`, which Git tells people to remove."""
    return word.endswith(".lock") and ".git/refs/" in word and ".." not in word


def commands_of_find(arguments):
    """Yields each command that `-exec` and its like run in the `find` with `arguments`."""
    index = 0
    while index < len(arguments):
        action = arguments[index]
        index += 1
        if action not in FIND_EXEC_ACTIONS:
            continue
        end = index
        while end < len(arguments) and arguments[end] not in (";", "+"):
            end += 1
        if end > index:
            yield arguments[index:end]
        index = end + 1


def words_after_code(interpreter, arguments, input_texts):
    """Returns the words an interpreter passes on to the code in its words or input."""
    if interpreter in AWK_NAMES:
        _flags, values, operands = split_options(arguments, AWK_OPTIONS_WITH_VALUE)
        has_program = values_of(values, "-f", "--file", "-e", "--source")
        words = operands if has_program else operands[1:]
        words = [*words, *values_of(values, "-v", "--assign")]
        # `name=value` sets a variable of the program.
        return [match[3] if (match := ASSIGNMENT_WORD.fullmatch(word)) else word
                for word in words]
    for index, word in enumerate(arguments):
        if CODE_OPTION.fullmatch(word):
            return arguments[index + 2 :]
        if word.startswith(("--eval=", "--print=")) or (
            input_texts and word in STANDARD_INPUT_SCRIPTS
        ):
            return arguments[index + 1 :]
    return []


class ProgramWrites(ControlWrites):
    """Adds what a shell command's programs write."""

    reads_shell_words = True

    def program(self, name, arguments, directory, input_texts, beside_control):
        """Returns the classes of what the program `name` writes."""
        name = "sed" if name in SED_PROGRAMS else name
        found = set()
        interpreter = name.rstrip("0123456789.")
        if interpreter in INTERPRETER_NAMES:
            found |= self.code(interpreter, arguments, input_texts)
            found |= self.code_arguments(
                directory,
                interpreter_texts(interpreter, arguments, input_texts),
                words_after_code(interpreter, arguments, input_texts),
                interpreter in AWK_NAMES,
            )
        if interpreter in AWK_NAMES:
            found |= self.awk_in_place(arguments, directory, beside_control)
        if name == "apply_patch":
            for text in (*arguments, *input_texts):
                found |= self.patch(directory, text)
        elif name == "find":
            found |= self.find(arguments, directory, beside_control)
        elif name in TAR_PROGRAMS:
            found |= self.tar(arguments, directory, beside_control)
        elif name in COPYING_PROGRAMS:
            found |= self.copy(name, arguments, directory, beside_control)
        else:
            if name == "sed":
                found |= self.sed_write_commands(arguments, directory, beside_control)
            for word, many, creates in self.targets(name, arguments):
                found |= self.write(directory, word, beside_control, many, creates)
        return found

    def writes_unseen_names(self, invocation, program, arguments):
        """True when `xargs` has `program` write names that another program prints."""
        if not (invocation.runs_under_xargs and self.writes_its_input(program, arguments)):
            return False
        texts = [*invocation.command.input_texts, *invocation.piped_texts]
        if not texts:
            return not producer_lists_no_control(invocation, self.controls)
        return any("$" in text or "`" in text for text in texts)

    def note_whole_listing(self, invocation, program, arguments):
        """Notes that `xargs` has `program` write every file of a working copy or the home folder,
        when a listing of them all is piped into it."""
        if invocation.piped_from is None or not invocation.command.reads_pipe:
            return
        token = invocation.replace_token
        run_with = [*arguments, "{}"]
        if token is not None:
            run_with = [word.replace(token, "{}") for word in arguments]
        # An archive only reads the files it is given.
        if program in TAR_PROGRAMS or not self.writes_the_match(program, run_with):
            return
        words = [
            word for word in invocation.piped_from.words if not ASSIGNMENT_WORD.fullmatch(word)
        ]
        for folder in folders_listed_whole(words):
            for path in self.paths_of(invocation.directory_after, folder)[0]:
                if self.controls.is_a_top_folder(path):
                    note_many_files(path)

    def unseen_code_of(self, invocation, scripts):
        """Returns the classes of shell `scripts` the command runs on files it cannot see."""
        names = words_naming_unseen_files(invocation, self.controls)
        return set() if names is None else classes_of_unseen_names(scripts, names, True)

    def unseen_interpreter_code(self, invocation, program, arguments):
        """Returns the classes of interpreter code the command runs on files it cannot see."""
        interpreter = program.rstrip("0123456789.")
        if interpreter not in INTERPRETER_NAMES:
            return set()
        names = words_naming_unseen_files(invocation, self.controls)
        if names is None:
            return set()
        texts = interpreter_texts(interpreter, arguments, invocation.command.input_texts)
        return classes_of_unseen_names(texts, names, interpreter in AWK_NAMES)

    def pager_code(self, command, arguments):
        """Returns the classes of the `command` that `git grep -O` runs on the files it finds,
        with the `arguments` of the `git grep`."""
        return classes_of_unseen_names([command], arguments, True)

    def code_arguments(self, directory, texts, words, redirects):
        """Returns the classes of the `words` passed to the code `texts`, each checked as a
        write when the code could write: it can reach them in too many ways to follow. A word
        with a variable is unclassified, whatever its values are."""
        if not words or not any(code_could_write(text, redirects) for text in texts):
            return set()
        words = expand_braces(words)
        found = {UNCLASSIFIED_CLASS} if len(words) > MAX_CODE_ARGUMENTS else set()
        for word in words[:MAX_CODE_ARGUMENTS]:
            # `find` and `xargs -I` put unseen names at `{}`, which have their own rule.
            if "{}" in word:
                continue
            found |= self.write(directory, word, False)
            if "$" in word or "`" in word:
                found.add(UNCLASSIFIED_CLASS)
        return found

    def find_changes_matches(self, arguments):
        """True when the `find` with these arguments deletes or changes what it finds."""
        return "-delete" in arguments or any(
            self.writes_the_match(os.path.basename(command[0]), command[1:])
            for command in commands_of_find(arguments)
        )

    def writes_the_match(self, program, arguments):
        """True when the `find -exec` command writes the names `find` puts at `{}`."""
        if not any("{}" in word for word in arguments):
            return False
        interpreter = program.rstrip("0123456789.")
        if interpreter in INTERPRETER_NAMES and any(
            code_could_write(text, interpreter in AWK_NAMES)
            for text in interpreter_texts(interpreter, arguments, [])
        ):
            return True
        words = [word.replace("{}", UNSEEN_NAME) for word in arguments]
        # `find` puts file names at `{}`, never options, so what only reads them is known.
        if program in COPYING_PROGRAMS:
            return self.copy_writes_a_match(program, words)
        if program == "dd":
            return any(word.startswith("of=") and UNSEEN_NAME in word for word in words)
        return self.writes_a_name(program, words)

    def writes_its_input(self, program, arguments):
        """True when `program` writes the words added after `arguments`."""
        # Two of them, because the first may be read as a script or a mode.
        return self.writes_a_name(program, [*arguments, UNSEEN_NAME, UNSEEN_NAME])

    def writes_a_name(self, program, arguments):
        """True when `program` writes the unseen names among `arguments`, as targets() and
        copy() read it."""
        if program in INPUT_WRITERS:
            return True
        if program.rstrip("0123456789.") in AWK_NAMES:
            _flags, values, _operands = split_options(arguments, AWK_OPTIONS_WITH_VALUE)
            return "inplace" in values_of(values, "-i", "--include")
        # These write what their input names inside, so no word of theirs shows it.
        if program in ("patch", "unzip"):
            return bool(self.targets(program, arguments))
        written = self.targets(program, arguments)
        return any(UNSEEN_NAME in word for word, _many, _creates in written)

    def copy_writes_a_match(self, program, arguments):
        """True when `cp`, `mv`, `ln`, `link` or `install` writes the matches among `arguments`:
        a copy only reads its sources, while a move or a link changes them too."""
        flags, values, operands = split_options(
            expand_braces(arguments), OPTIONS_WITH_VALUE[program]
        )
        makes_folders = program == "install" and flags & {"-d", "--directory"}
        if program in ("mv", "ln", "link") or flags & LINKING_COPY_OPTIONS or makes_folders:
            written = arguments
        else:
            folders = values_of(values, "-t", "--target-directory")
            written = folders[-1:] or operands[-1:]
        return any(UNSEEN_NAME in word for word in written)

    def targets(self, name, arguments):
        """Returns (word, many files, only creates) for each target of a program that needs no
        more than its own options read."""
        name = "sed" if name in SED_PROGRAMS else name
        files_options, folder_options = OUTPUT_OPTIONS.get(name, ((), ()))
        with_value = (*OPTIONS_WITH_VALUE.get(name, ()), *files_options, *folder_options)
        if name == "rsync":
            with_value += RSYNC_OTHER_OPTIONS_WITH_VALUE
        flags, values, operands = split_options(arguments, with_value)
        written = [(word, False, False) for word in values_of(values, *files_options)]
        written += [(word, True, False) for word in values_of(values, *folder_options)]
        if name in REMOVING_PROGRAMS:
            if name == "rm":
                operands = [word for word in operands if not is_git_lock_file(word)]
            # Deleting a whole working copy or home folder asks, as writing many files does.
            return [(word, True, False) for word in operands]
        if name in COMPRESSING_PROGRAMS:
            # For `lz4`, `-l` picks its old format.
            reading = READING_COMPRESSOR_OPTIONS - ({"-l"} if name == "lz4" else set())
            if flags & reading:
                return written
            # Unpacking writes the name without its suffix.
            names = [*operands, *(os.path.splitext(word)[0] for word in operands)]
            return written + [(word, False, False) for word in names]
        if name in CREATING_PROGRAMS:
            return [(word, False, True) for word in operands]
        if name in MODE_PROGRAMS:
            has_mode_flag = any(map(REMOVED_MODE.fullmatch, arguments))
            files = operands if has_mode_flag or "--reference" in flags else operands[1:]
            return [(word, "-R" in flags, False) for word in files]
        if name == "sed":
            if not any(map(SED_IN_PLACE.match, arguments)):
                return []
            files = operands if values else operands[1:]
            return [(word, False, False) for word in files]
        if name in ("perl", "ruby"):
            if not any(re.match(r"-[A-HJ-Za-hj-z0-9]*i", word) for word in arguments):
                return []
            files = operands if values else operands[1:]
            return [(word, False, False) for word in files]
        if name == "dd":
            return [(word[3:], False, False) for word in arguments if word.startswith("of=")]
        if name == "unzip":
            if flags & {"-l", "-t", "-p", "-v", "-Z"}:
                return []
            return [(word, True, False) for word in values.get("-d", ["."])]
        if name == "rsync":
            remote = len(operands) < 2 or ":" in operands[-1].split("/")[0]
            return written + ([] if remote else [(operands[-1], True, False)])
        if name == "patch":
            if "--dry-run" in flags:
                return []
            if operands:
                return [(operands[0], False, False)]
            return [(word, True, False) for word in values_of(values, "-d", "--directory") or ["."]]
        return written

    def sed_write_commands(self, arguments, directory, beside_control):
        """Returns the classes of the files the `w` commands of a `sed` script write."""
        _flags, values, operands = split_options(arguments, OPTIONS_WITH_VALUE["sed"])
        scripts = values_of(values, "-e", "--expression") or list(filter(None, operands))[:1]
        found = set()
        for script in scripts:
            targets = [match[1].strip() for match in SED_WRITE.finditer(script)]
            for target in targets:
                found |= self.write(directory, target, False)
            # What looks like a `w` can be part of a pattern, so a control named there asks.
            if targets and not found and CONTROL_NAME.search(script):
                found.add(UNCLASSIFIED_CLASS)
        return found

    def copy(self, name, arguments, directory, beside_control):
        """Returns the classes of `cp`, `mv`, `ln`, `link` and `install`: the effective target of
        a copy into a folder is the folder plus the source's file name."""
        # A brace pattern can name both the source and the destination.
        flags, values, operands = split_options(
            expand_braces(arguments), OPTIONS_WITH_VALUE[name]
        )
        found = set()
        if name == "install" and flags & {"-d", "--directory"}:
            for word in operands:
                found |= self.write(directory, word, beside_control, creates=True)
            return found
        folders = values_of(values, "-t", "--target-directory")
        sources = operands
        if folders:
            destination = folders[-1]
        elif len(operands) > 1:
            sources, destination = operands[:-1], operands[-1]
        elif name == "ln" and operands:
            destination = "."
        else:
            return found
        into_folder = bool(folders) or len(sources) > 1 or destination.endswith("/") or any(
            map(os.path.isdir, self.paths_of(directory, destination)[0])
        )
        recursive = name == "cp" and bool(flags & {"-r", "-R", "-a", "--recursive", "--archive"})
        links = name in ("ln", "link") or (name == "cp" and bool(flags & LINKING_COPY_OPTIONS))
        symbolic = links and bool(flags & SYMBOLIC_LINK_OPTIONS)
        for source in sources:
            base = os.path.basename(source.rstrip("/"))
            whole_content = source.endswith("/") or base in (".", "..")
            if recursive or whole_content:
                found |= self.write(directory, destination, beside_control, many=True)
            target = destination
            if into_folder and base not in (".", ".."):
                target = os.path.join(destination, base)
            if target != destination or not into_folder:
                found |= self.write(directory, target, beside_control)
            if name == "mv":
                found |= self.write(directory, source, beside_control, many=True)
            elif symbolic:
                found |= self.symbolic_link_source(directory, source, target, beside_control)
            elif links and LOCAL_CONTROL_CLASS in self.write(directory, source, beside_control):
                # Another name for a control is a way round the check of the next write.
                found.add(UNCLASSIFIED_CLASS)
        return found

    def symbolic_link_source(self, directory, source, link, beside_control):
        """Asks for a symbolic link that leads to a control: a later write through it would not
        be seen. A relative source is read from the link's own folder."""
        links = self.paths_of(directory, link)[0]
        folders = [os.path.dirname(path) for path in links] or [directory]
        readings, unknown = self.expansions(source)
        if unknown:
            return {UNCLASSIFIED_CLASS}
        for folder in folders:
            for reading in readings:
                from_here = reading.startswith(("$PWD", "${PWD}"))
                path = self.resolve(directory if from_here else folder, reading)
                if path is None:
                    if beside_control or CONTROL_NAME.search(reading):
                        return {UNCLASSIFIED_CLASS}
                elif self.controls.reaches(path) or self.controls.is_a_top_folder(path):
                    return {UNCLASSIFIED_CLASS}
        return set()

    def tar(self, arguments, directory, beside_control):
        """Returns the classes of the folder `tar` extracts into or the archive it writes."""
        letters, folders, archives = set(), [], []
        words = iter(enumerate(arguments))
        for index, word in words:
            name, has_equals, attached = word.partition("=")
            if word.startswith("--"):
                if name in ("--extract", "--get"):
                    letters.add("x")
                elif name == "--create":
                    letters.add("c")
                elif name in ("--directory", "--file"):
                    value = attached if has_equals else next(words, (0, ""))[1]
                    (folders if name == "--directory" else archives).append(value)
            elif word.startswith("-") or index == 0:
                bundle = word.removeprefix("-")
                for position, letter in enumerate(bundle, start=1):
                    letters.add(letter)
                    if letter not in "Cf":
                        continue
                    attached = bundle[position:] if word.startswith("-") else ""
                    value = attached or next(words, (0, ""))[1]
                    (folders if letter == "C" else archives).append(value)
                    if attached:
                        break
        found = set()
        if "x" in letters:
            for folder in folders or ["."]:
                found |= self.write(directory, folder, beside_control, many=True)
        elif letters & {"c", "r", "u"}:
            for archive in archives:
                found |= self.write(directory, archive, beside_control)
        return found

    def find(self, arguments, directory, beside_control):
        """Returns the classes of a `find` that deletes or changes what it finds."""
        if not self.find_changes_matches(arguments):
            return set()
        names = [
            pattern
            for option, pattern in zip(arguments, arguments[1:])
            if option in ("-name", "-iname")
        ]
        found = set()
        for start in find_start_folders(arguments):
            paths, unknown = self.paths_of(directory, start)
            # Each start matches every name again.
            if not self.within_pattern_limit(len(names)):
                found.add(UNCLASSIFIED_CLASS)
                break
            if unknown or has_substitution(start):
                found |= self.write(directory, start, beside_control)
            for path in paths:
                if self.controls.holds(path) or (
                    names and self.controls.holds_a_name(path, names)
                ):
                    found.add(local_control(f"the local controls under {start}"))
                elif not names:
                    found |= self.write(directory, start, beside_control, many=True)
                elif self.controls.walk_was_cut:
                    found.add(UNCLASSIFIED_CLASS)
        return found

    def awk_in_place(self, arguments, directory, beside_control):
        """Returns the classes of the files `awk -i inplace` rewrites."""
        _flags, values, operands = split_options(arguments, AWK_OPTIONS_WITH_VALUE)
        libraries = values_of(values, "-i", "--include")
        # Another name can stand for `inplace`, such as its file's path.
        found = {
            UNCLASSIFIED_CLASS
            for library in libraries
            if library != "inplace"
            and library.removesuffix(".awk") not in HARMLESS_AWK_LIBRARIES
        }
        if "inplace" not in libraries:
            return found
        # The first operand is the program, unless an option gave it.
        has_program = values_of(values, "-f", "--file", "-e", "--source")
        for file in operands if has_program else operands[1:]:
            found |= self.write(directory, file, beside_control)
        return found

    def code(self, interpreter, arguments, input_texts):
        """Returns the classes of interpreter code that names a control's path: local-control
        when it also writes, else it asks."""
        found = set()
        for text in interpreter_texts(interpreter, arguments, input_texts):
            if CONTROL_PATH_IN_CODE.search(text):
                if CODE_THAT_WRITES.search(text):
                    found.add(local_control("a local control that the code names"))
                else:
                    found.add(UNCLASSIFIED_CLASS)
        return found
