"""One command of a shell script as the autonomy hooks' classifier reads it, and the programs
that only wrap another command.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and autonomy_program_writes.
"""

from autonomy_program_writes import XARGS_OPTIONS_WITH_VALUE

# Wrapper name -> (options taking the next word, options taking none).
WRAPPER_OPTIONS = {
    "env": (("-u", "--unset", "-C", "--chdir", "-S", "--split-string"),
            ("-", "-i", "-0", "-v", "--ignore-environment", "--null", "--debug")),
    "command": ((), ("-p",)),
    "exec": (("-a",), ("-c", "-l")),
    "timeout": (("-s", "--signal", "-k", "--kill-after"),
                ("-v", "--foreground", "--preserve-status", "--verbose")),
    "nice": (("-n", "--adjustment"), ()),
    "nohup": ((), ()),
    "time": ((), ("-p",)),
    "setsid": ((), ("-c", "-f", "-w")),
    "stdbuf": (("-i", "-o", "-e"), ()),
    "builtin": ((), ()),
    "busybox": ((), ()),
    "noglob": ((), ()),
    "nocorrect": ((), ()),
    "repeat": ((), ()),
    "sudo": (("-u", "--user", "-g", "--group", "-h", "-p", "-C", "-D", "--chdir", "-r", "-t", "-U"),
             ("-A", "-b", "-E", "-H", "-i", "-k", "-n", "-P", "-S", "-s")),
    "xargs": (XARGS_OPTIONS_WITH_VALUE,
              ("-0", "-o", "-p", "-r", "-t", "-x", "--null", "--no-run-if-empty", "--verbose")),
}
# These wrappers take one word of their own before the command: a duration or a count.
WRAPPERS_WITH_AN_OPERAND = frozenset(("timeout", "repeat"))


class CommandInvocation:
    """One command being classified, with the folder it runs in."""

    def __init__(self, command, directory, nesting, script_mentions_git):
        self.command = command
        # The folder the commands after it run in: only `cd` and its like change it.
        self.directory_after = directory
        self.nesting = nesting
        # Whether the script the command is part of, or one around it, mentions git or gh.
        self.script_mentions_git = script_mentions_git
        self.script_mentions_man = False
        # Whether the script the command stands in names a local control.
        self.names_control = False
        # Set for `xargs`, `find -exec` and unknown programs, which pass on words unseen.
        self.has_unknown_arguments = False
        # What `xargs -I` replaces.
        self.replace_token = None
        self.runs_under_xargs = False
        # For `find -exec` with `{}`: the words of the `find` before it, and its folder.
        self.found_by = None
        # Where the words after the leading assignments start.
        self.first_word = 0
        # The assignment words before the program, also those given to a wrapper such as `env`.
        self.assignments = []
        # The command before this one and the literal text read from the pipe.
        self.piped_from = None
        self.piped_texts = []
        # Set when the script the program runs was classified.
        self.script_was_read = False
        # Set when what the command prints can reach a program that could run it.
        self.output_may_run = False

    def run_inside(self, command, directory):
        """Returns the invocation of a command this one runs with words of its own."""
        inner = CommandInvocation(
            command, directory, self.nesting + 1, self.script_mentions_git
        )
        inner.script_mentions_man = self.script_mentions_man
        inner.names_control = self.names_control
        inner.found_by = self.found_by
        inner.output_may_run = self.output_may_run
        return inner
