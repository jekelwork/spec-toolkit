"""Reports code that is hard to find by plain-text search (023 research D2 to D8).

Repository-only: the toolkit export excludes this module. It reads the `.py` files in `scripts/`
with `ast.parse` (nothing is imported or run) and reports five rules, listed in `RULES`:
`bare-role-file`, `duplicate-body`, `message-opening`, `imported-name` and `module-size`.

`scripts/check_tdd_code_quality.py` is the exported, any-language check that agents run on changed
code (bare-role file names, error messages starting with a value, skipped tests), while this module
is the repository-only check of `scripts/`.

Run from the repository root:

    python3 scripts/check_discoverable_code.py                    # check against origin/main
    python3 scripts/check_discoverable_code.py --base-ref <ref>   # check against another base
    python3 scripts/check_discoverable_code.py --init-baseline    # write the first baseline
    python3 scripts/check_discoverable_code.py --prune-baseline   # drop stale, follow renames

A check prints one line per problem and a summary, and writes nothing. Exit 0: nothing new, stale
or added. Exit 1: something is. Exit 2: a usage error, a missing baseline, an unreadable base ref
or a file that cannot be parsed. The baseline is `scripts/discoverable_code_baseline.txt`.

From Python: `collect_violations(root)` returns the sorted `Violation` values and
`run_check(root, base_ref, compare_base)` returns `(exit code, output lines)`; a problem with the
input raises `UsageError`.
"""

import ast
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

# The four invocations of the module docstring, printed by `--help` and after a usage error.
USAGE_LINES = [line.strip() for line in (__doc__ or "").splitlines()
               if line.strip().startswith("python3 scripts/")]
SCRIPTS_FOLDER = "scripts"
EXCLUDED_FOLDER_NAMES = ("__pycache__", "langfuse_tracing_lib")
TEST_HELPER_FILES = ("fake_github.py", "display_text_testing.py", "skill_text_helpers.py")
BARE_ROLE_STEMS = (
    "utils", "util", "helpers", "helper", "types", "config", "common", "misc", "handlers",
    "constants", "lib", "core", "base",
)
PACKAGE_ENTRY_STEMS = ("__init__", "__main__")
MIN_COPIED_STATEMENTS = 3
MODULE_LINE_LIMIT = 800
MESSAGE_SOURCE_LIMIT = 80
MODULE_SCOPE = "<module>"
BASELINE_FILE = "scripts/discoverable_code_baseline.txt"
BASELINE_HEADER = (
    "# Known discoverable-code violations. Only shrinks: fix an entry, then run --prune-baseline.")
COMMAND = "python3 scripts/check_discoverable_code.py"
DEFAULT_BASE_REF = "origin/main"

# Rule identifier -> (label, fix hint), the literal text of data-model.md "Rule".
RULES = {
    "bare-role-file": (
        "Bare-role file name",
        "Prefix the file name with its domain, for example `billing_config.py`",
    ),
    "duplicate-body": (
        "Duplicate function body",
        "Keep one definition in one module and import it from the others",
    ),
    "message-opening": (
        "Error message without literal opening",
        "Start the message with fixed text that greps back to this line",
    ),
    "imported-name": (
        "Imported name too generic",
        "Use at least two words; give a function or class a one-line docstring",
    ),
    "module-size": (
        "Module too long",
        "Split the module by concept until each part is 800 lines or shorter",
    ),
}


class UsageError(Exception):
    """A problem with the input, not with the code: a command line exits with code 2."""


class Violation(NamedTuple):
    """One finding in the current code (data-model.md "Violation"); identity is rule, file, name.

    `line` is shown in messages and never used to match; `detail` is extra message text.
    """

    rule: str
    file: str
    name: str
    line: int
    detail: str


def find_checked_files(root):
    """Return the checked file paths under `root`, `/`-separated and sorted (research D3)."""
    found = []
    for path in Path(root, SCRIPTS_FOLDER).rglob("*.py"):
        relative = path.relative_to(root)
        if path.name.startswith("test_"):
            continue
        if any(part in EXCLUDED_FOLDER_NAMES for part in relative.parts):
            continue
        found.append(relative.as_posix())
    return sorted(found)


def parse_checked_files(root, files):
    """Parse each file with `ast.parse`; raise `UsageError` naming the first one that fails."""
    trees = {}
    for file in files:
        try:
            trees[file] = ast.parse(Path(root, file).read_text(encoding="utf-8"), filename=file)
        except (SyntaxError, ValueError, UnicodeDecodeError) as error:
            raise UsageError(f"Cannot parse {file}: {error}") from error
    return trees


def check_bare_role_file(files):
    """Report each file whose stem, without leading underscores, is a bare role word (D4)."""
    violations = []
    for file in files:
        stem = Path(file).stem
        if stem in PACKAGE_ENTRY_STEMS:
            continue
        if stem.lstrip("_") in BARE_ROLE_STEMS:
            violations.append(Violation("bare-role-file", file, "-", 1, ""))
    return violations


def is_test_helper(file):
    """Tell whether `file` is a named test helper, checked only for file name and size."""
    return Path(file).name in TEST_HELPER_FILES


def iter_top_level_functions(tree):
    """Yield `(qualified name, node)` for top-level functions and top-level class methods."""
    function_types = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in tree.body:
        if isinstance(node, function_types):
            yield node.name, node
        elif isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, function_types):
                    yield f"{node.name}.{member.name}", member


def function_body_fingerprint(function):
    """Dump the arguments and the body without docstring or name; None when under 3 statements."""
    body = function.body
    has_docstring = (
        isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    )
    statements = body[1:] if has_docstring else body
    if len(statements) < MIN_COPIED_STATEMENTS:
        return None
    return ast.dump(function.args) + "".join(ast.dump(statement) for statement in statements)


def check_duplicate_body(trees):
    """Report each function whose body also appears in a different checked module (D5)."""
    sites_by_fingerprint = {}
    for file, tree in trees.items():
        if is_test_helper(file):
            continue
        for name, function in iter_top_level_functions(tree):
            fingerprint = function_body_fingerprint(function)
            if fingerprint is not None:
                sites_by_fingerprint.setdefault(fingerprint, []).append(
                    (file, name, function.lineno))
    violations = []
    for sites in sites_by_fingerprint.values():
        if len({file for file, _, _ in sites}) < 2:
            continue
        for file, name, line in sites:
            others = [f"{other_file} {other_name}" for other_file, other_name, _ in sites
                      if (other_file, other_name) != (file, name)]
            violations.append(
                Violation("duplicate-body", file, name, line, f"(also in {', '.join(others)})"))
    return violations


def has_literal_opening(message):
    """Tell whether an expression is text that starts with fixed, non-space characters (D6)."""
    if isinstance(message, ast.Constant):
        return isinstance(message.value, str)
    if isinstance(message, ast.JoinedStr):
        first = message.values[0] if message.values else None
        return first is None or (
            isinstance(first, ast.Constant) and first.value.strip() != "")
    if isinstance(message, ast.BinOp) and isinstance(message.op, ast.Add):
        return has_literal_opening(message.left)
    if isinstance(message, ast.IfExp):
        return has_literal_opening(message.body) and has_literal_opening(message.orelse)
    template = literal_template(message)
    if template is not None:
        text, placeholder = template
        return text.strip() != "" and not text.lstrip().startswith(placeholder)
    return False


def literal_template(expression):
    """Return `(literal, placeholder start)` for `"lit" % x` or `"lit".format(x)`, else None."""
    if isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Mod):
        literal, placeholder = expression.left, "%"
    elif (isinstance(expression, ast.Call) and isinstance(expression.func, ast.Attribute)
          and expression.func.attr == "format"):
        literal, placeholder = expression.func.value, "{"
    else:
        return None
    is_text = isinstance(literal, ast.Constant) and isinstance(literal.value, str)
    return (literal.value, placeholder) if is_text else None


def is_plain_text_expression(argument):
    """Tell whether an argument is text (literal, f-string, `+`, `str()`, join, template)."""
    if isinstance(argument, ast.Constant):
        return isinstance(argument.value, str)
    if isinstance(argument, ast.JoinedStr) or literal_template(argument) is not None:
        return True
    if isinstance(argument, ast.BinOp) and isinstance(argument.op, ast.Add):
        return is_plain_text_expression(argument.left) or is_plain_text_expression(argument.right)
    if not isinstance(argument, ast.Call):
        return False
    if isinstance(argument.func, ast.Name):
        return argument.func.id == "str"
    return (isinstance(argument.func, ast.Attribute) and argument.func.attr == "join"
            and isinstance(argument.func.value, ast.Constant)
            and isinstance(argument.func.value.value, str))


def first_message_argument(call):
    """Return the first positional argument of a call, else its `message=` keyword, else None."""
    if call.args and not isinstance(call.args[0], ast.Starred):
        return call.args[0]
    for keyword in call.keywords:
        if keyword.arg == "message":
            return keyword.value
    return None


def called_name(call):
    """Return the dotted name a call goes through, for example `sys.exit`, or an empty string."""
    parts = []
    target = call.func
    while isinstance(target, ast.Attribute):
        parts.append(target.attr)
        target = target.value
    if not isinstance(target, ast.Name):
        return ""
    return ".".join([target.id, *reversed(parts)])


def message_of_call(call, called_in_raise):
    """Return the message of `raise E(...)`, `raise SystemExit(...)` or `sys.exit(...)`."""
    # Spec FR-001: the message is the text the user sees, so a raise of a factory function
    # (lower-case callee) is skipped, and the first plainly-text argument is the message.
    name = called_name(call)
    if name == "sys.exit" or (called_in_raise and name == "SystemExit"):
        argument = first_message_argument(call)
        return argument if argument is not None and is_plain_text_expression(argument) else None
    if not called_in_raise:
        return None
    if name and not name.rsplit(".", 1)[-1].lstrip("_")[:1].isupper():
        return None
    for argument in call.args:
        if is_plain_text_expression(argument):
            return argument
    return first_message_argument(call)


def iter_messages(node, scope):
    """Yield `(scope name, node, message)` for every error message in a tree, with its scope."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        scope = f"{scope}.{node.name}" if scope != MODULE_SCOPE else node.name
    call = None
    if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
        call, called_in_raise = node.exc, True
    elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        call, called_in_raise = node.value, False
    if call is not None:
        message = message_of_call(call, called_in_raise)
        if message is not None:
            yield scope, node, message
    for child in ast.iter_child_nodes(node):
        yield from iter_messages(child, scope)


def check_message_opening(trees):
    """Report each error message that does not start with literal text (research D6)."""
    violations = []
    for file, tree in trees.items():
        if is_test_helper(file):
            continue
        for scope, node, message in iter_messages(tree, MODULE_SCOPE):
            if has_literal_opening(message):
                continue
            source = ast.unparse(message)[:MESSAGE_SOURCE_LIMIT].rstrip()
            violations.append(
                Violation("message-opening", file, f"{scope}: {source}", node.lineno, ""))
    return violations


class Definition(NamedTuple):
    """A top-level function, class or upper-case constant of a module (data-model.md index)."""

    kind: str
    line: int
    has_docstring: bool


class ModuleIndex(NamedTuple):
    """The checked modules of one run (data-model.md "Module index").

    `stems` maps a module name (a hyphenated file maps to its stem) to its file; `definitions`
    maps a file to its top-level names; `loaders` maps a file to its same-file functions that
    load a module through `spec_from_file_location`, as module name; `bindings` maps a module
    name to the `importlib` bindings made at its module level, as binding name to module name.
    """

    stems: dict
    definitions: dict
    loaders: dict
    bindings: dict


def collect_definitions(tree):
    """Return a module's top-level functions, classes and upper-case constants by name."""
    definitions = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            has_docstring = ast.get_docstring(node) is not None
            definitions[node.name] = Definition(kind, node.lineno, has_docstring)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    definitions[target.id] = Definition("constant", node.lineno, False)
    return definitions


def iter_scope_nodes(scope):
    """Yield the nodes of a module or function body, without entering nested functions."""
    pending = list(scope.body)
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            pending.extend(ast.iter_child_nodes(node))


def loaded_module_stem(scope_nodes, stems):
    """Return the module named by a literal `.py` file in a `spec_from_file_location` call."""
    for node in scope_nodes:
        if not isinstance(node, ast.Call):
            continue
        if not called_name(node).endswith("spec_from_file_location"):
            continue
        for part in ast.walk(node):
            is_file_name = (isinstance(part, ast.Constant) and isinstance(part.value, str)
                            and part.value.endswith(".py"))
            if is_file_name and Path(part.value).stem in stems:
                return Path(part.value).stem
    return None


def collect_loader_functions(tree, stems):
    """Map each top-level function that loads a module from a literal file to that module name."""
    loaders = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stem = loaded_module_stem(list(iter_scope_nodes(node)), stems)
            if stem is not None:
                loaders[node.name] = stem
    return loaders


def build_module_index(trees):
    """Index the checked modules that are not test helpers (research D3, D7)."""
    modules = {file: tree for file, tree in trees.items() if not is_test_helper(file)}
    stems = {}
    for file in sorted(modules):
        stems.setdefault(Path(file).stem, file)
    return ModuleIndex(
        stems=stems,
        definitions={file: collect_definitions(tree) for file, tree in modules.items()},
        loaders={file: collect_loader_functions(tree, stems) for file, tree in modules.items()},
        bindings={stem: {} for stem in stems},
    )


def resolve_module_reference(expression, environment, index, file, scope_nodes):
    """Return the module name an expression refers to, or None when it is not a known module."""
    if isinstance(expression, ast.Name):
        return environment.get(expression.id)
    if isinstance(expression, ast.Attribute):
        base = resolve_module_reference(expression.value, environment, index, file, scope_nodes)
        return index.bindings.get(base, {}).get(expression.attr)
    if not isinstance(expression, ast.Call):
        return None
    name = called_name(expression)
    if name.endswith("module_from_spec"):
        return loaded_module_stem(scope_nodes, index.stems)
    if name.endswith("import_module"):
        argument = first_message_argument(expression)
        is_text = isinstance(argument, ast.Constant) and isinstance(argument.value, str)
        stem = argument.value.rsplit(".", 1)[-1] if is_text else None
        return stem if stem in index.stems else None
    return index.loaders[file].get(name)


def build_scope_environment(scope_nodes, base_environment, index, file):
    """Return `(names that refer to modules, names bound by assignment)` in one scope."""
    environment = dict(base_environment)
    assigned = {}
    nodes = list(scope_nodes)
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in index.stems:
                    environment[alias.asname or alias.name] = alias.name
    changed = True
    while changed:
        changed = False
        for node in nodes:
            if isinstance(node, ast.ImportFrom):
                changed |= bind_from_import(node, environment, index)
            elif isinstance(node, ast.Assign):
                changed |= bind_assignment(node, environment, assigned, index, file, nodes)
    return environment, assigned


def bind_from_import(node, environment, index):
    """Bind `from m import name` when `name` is a binding of `m`; True if it changed."""
    module_bindings = index.bindings.get((node.module or "").rsplit(".", 1)[-1], {})
    changed = False
    for alias in node.names:
        target = module_bindings.get(alias.name)
        if target is not None and (alias.asname or alias.name) not in environment:
            environment[alias.asname or alias.name] = target
            changed = True
    return changed


def bind_assignment(node, environment, assigned, index, file, scope_nodes):
    """Bind the names of `name = <module reference>`; one binding per name, the first resolved.

    Returns True when a name was newly bound, so a fixpoint loop over it only ever grows.
    """
    target = resolve_module_reference(node.value, environment, index, file, scope_nodes)
    if target is None:
        return False
    changed = False
    for name_node in node.targets:
        if isinstance(name_node, ast.Name) and name_node.id not in assigned:
            environment[name_node.id] = target
            assigned[name_node.id] = target
            changed = True
    return changed


def record_module_bindings(trees, index):
    """Fill `index.bindings` with each module's module-level `importlib` bindings, to a fixpoint."""
    changed = True
    while changed:
        changed = False
        for file, tree in trees.items():
            if file not in index.definitions:
                continue
            _, assigned = build_scope_environment(
                list(iter_scope_nodes(tree)), {}, index, file)
            module_bindings = index.bindings[Path(file).stem]
            for name, target in assigned.items():
                if name not in module_bindings:
                    module_bindings[name] = target
                    changed = True


def collect_imported_uses(trees, index):
    """Map `(module name, name)` to the sorted files that import or use it (FR-005a)."""
    uses = {}
    for file, tree in trees.items():
        if file not in index.definitions:
            continue
        module_nodes = list(iter_scope_nodes(tree))
        module_environment, _ = build_scope_environment(module_nodes, {}, index, file)
        scopes = [(module_nodes, module_environment)]
        for function in ast.walk(tree):
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                nodes = list(iter_scope_nodes(function))
                scopes.append((nodes, build_scope_environment(
                    nodes, module_environment, index, file)[0]))
        for nodes, environment in scopes:
            for node in nodes:
                for stem, name in names_used_by(node, environment, index, file, nodes):
                    if stem != Path(file).stem:
                        uses.setdefault((stem, name), set()).add(file)
    return {key: sorted(files) for key, files in uses.items()}


def names_used_by(node, environment, index, file, scope_nodes):
    """Yield `(module name, name)` for a `from m import name` or a `module.name` use."""
    if isinstance(node, ast.ImportFrom):
        stem = (node.module or "").rsplit(".", 1)[-1]
        if stem in index.stems:
            for alias in node.names:
                yield stem, alias.name
    elif isinstance(node, ast.Attribute):
        stem = resolve_module_reference(node.value, environment, index, file, scope_nodes)
        if stem is not None:
            yield stem, node.attr


def name_words(name):
    """Split a name into words on `_`, case changes and acronym ends (`HTTPError`)."""
    spaced = re.sub(r"([a-z0-9])([A-Z])|([A-Z])([A-Z][a-z])", r"\1\3_\2\4", name.lstrip("_"))
    return [word for word in spaced.split("_") if word]


def check_imported_name(trees):
    """Report imported names of one word and imported functions or classes without docs (D7)."""
    index = build_module_index(trees)
    record_module_bindings(trees, index)
    violations = []
    for (stem, name), importers in sorted(collect_imported_uses(trees, index).items()):
        file = index.stems[stem]
        definition = index.definitions[file].get(name)
        if definition is None or (name.startswith("__") and name.endswith("__")):
            continue
        reasons = []
        if len(name_words(name)) < 2:
            reasons.append("one word")
        if definition.kind != "constant" and not definition.has_docstring:
            reasons.append("no docstring")
        if reasons:
            detail = f"(imported by {importers[0]}): {', '.join(reasons)}"
            violations.append(Violation("imported-name", file, name, definition.line, detail))
    return violations


def check_module_size(root, files):
    """Report each checked file longer than `MODULE_LINE_LIMIT` lines by `splitlines()` (D8)."""
    violations = []
    for file in files:
        line_count = len(Path(root, file).read_text(encoding="utf-8").splitlines())
        if line_count > MODULE_LINE_LIMIT:
            detail = f"has {line_count} lines (limit {MODULE_LINE_LIMIT})"
            violations.append(Violation("module-size", file, "-", 1, detail))
    return violations


def collect_violations(root):
    """Return the sorted violations of every rule for the checked files under `root`."""
    files = find_checked_files(root)
    trees = parse_checked_files(root, files)
    violations = (check_bare_role_file(files) + check_duplicate_body(trees)
                  + check_message_opening(trees) + check_imported_name(trees)
                  + check_module_size(root, files))
    unique = {}
    for item in sorted(violations, key=lambda item: (item.rule, item.file, item.name, item.line)):
        unique.setdefault(violation_identity(item), item)
    return list(unique.values())


def violation_identity(violation):
    """Return `(rule, file, name)`, the key that baseline entries match; the line never counts."""
    return (violation.rule, violation.file, violation.name)


def format_violation(violation):
    """Return the problem line of the contract: label, where, detail and fix hint."""
    label, fix_hint = RULES[violation.rule]
    if violation.rule == "message-opening":
        where = f"{violation.file}:{violation.line} in {violation.name}"
    elif violation.name == "-":
        where = violation.file
    else:
        where = f"{violation.file} {violation.name}"
    if violation.detail:
        where += " " + violation.detail
    return f"{label}: {where}; {fix_hint}"


def read_baseline(root):
    """Return the `(rule, file, name)` entries of the baseline file under `root`."""
    path = Path(root, BASELINE_FILE)
    if not path.is_file():
        raise UsageError(f"Baseline not found: {BASELINE_FILE}; run {COMMAND} --init-baseline")
    return parse_baseline_text(path.read_text(encoding="utf-8"))


def parse_baseline_text(text):
    """Return the set of `(rule, file, name)` entries in baseline text; `#` lines are comments."""
    entries = set()
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 3:
            raise UsageError(
                f"Cannot read baseline {BASELINE_FILE}: line {number} needs rule, file and name "
                "separated by tabs")
        entries.add(tuple(fields))
    return entries


def format_baseline(entries):
    """Return the baseline file text: the header comment, then the sorted tab-separated entries."""
    return "\n".join([BASELINE_HEADER, *("\t".join(entry) for entry in sorted(entries))]) + "\n"


def init_baseline(root):
    """Write the first baseline from the current violations; return the output lines."""
    path = Path(root, BASELINE_FILE)
    if path.exists():
        raise UsageError(f"Baseline already exists: {BASELINE_FILE}")
    entries = {violation_identity(item) for item in collect_violations(root)}
    path.write_text(format_baseline(entries), encoding="utf-8")
    return [f"Baseline written: {BASELINE_FILE} ({len(entries)} entries)"]


def run_git(root, *arguments):
    """Run `git` in `root` without a shell and return the finished process."""
    return subprocess.run(["git", "-C", str(root), *arguments],
                          capture_output=True, encoding="utf-8", check=False)


def require_base_ref(root, base_ref):
    """Raise `UsageError` unless `base_ref` names a commit in the repository at `root`."""
    probe = None if base_ref.startswith("-") else run_git(
        root, "rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}")
    if probe is None or probe.returncode != 0:
        raise UsageError(
            f"Cannot read base ref {base_ref}: it is not a commit here; "
            "fetch it or pass --base-ref")


def read_base_baseline(root, base_ref):
    """Return the baseline entries committed on `base_ref`, or None when it has no baseline."""
    shown = run_git(root, "show", f"{base_ref}:{BASELINE_FILE}")
    return parse_baseline_text(shown.stdout) if shown.returncode == 0 else None


def read_renames(root, base_ref):
    """Map each file Git reports as renamed since `base_ref` to its old path.

    Compares the merge base of `base_ref` and HEAD with the working tree, so a staged rename
    that is not yet committed counts.
    """
    diff = run_git(root, "diff", "--find-renames", "--name-status", "--merge-base", base_ref)
    if diff.returncode != 0:
        raise UsageError(f"Cannot read renames against {base_ref}: {diff.stderr.strip()}")
    renames = {}
    for line in diff.stdout.splitlines():
        fields = line.split("\t")
        if fields[0].startswith("R") and len(fields) == 3:
            renames[fields[2]] = fields[1]
    return renames


def find_added_entries(baseline, base_entries, renames):
    """Return entries missing from the base baseline, except those that follow a Git rename."""
    added = []
    for rule, file, name in sorted(baseline - base_entries):
        old_file = renames.get(file)
        if old_file is not None and (rule, old_file, name) in base_entries:
            continue
        added.append((rule, file, name))
    return added


def run_check(root, base_ref=DEFAULT_BASE_REF, compare_base=True):
    """Check `root` against its baseline; return `(exit code, output lines)`, writing nothing."""
    baseline = read_baseline(root)
    violations = collect_violations(root)
    current = {violation_identity(item) for item in violations}
    new = [item for item in violations if violation_identity(item) not in baseline]
    stale = sorted(baseline - current)
    added, skipped_note = [], ""
    if compare_base:
        require_base_ref(root, base_ref)
        base_entries = read_base_baseline(root, base_ref)
        if base_entries is None:
            skipped_note = f"no baseline on {base_ref}, comparison skipped"
        else:
            added = find_added_entries(baseline, base_entries, read_renames(root, base_ref))
    lines = [format_violation(item) for item in new]
    lines += [f"Stale baseline entry: {rule} {file} {name}; run {COMMAND} --prune-baseline"
              for rule, file, name in stale]
    lines += [f"Baseline entry added: {rule} {file} {name} is not in the base branch's baseline; "
              "fix the problem instead" for rule, file, name in added]
    if new or stale or added:
        summary = f"Discoverable code: {len(new)} new, {len(stale)} stale, {len(added)} added"
        lines.append(summary + (f"; {skipped_note}" if skipped_note else ""))
        return 1, lines
    known = f"{len(baseline)} known in the baseline"
    lines.append(f"Discoverable code: ok ({known}{'; ' + skipped_note if skipped_note else ''})")
    return 0, lines


def prune_baseline(root):
    """Drop stale entries and follow renames against `origin/main`; return the output lines."""
    baseline = read_baseline(root)
    require_base_ref(root, DEFAULT_BASE_REF)
    new_path_of = {old: new for new, old in read_renames(root, DEFAULT_BASE_REF).items()}
    current = {violation_identity(item) for item in collect_violations(root)}
    kept, lines = set(), []
    for rule, file, name in sorted(baseline):
        new_file = new_path_of.get(file, file)
        if (rule, new_file, name) not in current:
            lines.append(f"Removed stale baseline entry: {rule} {file} {name}")
            continue
        kept.add((rule, new_file, name))
        if new_file != file:
            lines.append(f"Renamed baseline entry: {rule} {file} {name} -> {new_file}")
    if not lines:
        return ["Baseline unchanged: nothing to prune"]
    Path(root, BASELINE_FILE).write_text(format_baseline(kept), encoding="utf-8")
    return lines


def parse_arguments(argv):
    """Return `(mode, base_ref)` for the command line; raise `UsageError` for a bad one."""
    mode, base_ref = "check", None
    remaining = list(argv)
    while remaining:
        argument = remaining.pop(0)
        if argument in ("-h", "--help"):
            return "help", None
        if argument == "--init-baseline" and mode == "check":
            mode = "init"
        elif argument == "--prune-baseline" and mode == "check":
            mode = "prune"
        elif argument in ("--init-baseline", "--prune-baseline"):
            raise UsageError("Usage error: --init-baseline and --prune-baseline cannot be combined")
        elif argument == "--base-ref":
            if not remaining:
                raise UsageError("Usage error: --base-ref needs a value")
            base_ref = remaining.pop(0)
        else:
            raise UsageError(f"Usage error: unknown argument {argument}")
    if mode != "check" and base_ref is not None:
        raise UsageError(
            "Usage error: --init-baseline and --prune-baseline do not take --base-ref")
    return mode, base_ref


def main(argv=None, root=None):
    """Run the command line; print the result and return the exit code (0, 1 or 2)."""
    root = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    try:
        mode, base_ref = parse_arguments(sys.argv[1:] if argv is None else argv)
        if mode == "help":
            code, lines = 0, USAGE_LINES
        elif mode == "init":
            code, lines = 0, init_baseline(root)
        elif mode == "prune":
            code, lines = 0, prune_baseline(root)
        else:
            code, lines = run_check(root, base_ref or DEFAULT_BASE_REF)
    except UsageError as error:
        print(error, file=sys.stderr)
        if str(error).startswith("Usage error:"):
            print("\n".join(USAGE_LINES), file=sys.stderr)
        return 2
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
