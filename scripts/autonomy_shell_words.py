"""Splits shell command text into the simple commands a shell would run, for the autonomy hooks.

One pass over the text with no backtracking: the time grows with the length of the text, because a
stalled hook can count as allow. It reads quoting, separators, subshells, redirections,
heredocs and command and process substitutions; it expands nothing, so a variable stays in its
word as written. Text it cannot follow raises UnparsedShellText.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it uses
only the standard library.
"""

import re
from dataclasses import dataclass, field

# `$name`.
PLAIN_PARAMETER = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
# The name after `${`, past a prefix such as `#`; `!` takes the name from another variable.
BRACED_PARAMETER = re.compile(r"([#!=~^]*)([A-Za-z_][A-Za-z0-9_]*)")
# Substitutions and heredocs nested deeper than this are not followed.
MAX_SHELL_NESTING = 20
WORD_BLANKS = " \t\r"
# Characters that end an unquoted word.
WORD_ENDS = WORD_BLANKS + "\n;&|()<>"
# A command can start after these, so `case` there opens a case statement.
WORDS_BEFORE_A_COMMAND = frozenset(("!", "{", "if", "then", "else", "elif", "do", "while", "until"))
# Unquoted, these make the shell replace a word with other words.
EXPANDING_CHARACTERS = "{*?["
# The `()` after a name, which defines a function.
EMPTY_PARENTHESES = re.compile(r"\([ \t]*\)")
# Words made of them that the shell leaves as they are.
LITERAL_BRACKET_WORDS = frozenset(("{", "}", "{}", "[", "[[", "]", "]]"))
# The escapes of a `$'...'` string that stand for one character.
DOLLAR_QUOTE_ESCAPES = {
    "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r", "t": "\t",
    "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?",
}
# Escape letter -> the number of hexadecimal digits it can take.
HEXADECIMAL_ESCAPE_LENGTHS = {"x": 2, "u": 4, "U": 8}


class UnparsedShellText(ValueError):
    """Shell text that ends inside a quote, substitution or heredoc, or nests too deeply."""


class ShellWord(str):
    """A word of a command: its text after quoting, and what the shell may still do to it."""

    def __new__(cls, text, expands, parts):
        word = super().__new__(cls, text)
        # True when an unquoted character makes the shell replace the word.
        word.expands = expands
        # True when a variable or substitution stands in the word outside quotes.
        word.splits = any(getattr(part, "unquoted", False) for part in parts)
        # The word without the substitutions in it, whose commands are read on their own.
        word.literal_text = "".join(
            part for part in parts if not isinstance(part, _SubstitutionText)
        )
        # The variables the shell expands in it, and the text of the commands it substitutes;
        # a `$` in single quotes is neither.
        word.variables = frozenset(
            name for part in parts for name in getattr(part, "variables", ())
        )
        word.substitutions = tuple(
            text for part in parts for text in getattr(part, "substitutions", ())
        )
        return word


class _ExpansionText(str):
    """An expansion kept in a word as written, with what it expands."""

    def __new__(cls, source, variables=(), substitutions=()):
        part = super().__new__(cls, source)
        part.variables = variables
        part.substitutions = substitutions
        return part


class _SubstitutionText(_ExpansionText):
    """The source of a substitution."""


@dataclass
class ShellCommand:
    """One simple command: its words, without redirections, and what it reads and writes."""

    # The subshells and substitutions around the command, outermost first.
    scope: tuple
    reads_pipe: bool = False
    words: list = field(default_factory=list)
    # The bodies of its heredocs and the words of its here-strings.
    input_texts: list = field(default_factory=list)
    # (operator, target) of each redirection, such as (">>", "x.log") or (">&", "1").
    redirects: list = field(default_factory=list)
    # Which statement of the script, counted outside subshells and substitutions, it is part of.
    statement: int = 0
    # True when a word or redirection of it is a `<(...)` or `>(...)` that the shell runs.
    has_process_substitution: bool = False
    # True for the name in `name()`, which defines a function.
    defines_function: bool = False


def has_dynamic_part(word):
    """True when the word holds a variable or a substitution."""
    return "$" in word or "`" in word


def is_expanded_word(word):
    """True when the shell replaces the word, as with a glob or braces."""
    return getattr(word, "expands", False)


def split_shell_commands(text):
    """Returns every ShellCommand in `text`, a substituted one before the command using it."""
    splitter = _ShellSplitter(text, [], (), 0)
    splitter.read_commands(closer=None)
    return splitter.commands


class _ShellSplitter:
    def __init__(self, text, commands, scope, nesting):
        if nesting > MAX_SHELL_NESTING:
            raise UnparsedShellText("Shell text nests too deeply")
        self.text = text
        self.position = 0
        self.commands = commands
        self.scope = scope
        self.nesting = nesting
        self.scope_count = 0
        # The number of the statement being read; only the splitter of the whole text counts.
        self.statement = 0

    def peek(self, offset=0):
        index = self.position + offset
        return self.text[index] if index < len(self.text) else ""

    def new_scope(self):
        self.scope_count += 1
        return (*self.scope, (self.position, self.scope_count))

    def read_commands(self, closer):
        """Reads commands until the end of the text, or past the `)` when `closer` is ")"."""
        outer_scope, subshell_scopes = self.scope, []
        command = ShellCommand(self.scope)
        word_parts, word_expands = None, False
        # `case` statements read whose `esac` has not come.
        open_cases = 0
        # What the next word is: "word", "here-string" or the operator of its redirection.
        next_word_role = "word"
        pending_heredocs = []

        def end_word():
            nonlocal word_parts, word_expands, next_word_role, open_cases
            if word_parts is None:
                return
            text = "".join(word_parts)
            if text in ("case", "esac") and all(
                word in WORDS_BEFORE_A_COMMAND for word in command.words
            ):
                open_cases += 1 if text == "case" else -1
            if next_word_role == "word":
                expands = word_expands and text not in LITERAL_BRACKET_WORDS
                command.words.append(ShellWord(text, expands, word_parts))
            elif next_word_role == "here-string":
                command.input_texts.append(ShellWord(text, False, word_parts))
            else:
                command.redirects.append((next_word_role, text))
            word_parts, word_expands, next_word_role = None, False, "word"

        def end_command(reads_pipe=False):
            nonlocal command
            end_word()
            awaits_heredoc = bool(pending_heredocs) and pending_heredocs[-1][3] is command
            if command.words or command.input_texts or command.redirects or awaits_heredoc:
                command.statement = self.statement
                self.commands.append(command)
            command = ShellCommand(self.scope, reads_pipe)

        while self.position < len(self.text):
            character = self.text[self.position]
            if character in WORD_BLANKS:
                end_word()
                self.position += 1
            elif character == "\n":
                # A line that ends in a pipe goes on.
                continues = command.reads_pipe and not command.words
                end_command(continues)
                self.position += 1
                for delimiter, strip_tabs, quoted, owner in pending_heredocs:
                    self.read_heredoc_body(delimiter, strip_tabs, quoted, owner)
                pending_heredocs.clear()
                if not continues:
                    self.end_statement()
            elif character == "#" and word_parts is None:
                newline = self.text.find("\n", self.position)
                self.position = len(self.text) if newline < 0 else newline
            elif character == "(" and self.peek(1) == "(" and word_parts is None:
                self.position += 2
                self.skip_arithmetic()
            elif character == "(":
                # `f()` and `a=(` are read; anything else is a glob qualifier of zsh, which can
                # hold code.
                if word_parts is not None and self.peek(1) != ")":
                    if not "".join(word_parts).endswith("="):
                        raise UnparsedShellText("Shell word is followed by a parenthesis")
                if EMPTY_PARENTHESES.match(self.text, self.position):
                    command.defines_function = True
                end_command()
                self.position += 1
                # A scope holds all the ones around it, so the depth is limited.
                if len(subshell_scopes) >= MAX_SHELL_NESTING:
                    raise UnparsedShellText("Shell text nests too deeply")
                subshell_scopes.append(self.scope)
                self.scope = self.new_scope()
                command = ShellCommand(self.scope)
            elif character == ")":
                if not subshell_scopes and closer != ")":
                    # A `case` pattern such as `*)`: its words are no command to expand.
                    end_word()
                    command.words[:] = [str(word) for word in command.words]
                end_command()
                self.position += 1
                if subshell_scopes:
                    self.scope = subshell_scopes.pop()
                    command = ShellCommand(self.scope)
                elif closer == ")":
                    if open_cases > 0:
                        # A pattern's `)`, which the substitution does not end at.
                        raise UnparsedShellText("Shell case is inside a substitution")
                    if pending_heredocs:
                        raise UnparsedShellText("Shell heredoc has no body")
                    self.scope = outer_scope
                    return
            elif character in "<>" and self.peek(1) == "(":
                word_parts = [] if word_parts is None else word_parts
                start = self.position
                self.position += 2
                self.read_substitution()
                word_parts.append(_SubstitutionText(self.text[start : self.position]))
                command.has_process_substitution = True
            elif character in "<>" or (character == "&" and self.peek(1) == ">"):
                if word_parts is not None and "".join(word_parts).isdigit():
                    word_parts = None
                end_word()
                if self.text.startswith("<<<", self.position):
                    self.position += 3
                    next_word_role = "here-string"
                elif self.text.startswith("<<", self.position):
                    pending_heredocs.append((*self.read_heredoc_start(), command))
                else:
                    start = self.position
                    self.position += 1
                    while self.peek() and self.peek() in "<>&|":
                        self.position += 1
                    next_word_role = self.text[start : self.position]
            elif character in ";&|":
                is_pipe = character == "|" and self.peek(1) != "|"
                end_command(is_pipe)
                if not is_pipe:
                    self.end_statement()
                self.position += 2 if self.peek(1) in ("&", "|", ";") else 1
            else:
                # zsh reads a leading `=name` as the path of that program.
                if word_parts is None and character == "=":
                    word_expands = True
                word_parts = [] if word_parts is None else word_parts
                word_expands = self.read_word_part(word_parts) or word_expands
        if closer or subshell_scopes or pending_heredocs:
            raise UnparsedShellText("Shell text ends inside a substitution or a heredoc")
        end_command()

    def end_statement(self):
        """Counts the statement that ends; one inside a subshell or substitution does not."""
        if not self.scope:
            self.statement += 1

    def read_word_part(self, word_parts):
        """Appends the next unquoted character, escape, quoted string or expansion.

        Returns True for an unquoted character that makes the shell replace the word.
        """
        character = self.text[self.position]
        if character == "\\":
            escaped = self.peek(1)
            self.position += 2
            if escaped != "\n":
                word_parts.append(escaped)
        elif character == "'":
            end = self.text.find("'", self.position + 1)
            if end < 0:
                raise UnparsedShellText("Shell quote is not closed")
            word_parts.append(self.text[self.position + 1 : end])
            self.position = end + 1
        elif character == '"':
            self.position += 1
            self.read_expandable_text(word_parts, closer='"')
        elif character == "$" and self.peek(1) == "'":
            self.position += 2
            self.read_dollar_quoted_text(word_parts)
        elif not self.read_expansion(word_parts):
            part = character
            if character == "$" and self.peek(1) in tuple("0123456789@*"):
                # `$1` or `$@`, which is split like any variable.
                part = _ExpansionText(character)
                part.unquoted = True
            word_parts.append(part)
            self.position += 1
            return character in EXPANDING_CHARACTERS
        else:
            # Outside quotes, so the shell splits what it puts here into words.
            word_parts[-1].unquoted = True
        return False

    def read_expandable_text(self, word_parts, closer):
        """Reads text in which only escapes and expansions are special, up to `closer`."""
        while self.position < len(self.text):
            character = self.text[self.position]
            if character == closer:
                self.position += 1
                return
            if character == "\\" and self.peek(1) in ('"', "\\", "$", "`", "\n"):
                self.read_word_part(word_parts)
            elif not self.read_expansion(word_parts):
                word_parts.append(character)
                self.position += 1
        if closer:
            raise UnparsedShellText("Shell quote or brace is not closed")

    def read_dollar_quoted_text(self, word_parts):
        """Reads a `$'...'` string with its escapes decoded, as the shell passes it on."""
        ended_by_null = False
        while self.position < len(self.text):
            character = self.text[self.position]
            self.position += 1
            if character == "'":
                return
            if character == "\\":
                character = self.read_dollar_quote_escape()
            # The shell ends the string at a null character.
            ended_by_null = ended_by_null or character == "\0"
            if not ended_by_null:
                word_parts.append(character)
        raise UnparsedShellText("Shell quote is not closed")

    def read_dollar_quote_escape(self):
        """Returns what the escape after a backslash stands for."""
        letter = self.peek()
        self.position += 1
        if letter in DOLLAR_QUOTE_ESCAPES:
            return DOLLAR_QUOTE_ESCAPES[letter]
        if letter in HEXADECIMAL_ESCAPE_LENGTHS:
            digits = self.read_digits("0123456789abcdefABCDEF", HEXADECIMAL_ESCAPE_LENGTHS[letter])
            if digits and int(digits, 16) <= 0x10FFFF:
                return chr(int(digits, 16))
            return f"\\{letter}{digits}"
        if letter and letter in "01234567":
            self.position -= 1
            return chr(int(self.read_digits("01234567", 3), 8))
        if letter == "c" and self.peek():
            self.position += 1
            return chr(ord(self.text[self.position - 1]) & 31)
        return f"\\{letter}"

    def read_digits(self, allowed, most):
        start = self.position
        while self.position - start < most and self.peek() and self.peek() in allowed:
            self.position += 1
        return self.text[start : self.position]

    def read_expansion(self, word_parts):
        """Reads a substitution or `${...}` at the position and keeps its text in the word."""
        start = self.position
        if self.text.startswith("$((", start):
            self.position += 3
            self.skip_arithmetic()
            part = _SubstitutionText(self.text[start : self.position])
        elif self.text.startswith("$(", start):
            self.position += 2
            self.read_substitution()
            source = self.text[start : self.position]
            part = _SubstitutionText(source, substitutions=(source[2:-1],))
        elif self.text.startswith("${", start):
            part = self.read_braced_parameter()
        elif self.text.startswith("`", start):
            inner = self.read_backtick_substitution()
            part = _SubstitutionText(self.text[start : self.position], substitutions=(inner,))
        else:
            parameter = PLAIN_PARAMETER.match(self.text, start)
            if parameter is None:
                return False
            self.position = parameter.end()
            part = _ExpansionText(parameter.group(), variables=(parameter.group(1),))
        word_parts.append(part)
        return True

    def read_braced_parameter(self):
        """Reads `${...}`, whose default values can hold further expansions."""
        start = self.position
        self.position += 2
        self.enter_nesting()
        parameter = BRACED_PARAMETER.match(self.text, self.position)
        variables, inner_parts = [], []
        if parameter is not None:
            self.position = parameter.end()
            variables.append(parameter.group(2))
            if "!" in parameter.group(1):
                # Which variable it expands is decided by the value of this one.
                variables.append("!")
        while self.peek() != "}":
            if not self.peek():
                raise UnparsedShellText("Shell quote or brace is not closed")
            self.read_word_part(inner_parts)
        self.position += 1
        self.nesting -= 1
        for part in inner_parts:
            variables.extend(getattr(part, "variables", ()))
        substitutions = tuple(
            text for part in inner_parts for text in getattr(part, "substitutions", ())
        )
        return _ExpansionText(self.text[start : self.position], tuple(variables), substitutions)

    def enter_nesting(self):
        self.nesting += 1
        if self.nesting > MAX_SHELL_NESTING:
            raise UnparsedShellText("Shell text nests too deeply")

    def read_substitution(self):
        """Reads the commands of a substitution whose opening the position is just past."""
        outer_scope = self.scope
        self.scope = self.new_scope()
        self.enter_nesting()
        self.read_commands(closer=")")
        self.nesting -= 1
        self.scope = outer_scope

    def skip_arithmetic(self):
        """Skips to the closing `))`, where `<<` is a shift, reading only substitutions.

        `((a); b)` is no arithmetic: the shell runs it as subshells, so it counts as unparsed.
        """
        inner_parentheses = 0
        while True:
            character = self.peek()
            if not character:
                raise UnparsedShellText("Shell arithmetic is not closed")
            if character == ")" and not inner_parentheses:
                if self.peek(1) != ")":
                    raise UnparsedShellText("Shell arithmetic is really nested subshells")
                self.position += 2
                return
            if character in "()":
                inner_parentheses += 1 if character == "(" else -1
                self.position += 1
            elif not self.read_expansion([]):
                self.position += 1

    def read_backtick_substitution(self):
        end = self.position + 1
        inner_parts = []
        while end < len(self.text) and self.text[end] != "`":
            if self.text[end] == "\\" and self.text[end + 1 : end + 2] in ("`", "\\", "$"):
                end += 1
            inner_parts.append(self.text[end])
            end += 1
        if end >= len(self.text):
            raise UnparsedShellText("Shell backtick is not closed")
        source = "".join(inner_parts)
        inner = _ShellSplitter(source, self.commands, self.new_scope(), self.nesting + 1)
        inner.statement = self.statement
        inner.read_commands(closer=None)
        self.position = end + 1
        return source

    def read_heredoc_start(self):
        """Reads `<<` or `<<-` and the delimiter; returns (delimiter, strip_tabs, quoted)."""
        self.position += 2
        strip_tabs = self.peek() == "-"
        self.position += 1 if strip_tabs else 0
        while self.peek() and self.peek() in " \t":
            self.position += 1
        parts, quoted = [], False
        while self.peek() and self.peek() not in WORD_ENDS:
            quoted = quoted or self.peek() in "'\"\\"
            self.read_word_part(parts)
        if not parts:
            raise UnparsedShellText("Shell heredoc has no delimiter")
        return "".join(parts), strip_tabs, quoted

    def read_heredoc_body(self, delimiter, strip_tabs, quoted, owner):
        lines = []
        while self.position < len(self.text):
            newline = self.text.find("\n", self.position)
            end = len(self.text) if newline < 0 else newline
            line = self.text[self.position : end]
            self.position = end + 1
            if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                body = "\n".join(lines)
                parts = []
                if not quoted:
                    # The shell expands the body, so its substitutions run.
                    expander = _ShellSplitter(body, self.commands, self.scope, self.nesting + 1)
                    expander.statement = self.statement
                    expander.read_expandable_text(parts, closer=None)
                owner.input_texts.append(ShellWord(body, False, parts))
                return
            lines.append(line)
        raise UnparsedShellText("Shell heredoc is not closed")
