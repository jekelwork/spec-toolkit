"""The files the autonomy guard protects (021 research R4 and R7).

LOCAL_CONTROL_PATHS is what the agent, its harness or the guard reads on this machine; the hooks
block writes that reach one. CONTROL_FILES and CONTROL_GLOBS are the files no agent merges on its
own (FR-022); the hooks do not use them. LocalControls applies the one rule of R4 to a path.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and autonomy.
"""

import fnmatch
import glob
import os
import re
import stat
import time
import unicodedata

import autonomy

# `<common>` is Git's common folder, `<worktree>` each worktree of the clone and `~` the person's
# home folder; a trailing `/` covers everything inside.
LOCAL_CONTROL_PATHS = (
    "<common>/config",
    "<common>/config.worktree",
    "<common>/worktrees/<name>/config.worktree",
    "<common>/refs/",
    "<common>/packed-refs",
    "<common>/reftable/",
    "<common>/autonomy/",
    "<common>/hooks/",
    "<common>/HEAD",
    "<common>/worktrees/<name>/HEAD",
    "<worktree>/.claude/settings.json",
    "<worktree>/.claude/settings.local.json",
    "<worktree>/.codex/config.toml",
    "<worktree>/.codex/hooks.json",
    "<worktree>/.codex/rules/",
    "<worktree>/.github/hooks/autonomy.json",
    "<worktree>/lefthook-local.yml",
    "<worktree>/lefthook-local.yaml",
    "<worktree>/lefthook-local.toml",
    "<worktree>/lefthook-local.json",
    "<worktree>/.lefthook-local.yml",
    "<worktree>/.lefthook-local.yaml",
    "<worktree>/.lefthook-local.toml",
    "<worktree>/.lefthook-local.json",
    "~/.gitconfig",
    "~/.config/git/config",
    "~/.claude/settings.json",
    "~/.codex/",
    "~/.config/gh/config.yml",
    "/etc/gitconfig",
)
# (variable that moves a settings folder, the control in it), read from the hook's own environment.
FOLDER_VARIABLE_PATHS = (
    ("CLAUDE_CONFIG_DIR", "settings.json"),
    # The whole folder.
    ("CODEX_HOME", ""),
    ("XDG_CONFIG_HOME", "git/config"),
    ("XDG_CONFIG_HOME", "gh/config.yml"),
    ("GH_CONFIG_DIR", "config.yml"),
)
# No control themselves, but moving, deleting or replacing one changes what Git reads.
LINKS_TO_CONTROLS = (
    "<worktree>/.git",
    "<common>/worktrees/<name>",
    "<common>/worktrees/<name>/gitdir",
    "<common>/worktrees/<name>/commondir",
)

CONTROL_FILES = (
    "project-context.toml",
    "AGENTS.md",
    "docs/autonomy-modes.md",
    "docs/review-and-approvals.md",
    "lefthook.yml",
    "lefthook-local.yml",
    "lefthook-local.yaml",
    "lefthook-local.toml",
    "lefthook-local.json",
    ".lefthook-local.yml",
    ".lefthook-local.yaml",
    ".lefthook-local.toml",
    ".lefthook-local.json",
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".codex/config.toml",
    ".codex/hooks.json",
    "scripts/agent_setup.py",
    "scripts/agent_hook_files.py",
    "scripts/autonomy.py",
    "scripts/autonomy_call_notes.py",
    "scripts/autonomy_command_classes.py",
    "scripts/autonomy_control_writes.py",
    "scripts/autonomy_controls.py",
    "scripts/autonomy_git_classes.py",
    "scripts/autonomy_git_reading.py",
    "scripts/autonomy_git_writes.py",
    "scripts/autonomy_github_classes.py",
    "scripts/autonomy_hook_command.py",
    "scripts/autonomy_hooks.py",
    "scripts/autonomy_invocations.py",
    "scripts/autonomy_merge.py",
    "scripts/autonomy_merge_gate.py",
    "scripts/autonomy_posting_calls.py",
    "scripts/autonomy_program_writes.py",
    "scripts/autonomy_push_classes.py",
    "scripts/autonomy_shell_variables.py",
    "scripts/autonomy_shell_words.py",
    "scripts/autonomy_tool_classes.py",
    "scripts/blast_radius.py",
    "scripts/blast_radius_report.py",
    "scripts/blast_radius_section.py",
    "scripts/check-secrets.mjs",
    "scripts/check_roadmap_dependencies.py",
    "scripts/display_text.py",
    "scripts/file_overlaps.py",
    "scripts/gh_git.py",
    "scripts/markdown_line_scan.py",
    "scripts/open_decisions_comment.py",
    "scripts/open_work_items.py",
    "scripts/path_globs.py",
    "scripts/pr_blast_radius.py",
    "scripts/pr_conventions.py",
    "scripts/project_context.py",
    "scripts/roadmap_issues.py",
    "scripts/work_command_errors.py",
)
CONTROL_GLOBS = (
    ".agents/skills/**",
    ".claude/agents/**",
    ".codex/agents/**",
    ".codex/rules/**",
    ".github/**",
    ".lefthook/**",
    ".specify/**",
    "agent-definitions/**",
)

# A control's path inside an interpreter's code, narrower than CONTROL_NAME in
# autonomy_control_writes: code often holds `.git` for other reasons.
CONTROL_PATH_IN_CODE = re.compile(
    r"\.git/(?:config|refs|packed-refs|reftable|autonomy|worktrees|hooks|HEAD)|packed-refs"
    r"|gitconfig|lefthook-local|\.claude/settings|\.codex/(?:hooks|config|rules)|gh/config\.yml"
    r"|hooks/autonomy\.json|['\"]\.(?:git|claude|codex)['\"]\s*[,/+]",
    re.IGNORECASE,
)
# What can stand between a variable and the path after it: quotes, brackets, a comma.
PATH_JOINT = r"[\"'\]\)}\s+,]{0,8}(?:/|,\s*['\"])['\"]*"
# The other texts that count as the path of a local control, in a call the hooks cannot read: a
# folder of controls before a part that is filled in later, the variables and the home folder that
# lead to one, and the Git settings and options that name one.
CONTROL_PATHS_IN_TEXT = (
    CONTROL_PATH_IN_CODE,
    re.compile(r"\.config/(?:git|gh)\b|\.github/hooks\b", re.IGNORECASE),
    re.compile(r"\.(?:git|claude|codex|github|config)/(?=['\"]*[$`*?\[{])", re.IGNORECASE),
    re.compile(
        rf"(?:CLAUDE_CONFIG_DIR|CODEX_HOME|GH_CONFIG_DIR)(?={PATH_JOINT}[\w.$`*?\[{{-])"
        rf"|XDG_CONFIG_HOME(?={PATH_JOINT}(?:git|gh)\b)"
    ),
    re.compile(r"(?:~\w*|HOME\b['\"})\]]{0,4}|/Users/[^/\s]+|/home/[^/\s]+|/root)/\.codex/(?=[^\s'\"])"),
    re.compile(r"core\.hookspath|autonomy\.mode|include\.path|--git-path", re.IGNORECASE),
)
GIT_FOLDER_OPTION = re.compile(r"--git-(?:common-)?dir\b")
CONTROL_IN_GIT_FOLDER = re.compile(r"/(?:config|hooks|refs|packed-refs)\b")
# The characters around a found path that belong to it; none that stands before a host or a value.
PATH_BEFORE = re.compile(r"[\w./~$+-]*\Z")
PATH_AFTER = re.compile(r"[\w./$+-]*")
MAX_SHOWN_PATH_PART = 200

GLOB_CHARACTERS = re.compile(r"[*?\[]")
BRACE_GROUP = re.compile(r"\{[^{},]*,[^{}]*\}")
# A longer word is no path or pattern the file system would take.
MAX_PATH_LENGTH = 4096
# The files inside control folders that one call looks through, at most.
MAX_WALKED_FILES = 20_000
# The listing patterns that one call matches against the controls, at most.
MAX_LISTING_PATTERNS = 64
# Files here do not count towards MAX_WALKED_FILES: there are many, and their links are still
# looked for, up to their own cap.
UNCOUNTED_FOLDERS = frozenset(("node_modules", ".venv", "venv", "__pycache__", ".git"))
MAX_DEPENDENCY_FILES = 200_000
# One walk that takes longer is given up, so that the hook answers in time.
MAX_WALK_SECONDS = 2
# The times one call asks Git which links a listing holds, at most.
MAX_LINK_QUERIES = 16
# The files by which Git finds a linked worktree's folders.
GIT_LINK_FILES = (".git/worktrees/x/gitdir", ".git/worktrees/x/commondir")


def first_control_path_named(text):
    """Returns the first path of a local control that `text` names, as an ask shows it, or None."""
    found = [match for match in (path.search(text) for path in CONTROL_PATHS_IN_TEXT) if match]
    if not found:
        option = GIT_FOLDER_OPTION.search(text)
        return option[0] if option and CONTROL_IN_GIT_FOLDER.search(text) else None
    first = min(found, key=lambda match: match.start())
    if first[0][0] in "'\"":
        # A part of a path that code joins.
        return first[0].strip("'\" \t\n,/+")
    before = text[max(first.start() - MAX_SHOWN_PATH_PART, 0) : first.start()]
    after = text[first.end() : first.end() + MAX_SHOWN_PATH_PART]
    return PATH_BEFORE.search(before)[0] + first[0] + PATH_AFTER.match(after)[0]


def passes(printed, tests):
    """True when the path `printed` passes every one of `tests`, as may_follow_a_link() has
    them; a pattern the shell still changes counts as passed."""
    for on_path, ignores_case, pattern in tests:
        name = printed if on_path else os.path.basename(printed)
        if ignores_case:
            name, pattern = name.casefold(), pattern.casefold()
        if not ("$" in pattern or "`" in pattern or fnmatch.fnmatchcase(name, pattern)):
            return False
    return True


class LocalControls:
    """The local controls of the clone at `project_root`, read once and only when needed.

    Every path it takes is absolute; it compares them after `realpath`, and without letter case
    where the file system has none.
    """

    def __init__(self, project_root):
        self.project_root = str(project_root)
        self.ignores_case = None
        # Path -> its key: a command can name the same path many times.
        self.keys = {}
        # Path -> (device, inode) of a file that has a second name, else None.
        self.identities = {}
        # The identities of the files the controls hold, read when such a target is first seen.
        self.control_identities = None
        # The files inside control folders, read when first needed; True once not all were.
        self.walked_files = None
        self.walk_was_cut = False
        # names_in_worktrees() and could_list_a_control(), once worked out.
        self.worktree_names = None
        self.listing_verdicts = {}
        # The arguments of may_follow_a_link() -> its result, and the files those looked at.
        self.linked_searches = {}
        self.searched_files = 0
        self.searched_dependency_files = 0
        # The `git ls-files` calls lists_a_link() has made.
        self.link_queries = 0
        # Folders a write to which asks and is not blocked.
        self.asking_folders = set()

    def key(self, path):
        """Returns `path` as it is compared: resolved, and lower case where case does not count."""
        if path not in self.keys:
            resolved = unicodedata.normalize("NFC", os.path.realpath(path))
            self.keys[path] = resolved.casefold() if self.ignores_case else resolved
        return self.keys[path]

    def load(self):
        """Reads the worktrees and the Git folder, the first time a write is checked."""
        if self.ignores_case is not None:
            return
        swapped = self.project_root.swapcase()
        self.ignores_case = os.path.exists(swapped) and os.path.samefile(swapped, self.project_root)
        home = autonomy.home_dir_from_password_database()
        environment = autonomy.clean_git_environment(home, protected_folders=[self.project_root])
        self.git_environment = environment
        common = autonomy.find_common_dir(self.project_root, environment)
        common = str(common or os.path.join(self.project_root, ".git"))
        listing = autonomy.run_git(
            self.project_root, ["worktree", "list", "--porcelain", "-z"], environment
        ).stdout
        worktrees = [
            line.removeprefix("worktree ")
            for line in listing.split("\0")
            if line.startswith("worktree ")
        ] or [self.project_root]
        self.worktrees = worktrees
        linked = os.path.join(common, "worktrees")
        names = os.listdir(linked) if os.path.isdir(linked) else []
        system_config = autonomy.run_git(
            self.project_root, ["var", "GIT_CONFIG_SYSTEM"], environment
        )
        # The agent's own HOME can differ, and its programs read their settings from that one.
        homes = [str(folder) for folder in (home, os.environ.get("HOME")) if folder]
        paths = self.expand(
            [path for path in LOCAL_CONTROL_PATHS if not path.startswith("~")],
            common, worktrees, names,
        )
        paths += [own + path[1:] for own in homes for path in LOCAL_CONTROL_PATHS
                  if path.startswith("~")]
        if system_config.returncode == 0:
            paths.append(system_config.stdout.strip())
        paths += [
            os.path.join(os.environ[variable], name)
            for variable, name in FOLDER_VARIABLE_PATHS
            if os.environ.get(variable)
        ]
        self.folders = {self.key(path) for path in paths if path.endswith("/")}
        self.files = {self.key(path) for path in paths if not path.endswith("/")}
        links = {
            self.key(path)
            for path in self.expand(LINKS_TO_CONTROLS, common, worktrees, names)
        }
        self.roots = {self.key(path) for path in (*homes, *worktrees)}
        # The file system's root lies around them all.
        self.roots_and_above = {os.sep, *self.roots}
        for root in self.roots:
            self.roots_and_above.update(self.ancestors(root))
        # A settings folder variable can name a whole working copy, which is no control.
        self.folders -= self.roots_and_above
        self.configured_hooks_folders(worktrees, environment)
        self.leading = set(links)
        for path in (*self.files, *self.folders, *links):
            for folder in self.ancestors(path):
                if folder in self.roots or folder in self.leading:
                    break
                self.leading.add(folder)

    def configured_hooks_folders(self, worktrees, environment):
        """Adds the folders `core.hooksPath` names, a relative one in each worktree: as a control,
        or, when Git tracks files in it, as one that asks, since hooks are edited like other code.

        A path that is no folder, such as `/dev/null`, turns hooks off and is no control, and a
        folder around a whole working copy would make every file in it one.
        """
        if os.environ.get("XDG_CONFIG_HOME"):
            environment = {**environment, "XDG_CONFIG_HOME": os.environ["XDG_CONFIG_HOME"]}
        listing = autonomy.run_git(
            self.project_root, ["config", "--path", "--get-all", "core.hooksPath"], environment
        ).stdout
        for value in filter(None, listing.splitlines()):
            for top in worktrees:
                folder = os.path.join(top, value)
                key = self.key(folder)
                is_no_folder = os.path.exists(folder) and not os.path.isdir(folder)
                if is_no_folder or key in self.roots_and_above:
                    continue
                inside = key.startswith(self.key(top) + os.sep)
                tracked = inside and autonomy.run_git(
                    top, ["ls-files", "-z", "--", folder], environment
                ).stdout
                (self.asking_folders if tracked else self.folders).add(key)

    def names_in_worktrees(self):
        """Returns each control, and folder that leads to one, as its path below a worktree."""
        if self.worktree_names is None:
            self.load()
            tops = [self.key(top) + os.sep for top in self.worktrees]
            paths = (
                *self.files, *self.folders, *self.leading, *self.asking_folders,
                *self.files_inside_folders(),
            )
            self.worktree_names = {
                path[len(top) :] for path in paths for top in tops if path.startswith(top)
            }
        return self.worktree_names

    def could_list_a_control(self, pattern, lists_tracked_files):
        """True when a listing narrowed to `pattern` could print a control below a worktree.

        A pattern with a slash, and every pattern of tracked files, is matched against whole
        paths from any folder down; another one against names. A listing of tracked files never
        prints Git's own folder, and also covers what lies below a folder it names.
        """
        key = (pattern, lists_tracked_files)
        if key not in self.listing_verdicts:
            if len(self.listing_verdicts) >= MAX_LISTING_PATTERNS:
                return True
            names = self.names_in_worktrees()
            wanted = pattern.casefold() if self.ignores_case else pattern
            if lists_tracked_files:
                names = [name for name in names if name.split(os.sep)[0] != ".git"]
            else:
                names = [*names, *GIT_LINK_FILES]
            suffixes = set()
            for name in names:
                parts = name.split("/")
                if lists_tracked_files or "/" in wanted:
                    suffixes.update("/".join(parts[start:]) for start in range(len(parts)))
                else:
                    suffixes.add(parts[-1])
            if "/" in wanted:
                suffixes.update(["./" + suffix for suffix in suffixes])
            found = any(fnmatch.fnmatchcase(suffix, wanted) for suffix in suffixes)
            if lists_tracked_files and not GLOB_CHARACTERS.search(wanted):
                found = found or any(suffix.startswith(wanted + "/") for suffix in suffixes)
                tops = [self.key(top) + os.sep for top in self.worktrees]
                found = found or any(
                    (top + wanted).startswith(folder + os.sep)
                    for top in tops
                    for folder in (*self.folders, *self.asking_folders)
                )
            self.listing_verdicts[key] = found
        return self.listing_verdicts[key]

    def may_follow_a_link(self, directory, spec, walks, follows_named=True, tests=()):
        """True when reading the paths `spec` names from `directory` can go through a symbolic
        link that matters, or takes in too many files to tell.

        With `walks` the folders below them are looked through too. A link among the named paths
        counts with `follows_named`; any other link counts when it passes all `tests`, each
        (matches the whole path, ignores case, pattern), so with no test every link does.
        """
        base = os.path.join(str(directory), "")
        key = (base, spec, walks, follows_named, tests)
        if key not in self.linked_searches:
            # A `{a,b}` is left to the shell, so what it names is not looked at.
            is_pattern = GLOB_CHARACTERS.search(spec)
            paths = glob.iglob(glob.escape(base) + spec) if is_pattern else [base + spec]
            self.linked_searches[key] = BRACE_GROUP.search(spec) is not None or any(
                self.meets_a_link(base, path, walks, follows_named, tests) for path in paths
            )
        return self.linked_searches[key]

    def meets_a_link(self, base, path, walks, follows_named, tests):
        """Does may_follow_a_link() for one `path` below `base`."""
        relative = os.path.relpath(path, base)
        real_base = os.path.realpath(base)
        # A link on the way to the path is always followed.
        parent = os.path.normpath(os.path.join(real_base, os.path.dirname(relative)))
        if os.path.realpath(os.path.dirname(path)) != parent:
            return True
        # The path as `find` prints it.
        printed = os.path.join(".", "") + relative if path == base + "." else path[len(base) :]
        named = path.rstrip("/")
        if os.path.islink(named):
            # A trailing `/` follows the link whatever the program does.
            return follows_named or named != path or passes(printed, tests)
        return walks and self.holds_a_link(path, printed, tests)

    def holds_a_link(self, path, printed, tests):
        """True when a symbolic link below `path` passes `tests`, or there is too much to tell.

        Folders of dependencies and Git's own have their own cap, unless `path` is in one.
        """
        started = time.monotonic()
        is_inside = not UNCOUNTED_FOLDERS.isdisjoint(printed.split(os.sep))
        for folder, folders, names in os.walk(path):
            below = folder[len(path) :].strip(os.sep)
            count = len(folders) + len(names)
            if is_inside or UNCOUNTED_FOLDERS.isdisjoint(below.split(os.sep)):
                self.searched_files += count
            else:
                self.searched_dependency_files += count
            if (
                self.searched_files > MAX_WALKED_FILES
                or self.searched_dependency_files > MAX_DEPENDENCY_FILES
                or time.monotonic() - started > MAX_WALK_SECONDS
            ):
                return True
            for name in (*folders, *names):
                link = os.path.join(folder, name)
                if os.path.islink(link):
                    if passes(os.path.join(printed, below, name), tests):
                        return True
        return False

    def lists_a_link(self, directory, specs, includes_untracked):
        """True when `git ls-files` run in `directory` for `specs` can print a symbolic link,
        which a writer then writes through, or when Git cannot say."""
        self.load()
        if self.link_queries >= MAX_LINK_QUERIES:
            return True
        self.link_queries += 1
        listing = ["ls-files", "-z"]
        tracked = autonomy.run_git(
            str(directory), [*listing, "-s", "--", *specs], self.git_environment
        )
        # Git's mode of a symbolic link.
        if tracked.returncode or any(
            entry.startswith("120000 ") for entry in tracked.stdout.split("\0")
        ):
            return True
        if not includes_untracked:
            return False
        others = autonomy.run_git(
            str(directory), [*listing, "-o", "--", *specs], self.git_environment
        )
        return bool(others.returncode) or any(
            os.path.islink(os.path.join(str(directory), name))
            for name in others.stdout.split("\0")
            if name
        )

    def worktree_of(self, directory):
        """Returns the root of the clone's worktree that `directory` lies in, or None."""
        self.load()
        key = self.key(str(directory))
        inside = [
            top
            for top in self.worktrees
            if key == self.key(top) or key.startswith(self.key(top) + os.sep)
        ]
        return max(inside, key=len, default=None)

    def asks_about(self, path):
        """True when a write to `path` changes a folder that asks."""
        self.load()
        key = self.key(path)
        # A whole working copy is judged by its own rule.
        if key in self.roots_and_above:
            return False
        return any(
            key == folder or key.startswith(folder + os.sep) or folder.startswith(key + os.sep)
            for folder in self.asking_folders
        )

    def files_inside_folders(self):
        """Returns the files inside the control folders, the clone's own first."""
        if self.walked_files is None:
            self.walked_files = []
            own = self.key(self.project_root) + os.sep
            for control in sorted(self.folders, key=lambda folder: not folder.startswith(own)):
                for folder, _folders, names in os.walk(control):
                    self.walked_files += [os.path.join(folder, name) for name in names]
                    if len(self.walked_files) > MAX_WALKED_FILES:
                        self.walk_was_cut = True
                        return self.walked_files
        return self.walked_files

    def identity(self, path):
        """Returns (device, inode) of the file `path` when it has more than one name, else None."""
        if path not in self.identities:
            try:
                status = os.stat(path)
            except (OSError, ValueError):
                status = None
            is_linked_file = status and stat.S_ISREG(status.st_mode) and status.st_nlink > 1
            self.identities[path] = (status.st_dev, status.st_ino) if is_linked_file else None
        return self.identities[path]

    def is_hard_linked_to_a_control(self, path):
        """True when `path` is another name of a file a control holds."""
        identity = self.identity(path)
        if identity is None:
            return False
        if self.control_identities is None:
            controlled = (*self.files, *self.files_inside_folders())
            self.control_identities = {self.identity(file) for file in controlled}
        return identity in self.control_identities

    def expand(self, templates, common, worktrees, names):
        paths = []
        for template in templates:
            if template.startswith("<worktree>"):
                paths += [template.replace("<worktree>", top) for top in worktrees]
            elif "<name>" in template:
                paths += [
                    template.replace("<common>", common).replace("<name>", name) for name in names
                ]
            else:
                paths.append(template.replace("<common>", common))
        return paths

    def ancestors(self, path):
        """Yields the folders around `path`, nearest first, without the file system's root."""
        parent = os.path.dirname(path)
        while parent != os.path.dirname(parent):
            yield parent
            parent = os.path.dirname(parent)

    def holds(self, path):
        """True when `path` is a local control or lies inside one."""
        self.load()
        key = self.key(path)
        if key in self.files or any(
            key == folder or key.startswith(folder + os.sep) for folder in self.folders
        ):
            return True
        return self.is_hard_linked_to_a_control(path)

    def reaches(self, path):
        """True when writing, moving or deleting `path` changes a local control."""
        return self.holds(path) or self.key(path) in self.leading

    def leads_to_a_control(self, folder):
        """True when `folder` is a local control, lies inside one or is a folder that leads to
        one. A working copy's root and the home folder do not count."""
        return self.reaches(folder) and not self.is_a_top_folder(folder)

    def is_a_top_folder(self, path):
        """True when `path` is a working copy's root or the home folder, or lies around one."""
        self.load()
        return self.key(path) in self.roots_and_above

    def holds_a_name(self, folder, patterns):
        """True when a control below `folder` has a file name one of `patterns` matches."""
        self.load()
        inside = self.key(folder) + os.sep
        return any(
            path.startswith(inside)
            and any(fnmatch.fnmatchcase(os.path.basename(path), pattern) for pattern in patterns)
            and os.path.lexists(path)
            for path in (
                *self.files, *self.folders, *self.leading, *self.files_inside_folders()
            )
        )

    def pattern_key(self, path):
        """Returns the key of the pattern `path`: its folder before the first `*` resolved."""
        self.load()
        segments = path.split(os.sep)
        first = next(
            (index for index, part in enumerate(segments) if GLOB_CHARACTERS.search(part)),
            len(segments),
        )
        start = self.key(os.sep.join(segments[:first]) or os.sep)
        pattern = os.path.join(start, *segments[first:])
        return pattern.casefold() if self.ignores_case else pattern

    def matches_pathspec(self, path):
        """True when Git's pattern `path`, whose `*` also matches `/`, names a control, which
        need not exist: Git can create it."""
        pattern = self.pattern_key(path)
        return any(
            fnmatch.fnmatchcase(candidate, pattern)
            for candidate in (*self.files, *self.folders, *self.leading)
        )

    def reaches_pattern(self, path):
        """True when the shell pattern `path` matches something that leads to or is a control."""
        braced = BRACE_GROUP.search(path) is not None
        pattern = self.pattern_key(BRACE_GROUP.sub("*", path)).split(os.sep)
        for candidate in (*self.files, *self.folders, *self.leading):
            parts = candidate.split(os.sep)
            is_folder = candidate in self.folders
            if len(pattern) < len(parts) or (len(pattern) > len(parts) and not is_folder):
                continue
            if os.path.lexists(candidate) and all(
                # A pattern matches a hidden name only when it starts with the dot itself.
                (braced or not part.startswith(".") or wanted.startswith("."))
                and fnmatch.fnmatchcase(part, wanted)
                for part, wanted in zip(parts, pattern)
            ):
                return True
        return False
