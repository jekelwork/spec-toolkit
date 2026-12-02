"""Guard tests for the Blast radius rules in AGENTS.md (FR-013, FR-014, FR-016).

AGENTS.md is prose that agents follow, so the two rules must not be dropped or reworded away:
- the filing rule: an agent filing a typed issue writes its Blast radius block with the
  `issue-block` command and `--apply`, choosing the route from the route table and the failures in
  reach from the project's list, not from the type prefix, and escalating to `critical-review`
  when unsure;
- the escalation rule: work with an irreversible failure in reach, or a shared-contract change,
  gets a full plan and a review by an agent on the `critical-review` profile before its branch
  starts.

Each phrase is guarded: `test_every_phrase_is_guarded` removes it and expects the check to fail.
"""

import re
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import blast_radius  # noqa: E402
from skill_text_helpers import doc_anchors, remove_phrase, squash  # noqa: E402

AGENTS = ROOT / "AGENTS.md"
README_ANCHOR = "scripts/README.md#issue-block"
SECTION = "Implementing Tasks from tasks.md"
FILING_LEAD = "An agent filing a typed issue writes its Blast radius block with the command."
ESCALATION_LEAD = "Escalate work that can cause an irreversible failure or changes a shared contract."

# rule -> the phrases that make it up
RULES = {
    "filing": (
        FILING_LEAD,
        "python3 scripts/blast_radius.py issue-block",
        "--files <path>...",
        "--apply",
        "adding `--route <route>` when `project-context.toml` sets a route table",
        "Choose the route from that table",
        "`--in-reach <name>` for each irreversible failure in reach",
        "`--contract-change` for a shared-contract change",
        "the failures in reach from the project's list of irreversible failures",
        "not from the type prefix",
        "when unsure whether a failure is in reach, add it with `--in-reach`",
        "when unsure whether a shared contract changes, add `--contract-change`",
        README_ANCHOR,
    ),
    "escalation": (
        ESCALATION_LEAD,
        "an irreversible failure in reach",
        "a shared-contract change",
        "gets a plan and a review",
        "a `## Plan` section in the issue body",
        "the approach, the files to change, how the change is verified, and how a mistake would be "
        "noticed or undone",
        "a review by an agent on the `critical-review` profile (`code-reviewer` or `security-auditor`)",
        "before its branch starts",
        "and the review's result is posted as a comment on the issue, leaving out unfixed security "
        "findings, which go to the user "
        "(see [Keeping Track Across Sessions](#keeping-track-across-sessions))",
        "For a shared-contract change, first suggest a roadmap entry (see the **Roadmap.** rule in "
        "[Non-Negotiable Guidance](#non-negotiable-guidance))",
        "if the user keeps the typed issue, it gets the `## Plan` section",
    ),
}


def section(text):
    match = re.search(rf"^### {re.escape(SECTION)}\n(.*?)(?=^##+ |\Z)", text, re.M | re.S)
    if not match:
        raise AssertionError(f'AGENTS.md has no "### {SECTION}" section')
    return match.group(1)


def bullet(text, lead):
    """The bullet of the section that starts with the bold lead sentence."""
    for item in re.split(r"\n(?=- )", section(text)):
        if item.startswith(f"- **{lead}**"):
            return item
    return ""


def check_rules(text):
    errors = []
    for name, lead in (("filing", FILING_LEAD), ("escalation", ESCALATION_LEAD)):
        flat = squash(bullet(text, lead))
        if not flat:
            errors.append(f"AGENTS.md has no {name} bullet that starts with {lead!r}")
            continue
        errors += [f"the {name} rule lacks {p!r}" for p in RULES[name] if squash(p) not in flat]
    return errors


class BlastRadiusRulesTest(unittest.TestCase):
    def setUp(self):
        self.text = AGENTS.read_text(encoding="utf-8")

    def test_the_rules_are_in_agents_md(self):
        self.assertEqual([], check_rules(self.text))

    def test_the_rules_sit_next_to_the_typed_issue_rule(self):
        items = [i.split("**")[1] for i in re.split(r"\n(?=- )", section(self.text))
                 if i.startswith("- **")]
        start = next(n for n, lead in enumerate(items) if lead.startswith("Do not invent"))
        self.assertEqual(FILING_LEAD, items[start + 1])
        self.assertEqual(ESCALATION_LEAD, items[start + 2])

    def test_every_phrase_is_guarded(self):
        for name, phrases in RULES.items():
            for phrase in phrases:
                with self.subTest(rule=name, phrase=phrase):
                    broken = remove_phrase(self.text, phrase)
                    self.assertTrue(check_rules(broken), phrase)

    def test_the_escalation_rule_does_not_ask_for_a_full_plan(self):
        # chores may skip the full Spec Kit flow, so the rule asks for a plan, not a full one
        self.assertNotIn("full plan", bullet(self.text, ESCALATION_LEAD))

    def test_a_missing_rule_is_reported(self):
        for lead in (FILING_LEAD, ESCALATION_LEAD):
            broken = remove_phrase(self.text, f"- **{lead}**")
            self.assertTrue(check_rules(broken), lead)

    def test_the_command_and_options_exist(self):
        self.assertTrue((ROOT / "scripts" / "blast_radius.py").is_file())
        parser = blast_radius.build_parser()
        # the parser accepts the command exactly as the rule writes it
        args = parser.parse_args(["issue-block", "1", "--route", "r", "--files", "a.py",
                                  "--in-reach", "x", "--contract-change", "--apply"])
        self.assertEqual("issue-block", args.command)
        self.assertTrue(args.apply)
        self.assertEqual(["x"], args.in_reach)
        self.assertTrue(args.contract_change)

    def test_the_anchor_the_rule_links_exists(self):
        path, _, anchor = README_ANCHOR.partition("#")
        readme = (ROOT / path).read_text(encoding="utf-8")
        self.assertIn(anchor, doc_anchors(readme))

    def test_the_anchors_the_escalation_rule_links_exist(self):
        found = doc_anchors(self.text)
        for anchor in ("non-negotiable-guidance", "keeping-track-across-sessions"):
            self.assertIn(anchor, found)
            self.assertIn(f"(#{anchor})", bullet(self.text, ESCALATION_LEAD))
        self.assertIn("- **Roadmap.**", self.text)

    def test_the_named_profile_and_route_table_exist(self):
        agents = tomllib.loads((ROOT / "agent-definitions" / "agents.toml").read_text("utf-8"))
        self.assertIn("critical-review", agents["profiles"])
        for name in ("code-reviewer", "security-auditor"):
            self.assertEqual("critical-review", agents["agents"][name], name)
        example = tomllib.loads((ROOT / "project-context.example.toml").read_text("utf-8"))
        self.assertIn("routes", example["blast_radius"])
        self.assertIn("irreversible_failures", example["blast_radius"])


if __name__ == "__main__":
    unittest.main()
