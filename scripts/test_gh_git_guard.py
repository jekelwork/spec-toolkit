"""Guard: no script starts `gh` or `git` itself; only `gh_git.py` does (spec 022, research R6),
apart from `git` in the self-contained scripts.

It parses every Python file in `scripts/` with `ast` and reports `file:line` for six kinds of hit:

    a  a list or tuple literal, or a call, whose first element or argument is the string gh or git
    b  a string starting with `gh ` or `git ` passed to subprocess.*, os.system or os.popen
    c  os.system, os.exec*, os.spawn* or shell=True
    d  gh_git.using, gh_git.RUNNER, or setattr on gh_git (only tests may swap the runner)
    e  the string BOARD_GH_TOKEN (only gh_git.py reads the board credential)
    f  an import of unittest (test mode relies on no script importing it)

Message text such as `action("gh auth login")`, an f-string or a docstring is not a hit.
`NOT_YET_MOVED` lists the files not yet moved onto the module; the guard skips them and fails when
a listed file no longer has a hit, so the list only shrinks.
`SELF_CONTAINED` lists, for good, the scripts the agent hooks run on their own: the guard drops only
their rule (a) and (b) hits for `git`, and fails when one imports anything outside the standard
library or no longer starts `git`.
"""

import ast
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parent

# The export manifest stays in the repository and is not exported, so it tells the two apart. The
# export leaves some scripts out (`export_toolkit.py`): there a listed file may be absent.
IN_REPOSITORY = (SCRIPTS / "toolkit-export.toml").exists()

SKIPPED_FILE_NAMES = {"gh_git.py", "fake_github.py", "langfuse_tracing.py"}
SKIPPED_DIRECTORIES = {"langfuse_tracing_lib", "__pycache__"}

# Files that still start `gh` or `git` themselves. Each Phase's test task removes the files it
# moves; Phase 3 deletes the list.
NOT_YET_MOVED = {
    "agent_setup.py",
    "bootstrap.py",
    "bootstrap_check.py",
    "bootstrap_github.py",
    "bootstrap_start.py",
    "bootstrap_steps.py",
    "check_discoverable_code.py",
    "check_spec_pr_phases.py",
    "export_toolkit.py",
    "pr_ready.py",
    "project_context.py",
}

# Permanent exceptions, path under `scripts/` -> reason: scripts that start `git` themselves. The
# hook loader in autonomy_hook_command.py also starts `git`, from program text no rule here reads:
# it is how autonomy.py is read from the default branch, so it can use no module.
SELF_CONTAINED = {
    "autonomy.py": "the agent hooks run the default branch's copy of this one file with "
                   "`python3 -I`, so it imports nothing from the repository (021 research R2)",
}

RULES = {
    "a": "starts gh or git: a list, tuple or call whose first element or argument is the "
         "program name",
    "b": "passes a `gh ...` or `git ...` string to a process-starting call",
    "c": "uses os.system, os.exec*, os.spawn* or shell=True",
    "d": "uses gh_git.using, gh_git.RUNNER or setattr on gh_git (only tests may)",
    "e": "names BOARD_GH_TOKEN (only gh_git.py reads the board credential)",
    "f": "imports unittest (test mode relies on no script importing it)",
}


PROGRAM_NAMES = {"gh", "git"}
PROCESS_CALLS = {"os.system", "os.popen"}
# Rule (c): calls that start a process outside `subprocess.run` and `Popen`, or through a shell.
STARTS_PROCESS_CALLS = {"os.system", "os.popen", "subprocess.getoutput",
                        "subprocess.getstatusoutput"}
STARTS_PROCESS_PREFIXES = ("os.exec", "os.spawn", "os.posix_spawn")


def dotted_name(node):
    """`a.b.c` for a chain of names and attributes, else an empty string."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def is_string(node, test):
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and test(node.value)


def docstring_nodes(tree):
    """The string nodes that are docstrings: they may name gh, git and the board token."""
    scopes = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    first_statements = (node.body[0] for node in ast.walk(tree)
                        if isinstance(node, scopes) and node.body)
    return {id(statement.value) for statement in first_statements
            if isinstance(statement, ast.Expr)}


def call_hits(node):
    """The (rule letter, program) pairs a call node breaks; the program is None except for
    rules (a) and (b)."""
    name = dotted_name(node.func)
    hits = []
    if node.args and is_string(node.args[0], PROGRAM_NAMES.__contains__):
        hits.append(("a", node.args[0].value))
    starts_process = name.startswith("subprocess.") or name in PROCESS_CALLS
    command_programs = {argument.value.split(" ")[0] for argument in node.args
                        if is_string(argument, lambda text: text.startswith(("gh ", "git ")))}
    if starts_process and command_programs:
        hits.extend(("b", program) for program in sorted(command_programs))
    shell_true = any(keyword.arg == "shell" and getattr(keyword.value, "value", None) is True
                     for keyword in node.keywords)
    if name in STARTS_PROCESS_CALLS or name.startswith(STARTS_PROCESS_PREFIXES) or shell_true:
        hits.append(("c", None))
    if name == "setattr" and node.args and dotted_name(node.args[0]) == "gh_git":
        hits.append(("d", None))
    return hits


def find_hits(source):
    """The (line, rule letter) of every direct gh or git call in `source`, in line order."""
    return [(line, rule) for line, rule, _program in find_program_hits(source)]


def find_program_hits(source):
    """Like `find_hits`, with the program a rule (a) or (b) hit names (None for other rules)."""
    tree = ast.parse(source)
    docstrings = docstring_nodes(tree)
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)):
            if node.elts and is_string(node.elts[0], PROGRAM_NAMES.__contains__):
                hits.append((node.lineno, "a", node.elts[0].value))
        elif isinstance(node, ast.Call):
            hits.extend((node.lineno, rule, program) for rule, program in call_hits(node))
        elif isinstance(node, ast.Attribute):
            if dotted_name(node) in ("gh_git.using", "gh_git.RUNNER"):
                hits.append((node.lineno, "d", None))
        elif isinstance(node, ast.ImportFrom):
            if node.module == "gh_git" and {"using", "RUNNER"} & {a.name for a in node.names}:
                hits.append((node.lineno, "d", None))
            if node.module and node.module.split(".")[0] == "unittest":
                hits.append((node.lineno, "f", None))
        elif isinstance(node, ast.Import):
            if any(alias.name.split(".")[0] == "unittest" for alias in node.names):
                hits.append((node.lineno, "f", None))
        elif id(node) not in docstrings and is_string(node, lambda t: "BOARD_GH_TOKEN" in t):
            hits.append((node.lineno, "e", None))
    # By line and rule only: the program is None for some rules and does not sort against text.
    return sorted(hits, key=lambda hit: hit[:2])


def non_stdlib_imports(source):
    """The (line, module) of every import outside the standard library; a relative import counts
    as outside and keeps its leading dots."""
    imports = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = ["." * node.level + (node.module or "")]
        else:
            continue
        # A relative name starts with a dot, so its first part is empty and never in the library.
        imports.extend((node.lineno, module) for module in modules
                       if module.split(".")[0] not in sys.stdlib_module_names)
    return sorted(imports)


def guard_failures(sources, not_yet_moved, in_repository=True, self_contained=frozenset()):
    """One message per problem in `sources` (path -> source text): a hit in a file not on
    `not_yet_moved` as `path:line: ...`, and a listed file that has no hit. A file on
    `self_contained` may start `git` (not `gh`), must import only the standard library and must
    still start `git`. A listed file that is absent counts as having no hit, except in the toolkit
    export (`in_repository` false), which leaves some scripts out."""
    stale = "{}: listed in NOT_YET_MOVED but has no direct gh or git call; remove it from the list"
    stale_self_contained = "{}: listed in SELF_CONTAINED but starts no git; remove it from the list"
    failures = []
    for path, source in sorted(sources.items()):
        hits = find_program_hits(source)
        if path in not_yet_moved:
            if not hits:
                failures.append(stale.format(path))
            continue
        if path in self_contained:
            git_hits = [hit for hit in hits if hit[2] == "git"]
            if not git_hits:
                failures.append(stale_self_contained.format(path))
            hits = [hit for hit in hits if hit not in git_hits]
            failures.extend(f"{path}:{line}: imports {module}, but a SELF_CONTAINED script "
                            "imports only the standard library"
                            for line, module in non_stdlib_imports(source))
        failures.extend(f"{path}:{line}: {RULES[rule]}" for line, rule, _program in hits)
    if in_repository:
        failures.extend(stale.format(path) for path in sorted(not_yet_moved - sources.keys()))
        failures.extend(stale_self_contained.format(path)
                        for path in sorted(set(self_contained) - sources.keys()))
    return failures


def read_scripts():
    """Path (relative to `scripts/`, with `/`) -> source text of every script the guard checks."""
    sources = {}
    for path in sorted(SCRIPTS.rglob("*.py")):
        relative = path.relative_to(SCRIPTS)
        skipped = (path.name in SKIPPED_FILE_NAMES or path.name.startswith("test_")
                   or SKIPPED_DIRECTORIES & set(relative.parts))
        if not skipped:
            sources[relative.as_posix()] = path.read_text(encoding="utf-8")
    return sources


class GuardOnScriptsTests(unittest.TestCase):
    def test_no_script_outside_the_not_yet_moved_list_starts_gh_or_git(self):
        failures = guard_failures(read_scripts(), NOT_YET_MOVED, in_repository=IN_REPOSITORY,
                                  self_contained=SELF_CONTAINED)

        self.assertEqual(failures, [])


class FindHitsRuleTests(unittest.TestCase):
    def test_rule_a_list_literal_starting_with_a_program_name(self):
        self.assertEqual(find_hits('command = ["gh", "api", "user"]'), [(1, "a")])

    def test_rule_a_tuple_literal_starting_with_a_program_name(self):
        self.assertEqual(find_hits('command = ("git", "status")'), [(1, "a")])

    def test_rule_a_call_whose_first_argument_is_a_program_name(self):
        self.assertEqual(find_hits('run("gh", *args)'), [(1, "a")])

    def test_rule_b_command_string_passed_to_subprocess(self):
        self.assertEqual(find_hits('subprocess.check_output("git status")'), [(1, "b")])

    def test_rule_b_command_string_passed_to_os_popen(self):
        self.assertEqual(find_hits('os.popen("gh api user")'), [(1, "b"), (1, "c")])

    def test_rule_c_os_popen(self):
        self.assertEqual(find_hits("os.popen(command)"), [(1, "c")])

    def test_rule_c_os_posix_spawn_and_posix_spawnp(self):
        self.assertEqual(find_hits("os.posix_spawn(path, argv, env)\nos.posix_spawnp(p, a, e)"),
                         [(1, "c"), (2, "c")])

    def test_rule_c_subprocess_getoutput_and_getstatusoutput(self):
        self.assertEqual(find_hits("subprocess.getoutput(command)\n"
                                   "subprocess.getstatusoutput(command)"),
                         [(1, "c"), (2, "c")])

    def test_rule_c_os_system(self):
        self.assertEqual(find_hits("os.system(command)"), [(1, "c")])

    def test_rule_c_os_exec_and_spawn(self):
        self.assertEqual(find_hits("os.execvp(name, args)\nos.spawnl(mode, name)"),
                         [(1, "c"), (2, "c")])

    def test_rule_c_shell_true(self):
        self.assertEqual(find_hits("subprocess.run(command, shell=True)"), [(1, "c")])

    def test_rule_d_using_the_test_seam(self):
        self.assertEqual(find_hits("with gh_git.using(gh=fake):\n    pass"), [(1, "d")])

    def test_rule_d_importing_using_or_runner_by_name(self):
        self.assertEqual(find_hits("from gh_git import using\nfrom gh_git import gh, RUNNER"),
                         [(1, "d"), (2, "d")])

    def test_importing_gh_and_git_by_name_is_not_a_hit(self):
        self.assertEqual(find_hits("from gh_git import gh, git, CommandError"), [])

    def test_rule_d_assigning_the_runner(self):
        self.assertEqual(find_hits("gh_git.RUNNER = other"), [(1, "d")])

    def test_rule_d_setattr_on_the_module(self):
        self.assertEqual(find_hits('setattr(gh_git, "gh", other)'), [(1, "d")])

    def test_rule_e_board_token_name(self):
        self.assertEqual(find_hits('token = os.environ["BOARD_GH_TOKEN"]'), [(1, "e")])

    def test_rule_f_import_unittest(self):
        self.assertEqual(find_hits("import unittest"), [(1, "f")])

    def test_rule_f_from_unittest_import(self):
        self.assertEqual(find_hits("from unittest import mock"), [(1, "f")])

    def test_rule_f_import_unittest_submodule(self):
        self.assertEqual(find_hits("import unittest.mock"), [(1, "f")])

    def test_message_text_naming_a_command_is_not_a_hit(self):
        self.assertEqual(find_hits('action("gh auth login")'), [])

    def test_f_string_naming_a_command_is_not_a_hit(self):
        self.assertEqual(find_hits('message = f"git switch {branch}"'), [])

    def test_docstrings_naming_gh_git_and_the_board_token_are_not_hits(self):
        source = ('"""Runs `gh api` and `git status`; reads BOARD_GH_TOKEN."""\n'
                  'def read():\n    """Calls ["gh", "api"] and `git status`."""\n')
        self.assertEqual(find_hits(source), [])

    def test_calls_through_the_module_are_not_hits(self):
        source = 'gh_git.run_gh("api", "user")\ngh_git.run_git("status", cwd=root)'
        self.assertEqual(find_hits(source), [])

    def test_a_command_other_than_gh_or_git_is_not_a_hit(self):
        self.assertEqual(find_hits('subprocess.run(["npm", "ci"], cwd=root)'), [])


class GuardFailureTests(unittest.TestCase):
    PLANTED = 'import subprocess\nsubprocess.run(["gh", "api", "user"])\n'

    def test_a_planted_call_in_a_file_not_on_the_list_fails_with_file_and_line(self):
        failures = guard_failures({"planted.py": self.PLANTED}, not_yet_moved=set())

        self.assertEqual(failures, [f"planted.py:2: {RULES['a']}"])

    def test_a_hit_in_a_listed_file_is_skipped(self):
        failures = guard_failures({"old.py": self.PLANTED}, not_yet_moved={"old.py"})

        self.assertEqual(failures, [])

    def test_a_listed_file_without_a_hit_is_a_stale_entry(self):
        failures = guard_failures({"moved.py": "x = 1\n"}, not_yet_moved={"moved.py"})

        self.assertEqual(failures, ["moved.py: listed in NOT_YET_MOVED but has no direct gh or "
                                    "git call; remove it from the list"])

    def test_in_the_repository_a_listed_file_that_is_absent_is_a_stale_entry(self):
        failures = guard_failures({}, not_yet_moved={"deleted.py"}, in_repository=True)

        self.assertEqual(failures, ["deleted.py: listed in NOT_YET_MOVED but has no direct gh or "
                                    "git call; remove it from the list"])

    def test_in_the_export_a_listed_file_that_is_absent_is_not_a_failure(self):
        # The toolkit export leaves some scripts out (`export_toolkit.py`), and its copy of this
        # test must still pass.
        failures = guard_failures({}, not_yet_moved={"not_exported.py"}, in_repository=False)

        self.assertEqual(failures, [])

    def test_the_repository_is_told_from_the_export_by_the_export_manifest(self):
        self.assertEqual(IN_REPOSITORY, (SCRIPTS / "toolkit-export.toml").exists())

    def test_the_skipped_files_are_not_read(self):
        self.assertNotIn("gh_git.py", read_scripts())
        self.assertNotIn("fake_github.py", read_scripts())
        self.assertNotIn("test_gh_git_guard.py", read_scripts())
        self.assertNotIn("langfuse_tracing.py", read_scripts())


class SelfContainedExceptionTests(unittest.TestCase):
    # Line 2 is the allowed `git` start; a planted line follows it on line 3.
    STARTS_GIT = 'import subprocess\nsubprocess.run(["git", "status"])\n'

    def failures_for(self, source):
        return guard_failures({"alone.py": source}, not_yet_moved=set(),
                              self_contained={"alone.py": "reason"})

    def test_git_list_and_git_command_string_in_a_self_contained_script_pass(self):
        failures = self.failures_for(self.STARTS_GIT + 'subprocess.run("git status")\n')

        self.assertEqual(failures, [])

    def test_git_in_a_script_that_is_not_self_contained_fails(self):
        failures = guard_failures({"other.py": self.STARTS_GIT}, not_yet_moved=set(),
                                  self_contained={"alone.py": "reason"}, in_repository=False)

        self.assertEqual(failures, [f"other.py:2: {RULES['a']}"])

    def test_a_planted_gh_call_in_a_self_contained_script_fails(self):
        failures = self.failures_for(self.STARTS_GIT + 'subprocess.run(["gh", "api", "user"])\n')

        self.assertEqual(failures, [f"alone.py:3: {RULES['a']}"])

    def test_a_planted_gh_command_string_in_a_self_contained_script_fails(self):
        failures = self.failures_for(self.STARTS_GIT + 'subprocess.run("gh api user")\n')

        self.assertEqual(failures, [f"alone.py:3: {RULES['b']}"])

    def test_one_call_with_git_and_gh_command_strings_in_a_self_contained_script_fails(self):
        failures = self.failures_for('import subprocess\n'
                                     'subprocess.run("git status", "gh api user")\n')

        self.assertEqual(failures, [f"alone.py:2: {RULES['b']}"])

    def test_no_script_is_both_not_yet_moved_and_self_contained_and_each_has_a_reason(self):
        self.assertEqual(NOT_YET_MOVED & SELF_CONTAINED.keys(), set())
        self.assertNotIn("", [reason.strip() for reason in SELF_CONTAINED.values()])

    def test_planted_shell_true_in_a_self_contained_script_fails(self):
        failures = self.failures_for(self.STARTS_GIT + "subprocess.run(command, shell=True)\n")

        self.assertEqual(failures, [f"alone.py:3: {RULES['c']}"])

    def test_a_sibling_script_import_in_a_self_contained_script_fails(self):
        failures = self.failures_for(self.STARTS_GIT + "import gh_git\n")

        self.assertEqual(failures, ["alone.py:3: imports gh_git, but a SELF_CONTAINED script "
                                    "imports only the standard library"])

    def test_a_from_import_of_a_sibling_script_in_a_self_contained_script_fails(self):
        failures = self.failures_for(self.STARTS_GIT + "from gh_git import CommandError\n")

        self.assertEqual(failures, ["alone.py:3: imports gh_git, but a SELF_CONTAINED script "
                                    "imports only the standard library"])

    def test_a_relative_import_without_a_module_name_fails(self):
        failures = self.failures_for(self.STARTS_GIT + "from . import gh_git\n")

        self.assertEqual(failures, ["alone.py:3: imports ., but a SELF_CONTAINED script "
                                    "imports only the standard library"])

    def test_a_relative_import_named_like_a_standard_library_module_fails(self):
        failures = self.failures_for(self.STARTS_GIT + "from .json import loads\n")

        self.assertEqual(failures, ["alone.py:3: imports .json, but a SELF_CONTAINED script "
                                    "imports only the standard library"])

    def test_standard_library_imports_in_a_self_contained_script_pass(self):
        failures = self.failures_for(self.STARTS_GIT + "import os.path\nfrom pathlib import Path\n")

        self.assertEqual(failures, [])

    def test_a_self_contained_script_that_no_longer_starts_git_is_a_stale_entry(self):
        failures = self.failures_for("x = 1\n")

        self.assertEqual(failures, ["alone.py: listed in SELF_CONTAINED but starts no git; "
                                    "remove it from the list"])

    def test_in_the_repository_an_absent_self_contained_script_is_a_stale_entry(self):
        failures = guard_failures({}, not_yet_moved=set(), in_repository=True,
                                  self_contained={"deleted.py": "reason"})

        self.assertEqual(failures, ["deleted.py: listed in SELF_CONTAINED but starts no git; "
                                    "remove it from the list"])

    def test_in_the_export_an_absent_self_contained_script_is_not_a_failure(self):
        failures = guard_failures({}, not_yet_moved=set(), in_repository=False,
                                  self_contained={"not_exported.py": "reason"})

        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
