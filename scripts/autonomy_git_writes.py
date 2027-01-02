"""Says what a `git` command writes that bears on a local control: origin, refs under
`refs/remotes/`, and files.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and the modules listed before it there.
"""

import re

import autonomy_controls
from autonomy_call_notes import UNCLASSIFIED_CLASS, local_control
from autonomy_control_writes import (
    CONTROL_NAME,
    note_many_files,
    split_options,
    values_of,
)
from autonomy_git_classes import writes_remote_refs
from autonomy_git_reading import shortens_an_output_option
from autonomy_program_writes import ProgramWrites
from autonomy_push_classes import PUSH_LONG_OPTIONS_WITH_VALUE

STASH_ENTRY = re.compile(r"stash@\{[0-9]+\}")
# The options of `git checkout`, `restore`, `apply` and `checkout-index` that take the next word.
GIT_OPTIONS_WITH_VALUE = (
    "-s", "--source", "-b", "-B", "--orphan", "--conflict", "--pathspec-from-file", "--prefix",
)


def remote_classes(arguments):
    """Returns the classes of `git remote`: moving origin or its default branch, or adding a
    mirror."""
    flags, _values, operands = split_options(arguments, ("-t", "-m", "--track", "--master"))
    verb, names = operands[0] if operands else "", operands[1:]
    if verb == "set-head":
        changes = not flags & {"-a", "--auto"} and bool(names)
    elif verb == "rename":
        changes = "origin" in names[:2]
    elif verb == "add" and any(flag.startswith("--mir") for flag in flags):
        changes = True
    else:
        changes = verb in ("add", "set-url", "remove", "rm") and names[:1] == ["origin"]
    return {local_control("origin or its default branch")} if changes else set()


def push_classes(arguments):
    """Returns the classes of the destinations of `git push`: the remote can be this repository."""
    flags, _values, operands = split_options(arguments, ("-o", *PUSH_LONG_OPTIONS_WITH_VALUE))
    # The first operand names the remote, unless `--repo` does; a refspec without a colon is its
    # own destination.
    refspecs = operands if "--repo" in flags else operands[1:]
    destinations = (refspec.removeprefix("+").rpartition(":")[2] for refspec in refspecs)
    written = [destination for destination in destinations if writes_remote_refs(destination)]
    return {local_control(f"the remote-tracking ref {written[0]}")} if written else set()


def branch_classes(arguments):
    """Returns the classes of deleting a remote-tracking ref with `git branch`."""
    flags = split_options(arguments, ())[0]
    deletes = flags & {"-d", "-D", "--delete"} and flags & {"-r", "--remotes"}
    return {local_control("a remote-tracking ref")} if deletes else set()


def git_ref_classes(subcommand, arguments, input_texts):
    """Returns the classes of a `git` command that writes what the guard reads by another way
    than `git config`: origin, or a ref under `refs/remotes/`."""
    by_subcommand = {
        "push": push_classes,
        "remote": remote_classes,
        "branch": branch_classes,
    }
    if subcommand in by_subcommand:
        return by_subcommand[subcommand](arguments)
    if subcommand == "fast-import":
        return {local_control("the refs that git fast-import writes")}
    if subcommand not in ("symbolic-ref", "update-ref"):
        return set()
    flags, _values, operands = split_options(arguments, ("-m",))
    writes = subcommand == "update-ref" or len(operands) > 1 or bool(flags & {"-d", "--delete"})
    named = operands[0] if operands else ""
    if "--stdin" in flags:
        named = "refs/remotes/" if any("refs/remotes/" in text for text in input_texts) else ""
    if writes and named.startswith("refs/remotes/"):
        return {local_control(f"the remote-tracking ref {named}")}
    return set()


def output_targets(subcommand, arguments):
    """Returns (path, is a folder) for each file or folder an option of `git <subcommand>`
    names to write."""
    if "--" in arguments:
        arguments = arguments[: arguments.index("--")]
    targets = []
    for index, word in enumerate(arguments):
        name, has_equals, attached = word.partition("=")
        if shortens_an_output_option(name):
            value = attached if has_equals else "".join(arguments[index + 1 : index + 2])
            targets.append((value, not "--output".startswith(name)))
    if subcommand in ("format-patch", "archive"):
        values = split_options(arguments, ("-o",))[1]
        targets += [(value, subcommand == "format-patch") for value in values_of(values, "-o")]
    if subcommand == "bundle":
        operands = split_options(arguments, ())[2]
        if operands[:1] == ["create"]:
            targets += [(value, False) for value in operands[1:2]]
    return targets


# The pathspecs that take in every file of the working copy.
WHOLE_TREE_PATHSPEC = re.compile(r"(?::/|:\(top\))\.?/?")


class GitWrites(ProgramWrites):
    """Adds what `git` commands write."""

    def git_command(self, subcommand, arguments, directory, input_texts, beside_control):
        """Returns the classes of what a `git` command writes: a control or working files."""
        found = git_ref_classes(subcommand, arguments, input_texts)
        for path, is_folder in output_targets(subcommand, arguments):
            found |= self.write(directory, path, beside_control, many=is_folder)
        return found | self.git_files(subcommand, arguments, directory, beside_control)

    def git_files(self, subcommand, arguments, directory, beside_control):
        """Returns the classes of a `git` command that writes working files from elsewhere."""
        flags, values, operands = split_options(arguments, GIT_OPTIONS_WITH_VALUE)
        if subcommand == "apply":
            # A patch names its own files, which are not read here.
            reads_only = flags & {"--check", "--stat", "--numstat", "--summary", "--cached"}
            return set() if reads_only and "--apply" not in flags else {UNCLASSIFIED_CLASS}
        if subcommand == "stash":
            # `branch` takes the new branch's name before the stash.
            first = {"pop": 1, "apply": 1, "branch": 2}.get(operands[0] if operands else "")
            named = operands[first:] if first else []
            # Git accepts any commit shaped like a stash, which need not be one of the entries.
            is_other = any(not STASH_ENTRY.fullmatch(word) for word in named)
            return {UNCLASSIFIED_CLASS} if is_other else set()
        if subcommand == "mv":
            return self.copy("mv", arguments, directory, beside_control)
        if subcommand == "rm":
            keeps_files = flags & {"--cached", "-n", "--dry-run"}
            paths = [] if keeps_files else operands
            return self.pathspecs(directory, paths, beside_control, True)
        if subcommand == "checkout-index":
            return self.checkout_index(flags, values, operands, directory, beside_control)
        if subcommand == "read-tree":
            return {UNCLASSIFIED_CLASS} if "-u" in flags else set()
        if subcommand == "update-index":
            return self.cache_info(arguments, directory, beside_control)
        if subcommand == "checkout":
            paths, has_source = operands, len(operands) > 1
            if "--" in arguments:
                separator = arguments.index("--")
                paths = arguments[separator + 1 :]
                head = split_options(arguments[:separator], GIT_OPTIONS_WITH_VALUE)[2]
                has_source = bool(head)
            elif "--pathspec-from-file" in flags:
                has_source = bool(operands)
        elif subcommand == "restore":
            # `--staged` alone writes the index and leaves the files.
            if flags & {"-S", "--staged"} and not flags & {"-W", "--worktree"}:
                return set()
            paths, has_source = operands, bool(values_of(values, "-s", "--source"))
        else:
            return set()
        found = self.pathspecs(directory, paths, beside_control, has_source)
        if has_source and "--pathspec-from-file" in flags:
            found.add(UNCLASSIFIED_CLASS)
        return found

    def checkout_index(self, flags, values, paths, directory, beside_control):
        """Returns the classes of `git checkout-index`, which writes files out of the index."""
        found = self.pathspecs(directory, paths, beside_control, True)
        if flags & {"-a", "--all", "--stdin"}:
            found.add(UNCLASSIFIED_CLASS)
        for prefix in values_of(values, "--prefix"):
            found |= self.write(directory, prefix, beside_control, many=True)
        return found

    def cache_info(self, arguments, directory, beside_control):
        """Asks when `git update-index --cacheinfo` puts other content at a control's path."""
        for index, word in enumerate(arguments):
            if word != "--cacheinfo":
                continue
            parts = "".join(arguments[index + 1 : index + 2]).split(",", 2)
            path = parts[2] if len(parts) == 3 else "".join(arguments[index + 3 : index + 4])
            if self.write(directory, path, beside_control):
                return {UNCLASSIFIED_CLASS}
        return set()

    def pathspecs(self, directory, specs, beside_control, has_source):
        found = set()
        for spec in specs:
            found |= self.pathspec(directory, spec, beside_control, has_source)
        return found

    def pathspec(self, directory, spec, beside_control, has_source):
        """Returns the classes of writing the files `spec` names; with `has_source` they come
        from another version, so all of them at once ask."""
        if spec.startswith(":"):
            # Git's pathspec magic, such as `:/` for the whole tree: what it covers is unknown.
            asks = has_source or CONTROL_NAME.search(spec)
            if has_source and WHOLE_TREE_PATHSPEC.fullmatch(spec) and directory is not None:
                top = self.controls.worktree_of(directory)
                if top is not None:
                    note_many_files(top)
            return {UNCLASSIFIED_CLASS} if asks else set()
        paths = self.paths_of(directory, spec)[0]
        patterns = [path for path in paths if autonomy_controls.GLOB_CHARACTERS.search(path)]
        if patterns:
            if not self.within_pattern_limit(len(patterns)):
                return {UNCLASSIFIED_CLASS}
            matches = any(map(self.controls.matches_pathspec, patterns))
            return {local_control(f"the local controls that {spec} matches")} if matches else set()
        found = self.write(directory, spec, beside_control)
        top_folders = [path for path in paths if self.controls.is_a_top_folder(path)]
        if has_source and top_folders:
            note_many_files(top_folders[0])
            found.add(UNCLASSIFIED_CLASS)
        return found
