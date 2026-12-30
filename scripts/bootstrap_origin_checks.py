"""Whether `origin` names the repository that `gh` uses: the checks that stop a bootstrap step which
would read from one repository and write to another.
"""

import shlex

from bootstrap_steps import make_action, make_step
import display_text
import gh_git
import project_context
import sync_task_issues

# Titles of the stop for an `origin` that names another repository than the one `gh` uses, with
# `{origin}` and `{target}`: one per step, shared by `start` and the detection below.
MISMATCH_ISSUE = "git would use {origin} but gh would use {target}"
MISMATCH_PR = ("the branch would be pushed to {origin} but the pull request would open on "
               "{target}")


def repository_mismatch(origin, target, mismatch):
    """The stop (`{"title", "text", "command"}`) for an origin naming another repository."""
    return {"title": mismatch.format(origin=origin, target=target),
            "text": "Both must name the same repository: make gh use the origin remote's.",
            "command": f"gh repo set-default {shlex.quote(origin)}"}


class OriginReads:
    """What git says about `origin`, read lazily and once: the fetch URL as `(owner, name)` or
    None, and (when `pushes` is given) the list of push URLs, each `(owner, name)` or None.

    `stop` is the one check behind `start`'s stop and the `performable` flag of the steps that
    use git against `origin` and `gh` on a repository (research D4: performable only when
    `--confirm` would act)."""

    def __init__(self, fetch, pushes=None):
        self._readers = {"fetch": fetch, "pushes": pushes}
        self._read = {}

    def _get(self, name):
        if name not in self._read:
            reader = self._readers[name]
            self._read[name] = reader() if reader is not None else None
        return self._read[name]

    def fetch(self):
        return self._get("fetch")

    def pushes(self):
        return self._get("pushes")

    def stop(self, target, mismatch, push=False):
        """None when origin (and, with `push`, every push URL) names `target`, else the stop.
        `target` is the repository `gh` uses; `mismatch` is the title for another repository.
        An unset push URL reads as the fetch URL, so it behaves as without `push`."""
        remote = self.fetch()
        if remote is None:
            return {"title": "the origin remote is not a GitHub repository",
                    "text": "Point origin at the GitHub repository, keeping your SSH alias if you "
                            "use one (`git remote set-url origin <url>`).",
                    "command": "git remote -v"}
        origin = "/".join(remote)
        if origin.casefold() != target.casefold():
            return repository_mismatch(origin, target, mismatch)
        pushes = self.pushes() if push else None
        if pushes is None:
            return None
        for pushed in pushes:
            if pushed is None:
                return {"title": "the push URL of origin is not a GitHub repository",
                        "text": "Point every push URL at the GitHub repository, or remove it "
                                "(`git remote set-url --push origin <url>`).",
                        "command": "git remote get-url --push --all origin"}
            if "/".join(pushed).casefold() != target.casefold():
                return {"title": f"the push URL of origin names {'/'.join(pushed)} but gh "
                                 f"would use {target}",
                        "text": "Point every push URL at the same repository, or remove it "
                                "(`git remote set-url --push origin <url>`).",
                        "command": "git remote get-url --push --all origin"}
        return None


# the pattern the sync's `origin_repo` applies to `remote.origin.url`: one definition for both
ORIGIN_URL = sync_task_issues.ORIGIN_URL
MISMATCH_SYNC = "the dry run reads {origin} but the apply would run on {target}"


# the one implementation lives in `project_context`, which the sync script shares
mask_url_credentials = project_context.mask_url_credentials


def origin_url_stop(root, repo, mismatch):
    """The first sync's stop for `origin`, shared by `start` and detection. The dry run reads
    `remote.origin.url` itself with the sync's narrower `ORIGIN_URL`: a stop reason
    (`{"title", "text", "command"}`) when origin is not in a form that pattern reads, or names
    another repository than `repo` (the one `gh` uses); None when they agree. `mismatch` is the
    title for the second case, with `{origin}` and `{target}`. Raises `CommandError` when the
    URL cannot be read."""
    url = gh_git.run_git("config", "--get", "remote.origin.url", cwd=root).stdout.strip()
    found = ORIGIN_URL.match(url)
    if not found:
        ssh = url.startswith(("ssh://", "git@"))  # keep the kind of URL the user has
        suggested = f"git@github.com:{repo}.git" if ssh else f"https://github.com/{repo}.git"
        return {"title": f"the origin remote URL is not in a supported form: "
                         f"{display_text.quoted_line(mask_url_credentials(url))}",
                "text": "Point origin at the GitHub repository, as https://github.com/<owner>/"
                        "<repo>.git or git@github.com:<owner>/<repo>.git.",
                "command": "git remote set-url origin " + shlex.quote(suggested)}
    origin = f"{found.group(1)}/{found.group(2)}"
    if origin.casefold() == repo.casefold():
        return None
    return repository_mismatch(origin, repo, mismatch)


def origin_stop(origin, repo, mismatch, push=False):
    """The stop `start --confirm` would show for `origin` (None without `origin` reads, or when
    it agrees with `repo`): detection and `start` share `OriginReads.stop`."""
    return None if origin is None else origin.stop(repo, mismatch, push=push)


def stopped_step(step_id, title, reason, doc, details):
    """A todo that `start --confirm` would stop on, with the stop's own title and command."""
    return make_step(step_id, "todo", f"{title}; {reason['title']}",
                     action=make_action(reason["text"], reason["command"], doc), details=details)
