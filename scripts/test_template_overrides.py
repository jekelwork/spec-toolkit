"""Keeps the Spec Kit template overrides in step with the core templates.

An override wins over its core template, so a Spec Kit upgrade that changes only the core template
would be silently ignored.
"""

import unittest
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent.parent / ".specify" / "templates"

# Deliberate differences per override: (text in the core template, text in the override).
# The command style ($speckit- or /speckit-) may always differ.
DELIBERATE_TEMPLATE_DIFFERENCES = {
    "spec-template.md": [
        (
            '**Input**: User description: "$ARGUMENTS"\n',
            '**Input**: `ROADMAP.md` entry [NNN]; user description: "$ARGUMENTS"\n'
            "\n"
            "<!--\n"
            "  Replace [NNN] with the three-digit roadmap ID from SPECIFY_FEATURE_DIRECTORY"
            " (specs/NNN-<slug>).\n"
            "  The Repository tools check requires it to name the same entry as the directory"
            " prefix.\n"
            "-->\n",
        ),
    ],
    "tasks-template.md": [
        (
            "Tests are OPTIONAL - only include them if explicitly requested in the feature"
            " specification.",
            "The constitution's quality gate decides. When the constitution or the feature"
            " specification requires automated tests, test tasks are mandatory for every behavior"
            " change and are written before the implementation task they cover. Tests are OPTIONAL"
            " only when neither requires them.",
        ),
    ],
}


def read_template(path):
    return path.read_text(encoding="utf-8").replace("$speckit-", "/speckit-")


class TemplateOverridesTest(unittest.TestCase):
    maxDiff = None

    def test_overrides_match_core_templates_apart_from_deliberate_differences(self):
        overrides = sorted((TEMPLATES / "overrides").glob("*.md"))
        self.assertTrue(overrides, "no template overrides found")
        for override in overrides:
            with self.subTest(override=override.name):
                expected = read_template(TEMPLATES / override.name)
                for core_text, override_text in DELIBERATE_TEMPLATE_DIFFERENCES.get(override.name, []):
                    expected = expected.replace(core_text, override_text)
                self.assertEqual(
                    expected,
                    read_template(override),
                    f"\n.specify/templates/overrides/{override.name} is out of step with"
                    f" .specify/templates/{override.name}. Carry the upstream change over to the"
                    " override, or list a deliberate difference in"
                    " scripts/test_template_overrides.py.",
                )


if __name__ == "__main__":
    unittest.main()
