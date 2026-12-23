"""Guards lefthook.yml settings that keep the Git hooks from failing open."""

import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEFTHOOK_YML = ROOT / "lefthook.yml"
LEFTHOOK_SCHEMA = ROOT / "node_modules" / "lefthook" / "schema.json"


def schema_keys(path):
    """Top-level configuration keys the installed lefthook's schema.json knows.

    Only the root object's properties count (followed through a root `$ref` into `$defs`), so a key
    of the same name nested under a command or job cannot make the check pass.
    """
    schema = json.loads(path.read_text(encoding="utf-8"))
    root = schema
    ref = schema.get("$ref", "")
    if ref.startswith("#/$defs/"):
        root = schema.get("$defs", {}).get(ref.removeprefix("#/$defs/"), {})
    return set(schema.get("properties", {})) | set(root.get("properties", {}))


class LefthookConfigTest(unittest.TestCase):
    def setUp(self):
        self.text = LEFTHOOK_YML.read_text(encoding="utf-8")

    def test_hooks_fail_when_lefthook_is_missing(self):
        # Without this setting the generated hook prints "Can't find lefthook in PATH" and exits 0,
        # so a commit goes through without the secret scan (for example in a worktree with no
        # node_modules). With it, the hook exits 1 and the commit is refused.
        self.assertRegex(self.text, r"(?m)^assert_lefthook_installed: true[ \t]*(#.*)?$")

    def test_the_pre_commit_prettier_glob_covers_yaml_and_json(self):
        self.assertRegex(self.text, r"glob: '\*\.\{yml,yaml,json\}'")

    @unittest.skipUnless(LEFTHOOK_SCHEMA.exists(), "lefthook is not installed (run pnpm install)")
    def test_installed_lefthook_knows_the_setting(self):
        # An older lefthook ignores unknown keys silently, so the hooks would fail open again.
        self.assertIn("assert_lefthook_installed", schema_keys(LEFTHOOK_SCHEMA))

    def test_schema_keys_reads_only_top_level_keys(self):
        # The guard above must be able to fail: a key that exists only on a nested definition does
        # not count, while a top-level one (directly or through the root $ref) does.
        key = {"assert_lefthook_installed": {}}
        nested_only = {"properties": {"colors": {}}, "$defs": {"Command": {"properties": key}}}
        through_ref = {"$ref": "#/$defs/Config", "$defs": {"Config": {"properties": key}}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "schema.json"
            path.write_text(json.dumps(nested_only))
            self.assertEqual(schema_keys(path), {"colors"})
            path.write_text(json.dumps(through_ref))
            self.assertIn("assert_lefthook_installed", schema_keys(path))


class YamlAndJsonFormatCheckTest(unittest.TestCase):
    def test_prettierignore_leaves_out_the_spec_kit_json(self):
        lines = (ROOT / ".prettierignore").read_text(encoding="utf-8").splitlines()
        for entry in (".specify/integration.json", ".specify/init-options.json",
                      ".specify/integrations/*.json"):
            with self.subTest(entry=entry):
                self.assertIn(entry, lines)

    def test_the_toolkit_workflow_has_the_format_job(self):
        text = (ROOT / ".github" / "workflows" / "toolkit.yml").read_text(encoding="utf-8")
        self.assertIn("\n    name: YAML and JSON format\n", text)
        job = re.split(r"\n  [a-z-]+:\n", text.split("\n    name: YAML and JSON format\n")[1])[0]
        self.assertIn("permissions:\n      contents: read", job)
        self.assertIn("pnpm install --frozen-lockfile --ignore-scripts", job)
        self.assertIn("pnpm exec prettier --check", job)
        self.assertIn("git ls-files -z '*.yml' '*.yaml' '*.json'", job)

    def test_the_format_job_takes_the_pnpm_version_from_package_json(self):
        text = (ROOT / ".github" / "workflows" / "toolkit.yml").read_text(encoding="utf-8")
        job = re.split(r"\n  [a-z-]+:\n", text.split("\n    name: YAML and JSON format\n")[1])[0]
        setup = re.search(r"- uses: pnpm/action-setup@([0-9a-f]+) # v\S+\n((?:        .*\n)*)", job)
        self.assertIsNotNone(setup, "the format job sets up pnpm with pnpm/action-setup")
        self.assertEqual(40, len(setup.group(1)), "pnpm/action-setup is pinned to a full commit SHA")
        self.assertNotIn("version:", setup.group(2),
                         "pnpm/action-setup reads the version from packageManager in package.json")

    def test_the_pre_commit_hook_runs_prettier_without_pnpm_on_the_path(self):
        text = (ROOT / "lefthook.yml").read_text(encoding="utf-8")
        self.assertIn("node_modules/.bin/prettier --log-level warn --write {staged_files}", text)

    def test_the_pre_commit_hook_says_to_run_pnpm_install_when_prettier_is_missing(self):
        text = (ROOT / "lefthook.yml").read_text(encoding="utf-8")
        self.assertIn("Prettier is not installed in this checkout: run pnpm install here.", text)


if __name__ == "__main__":
    unittest.main()
