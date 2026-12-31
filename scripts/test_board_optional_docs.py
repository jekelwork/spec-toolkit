"""The text that says a Projects board is optional (spec 020): the root README, the docs that
mention the board, the example `project-context.toml` and the two skills. Each needle
is a plain phrase, compared whitespace-insensitively; the guard test removes each one and expects
the check to name it."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from skill_text_helpers import remove_phrase, squash  # noqa: E402

BOARD_OPTIONAL_TEXTS = {
    "README.md": (
        "creating a Project board only if you ask for one",
        "if you chose a board, set its credential",
        "with the `project` scope, needed only for a Projects board",
        "(board fields only with a board)",
        "a status label that moves on its own",
        "[Projects board](docs/bootstrap.md#optional-a-projects-board)",
    ),
    "docs/bootstrap.md": (
        "and, if you chose one, its Projects board",
        "the `main` ruleset and, with a board, board fields match what the workflows expect",
        "the board, if you choose one",
        "**Board (with a board):**",
        "**Board views (with a board):**",
        "Without a board the command prints `Board: off` and checks only the labels (including "
        "the five status labels), the ruleset, fork approval and, on a public repository, the "
        "Actions policy.",
        "Choose the owner first (below). Then run `python3 scripts/bootstrap.py init "
        "--create-board`, then `python3 scripts/bootstrap.py github --apply`, and set a "
        "credential (below).",
        "Commit the changed `project-context.toml` through a pull request: `check` and the sync "
        "workflows read the copy on the default branch.",
        "the `project` scope, needed only for a Projects board",
        "`missing` blocks the step only when the project has a board",
    ),
    "docs/spec-workflow.md": (
        "With a board, configure `github_project.owner` and `github_project.number`",
        "without a `[github_project]` section there is no board and the syncs write only the "
        "status labels",
    ),
    "docs/roadmap-format.md": (
        "its Phases keep their status label (and, with a board, their cards), which moves to "
        "Backlog",
    ),
    "docs/rule-map.md": (
        "The sync moves the status label of Phase and Epic issues",
    ),
    "project-context.example.toml": (
        "Optional. Leave this section out for a project without a Projects board",
    ),
    ".agents/skills/github-project-tasks/SKILL.md": (
        "If the output has no `github_project`, the project has no board: say so and stop",
    ),
    ".agents/skills/start-work/SKILL.md": (
        "The status sync moves the status label of Phase and Epic issues and, with a board, "
        "their board cards and the planning issue's card.",
    ),
}


def board_optional_errors(texts):
    """What `texts` (path -> file text) lacks of `BOARD_OPTIONAL_TEXTS`."""
    errors = []
    for path, needles in BOARD_OPTIONAL_TEXTS.items():
        flat = squash(texts[path].replace("\n# ", "\n"))
        errors += [f"{path} lacks {n!r}" for n in needles if squash(n) not in flat]
    return errors


def read_texts():
    return {path: (ROOT / path).read_text(encoding="utf-8") for path in BOARD_OPTIONAL_TEXTS}


class BoardOptionalTextTest(unittest.TestCase):
    def test_the_readme_example_and_skills_say_the_board_is_optional(self):
        self.assertEqual([], board_optional_errors(read_texts()))

    def test_each_board_optional_phrase_is_guarded(self):
        texts = read_texts()
        for path, needles in BOARD_OPTIONAL_TEXTS.items():
            for needle in needles:
                with self.subTest(path=path, needle=needle):
                    broken = dict(texts, **{path: remove_phrase(texts[path].replace("\n# ", "\n"), needle)})
                    self.assertIn(f"{path} lacks {needle!r}", board_optional_errors(broken))


if __name__ == "__main__":
    unittest.main()
