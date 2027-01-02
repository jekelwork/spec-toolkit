"""Tests for the named risks of the autonomy hooks (research R4, FR-028): what each mode answers
for a noted risk and for a call without one, and the words of the ask."""

from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomy  # noqa: E402
import autonomy_call_notes  # noqa: E402
import autonomy_git_classes  # noqa: E402
import autonomy_merge_gate  # noqa: E402
import autonomy_tool_classes  # noqa: E402

# Imported as a module, so that its test cases do not run a second time from here.
import test_autonomy_hooks as hook_tests  # noqa: E402

FORCE_PUSHES = "force-pushes"
SKIPS_HOOKS = "skips the Git hooks (--no-verify)"
PUSHES_TAGS = "pushes every tag (--tags)"
# Weakening, but only tried out, so no rule notes a risk for it.
TRIED_OUT_FORCE_PUSH = "git push --force --dry-run"
KNOWN_COMMAND = "git -C /no/such/folder log"
UNCLASSIFIED_COMMAND = "git frobnicate"
STATUS = " (python3 scripts/autonomy.py status)."


class NotedRiskTestCase(hook_tests.HookDecisionTestCase):
    def note_while_classifying(self, *risks):
        """Makes the classifier note `risks` beside the classes it gives, as a rule would."""
        classify = autonomy_tool_classes.classify_tool_call

        def classify_and_note(agent, call, project_root):
            classes = classify(agent, call, project_root)
            for risk in risks:
                autonomy_call_notes.note_risk(risk)
            return classes

        patcher = mock.patch.object(
            autonomy_tool_classes, "classify_tool_call", classify_and_note
        )
        patcher.start()
        self.addCleanup(patcher.stop)


class NotedRiskDecisionTest(NotedRiskTestCase):
    def test_yolo_asks_for_a_noted_risk_and_names_it(self):
        self.set_mode("yolo")
        self.note_while_classifying(FORCE_PUSHES)

        answer = self.decision("claude", "git push")

        self.assertEqual(
            answer,
            (
                "ask",
                "yolo mode: the person's approval is needed, because this call force-pushes"
                + STATUS,
            ),
        )

    def test_two_risks_are_joined_with_and_and_each_is_named_once(self):
        self.set_mode("yolo")
        self.note_while_classifying(FORCE_PUSHES, SKIPS_HOOKS, FORCE_PUSHES)

        _decision, reason = self.decision("claude", "git push")

        self.assertEqual(
            reason,
            "yolo mode: the person's approval is needed, because this call force-pushes and "
            "skips the Git hooks (--no-verify)" + STATUS,
        )

    def test_three_risks_are_joined_with_a_comma_and_and(self):
        self.set_mode("yolo")
        self.note_while_classifying(FORCE_PUSHES, SKIPS_HOOKS, PUSHES_TAGS)

        _decision, reason = self.decision("claude", "git push")

        self.assertEqual(
            reason,
            "yolo mode: the person's approval is needed, because this call force-pushes, skips "
            "the Git hooks (--no-verify) and pushes every tag (--tags)" + STATUS,
        )

    def test_the_reason_names_the_actions_to_approve_before_the_risk(self):
        self.set_mode("guarded")
        self.note_while_classifying(FORCE_PUSHES)

        _decision, reason = self.decision(
            "claude", f"git commit -m x && {TRIED_OUT_FORCE_PUSH}"
        )

        self.assertEqual(
            reason,
            "guarded mode: the person's approval is needed to commit and push, and because this "
            "call force-pushes" + STATUS,
        )

    def test_auto_names_the_risk_of_a_call_it_asks_about(self):
        self.set_mode("auto")
        self.note_while_classifying(FORCE_PUSHES)

        _decision, reason = self.decision("claude", KNOWN_COMMAND)

        self.assertEqual(
            reason,
            "auto mode: the person's approval is needed, because this call force-pushes" + STATUS,
        )

    def test_a_risk_alone_does_not_ask_below_yolo(self):
        self.set_mode("auto")
        self.note_while_classifying(SKIPS_HOOKS)

        self.assert_decisions("allow", "claude", "git commit -m x")

    def test_codex_is_told_to_ask_the_person_about_a_noted_risk(self):
        self.set_mode("yolo")
        self.note_while_classifying(FORCE_PUSHES)

        decision, reason = self.decision("codex", "git push")

        self.assertEqual(decision, "deny")
        self.assertIn("their approval is needed, because this call force-pushes", reason)

    def test_a_deny_still_wins_over_a_noted_risk(self):
        self.set_mode("yolo")
        self.note_while_classifying(FORCE_PUSHES)

        self.assert_decisions("deny", "claude", "git push", agent_id="a0")

    def test_a_merge_with_a_noted_risk_asks_without_the_merge_check(self):
        self.set_mode("yolo")
        self.note_while_classifying(FORCE_PUSHES)

        with mock.patch.object(autonomy_merge_gate, "merge_refusal") as merge_check:
            decision, reason = self.decision("claude", hook_tests.MERGE_COMMAND)

        self.assertEqual((decision, merge_check.call_count), ("ask", 0), reason)
        self.assertIn("to merge, and because this call force-pushes", reason)

    def test_a_noted_risk_does_not_last_to_the_next_call(self):
        self.set_mode("yolo")
        autonomy_call_notes.note_risk(FORCE_PUSHES)

        self.assert_decisions("allow", "claude", "git push")


class CallWithoutRiskDecisionTest(hook_tests.HookDecisionTestCase):
    def test_yolo_does_not_ask_about_a_call_without_a_noted_risk(self):
        self.set_mode("yolo")

        for agent in hook_tests.AGENTS:
            self.assert_decisions(
                "allow", agent, TRIED_OUT_FORCE_PUSH, KNOWN_COMMAND, UNCLASSIFIED_COMMAND
            )

    def test_yolo_names_only_the_action_when_a_call_without_a_risk_also_merges(self):
        self.set_mode("yolo")

        for command in (TRIED_OUT_FORCE_PUSH, KNOWN_COMMAND, UNCLASSIFIED_COMMAND):
            with self.subTest(command=command):
                self.assertEqual(
                    self.decision("claude", f"{hook_tests.MERGE_COMMAND} && {command}"),
                    ("ask", "yolo mode: the person's approval is needed to merge" + STATUS),
                )

    def test_guarded_and_auto_ask_about_a_known_call_in_the_words_of_an_unclassified_one(self):
        for mode in ("guarded", "auto"):
            self.set_mode(mode)
            for command in (KNOWN_COMMAND, UNCLASSIFIED_COMMAND):
                with self.subTest(mode=mode, command=command):
                    self.assertEqual(
                        self.decision("claude", command),
                        (
                            "ask",
                            f"{mode} mode: the person's approval is needed for a call the hook "
                            "cannot tell is safe" + STATUS,
                        ),
                    )

    def test_guarded_and_auto_ask_about_a_weakening_call_in_its_own_words(self):
        for mode in ("guarded", "auto"):
            self.set_mode(mode)

            decision, reason = self.decision("claude", f"{KNOWN_COMMAND} && {TRIED_OUT_FORCE_PUSH}")

            self.assertEqual(decision, "ask")
            self.assertIn("for a command that skips or weakens a check", reason)


HOOKS_PATH = "uses other Git hooks (core.hooksPath)"
EVERY_BRANCH = "pushes every branch (--all)"
MIRRORS = "mirrors to the remote (--mirror)"
PRUNES = "deletes branches on the remote (--prune)"
MATCHING = "pushes every matching branch (:)"


def changes_hooks_by(variable):
    return f"turns off or changes Git hooks ({variable})"


def to_branch(name):
    return f"pushes to {name}, which is not the current branch"


def deletes(name):
    return f"deletes a branch on the remote ({name})"


def through(key):
    return f"can push another branch through the Git setting {key}"


class RiskTestCase(hook_tests.ClassifierTestCase):
    """Reads the noted risks of a command run in a project whose current branch is `topic`."""

    def risks_of(self, command):
        self.classify_tool("Bash", {"command": command})
        return list(autonomy_call_notes.CALL_NOTES.risks)

    def assert_risks(self, risks, *commands):
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(self.risks_of(command), list(risks))


class SkippedHookRiskTest(RiskTestCase):
    def test_no_verify_and_n_skip_the_git_hooks(self):
        self.assert_risks(
            [SKIPS_HOOKS],
            "git commit --no-verify -m x",
            "git commit --no-veri -m x",
            "git commit -n -m x",
            "git commit -anm x",
            "git merge --no-verify side",
            "git rebase --no-verify main",
            "git am -n patch",
            "git am -3n patch",
            "git push --no-verify",
            "git push --no-verif origin topic",
            "git -C /no/such/folder commit -n -m x",
        )

    def test_n_of_other_commands_and_an_ambiguous_option_note_nothing(self):
        self.assert_risks(
            [],
            "git commit -m -n",
            "git commit --no-ver -m x",
            "git merge -n side",
            "git am -C3 patch",
            "git am -- -n",
            "git push --no-ver",
        )

    def test_git_am_n_stays_a_commit(self):
        self.assert_command_classes(hook_tests.COMMIT, "git am -n patch")

    def test_a_variable_that_turns_off_or_changes_the_hooks(self):
        for command, variable in (
            ("LEFTHOOK=0 git commit -m x", "LEFTHOOK"),
            ("LEFTHOOK=false make build", "LEFTHOOK"),
            ("export LEFTHOOK_EXCLUDE=lint", "LEFTHOOK_EXCLUDE"),
            ("env LEFTHOOK_CONFIG=other.yml git push", "LEFTHOOK_CONFIG"),
            ("HUSKY=0 git commit -m x", "HUSKY"),
            ("SKIP=lint git commit -m x", "SKIP"),
        ):
            self.assert_risks([changes_hooks_by(variable)], command)

    def test_a_variable_that_leaves_the_hooks_notes_nothing(self):
        self.assert_risks(
            [],
            "LEFTHOOK=1 git commit -m x",
            "HUSKY=1 git commit -m x",
            "SKIP= git commit -m x",
            "SKIP=lint make build",
        )

    def test_other_git_hooks_through_an_override(self):
        self.assert_risks(
            [HOOKS_PATH],
            "git -c core.hooksPath=/dev/null log",
            "git --config-env=core.hooksPath=HOOKS log",
        )
        # These variables are unclassified as well, so the setting also counts as a named control.
        self.assert_risks(
            [
                HOOKS_PATH,
                "cannot be read by the hook and names a local control (core.hooksPath)",
            ],
            "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=x git log",
            "GIT_CONFIG_PARAMETERS=\"'core.hooksPath'='x'\" git log",
        )
        self.assert_risks([], "git -c color.ui=never log", "GIT_CONFIG_KEY_0=user.name git log")


class PushRiskTest(RiskTestCase):
    def test_options_of_a_push(self):
        for risk, options in (
            (FORCE_PUSHES, ("-f", "-qf", "--force", "--force-with-lease=topic", "--force-w")),
            (EVERY_BRANCH, ("--all", "--al", "--branches")),
            (PUSHES_TAGS, ("--tags", "--ta")),
            (MIRRORS, ("--mirror", "--mir")),
            (PRUNES, ("--prune", "--pru")),
        ):
            self.assert_risks([risk], *(f"git push {option}" for option in options))

    def test_an_ambiguous_or_unknown_option_notes_nothing(self):
        self.assert_risks([], "git push --forc", "git push --pr", "git push --frob")

    def test_every_short_letter_of_a_bundle_is_read(self):
        self.assert_risks([FORCE_PUSHES, deletes("side")], "git push -df origin side")

    def test_a_push_that_is_only_tried_out_notes_nothing(self):
        self.assert_risks(
            [],
            "git push -n --force origin +main",
            "git push --dry-run --all --no-verify",
            "git push -nf origin :main",
            "git push --dry --mirror",
        )

    def test_a_push_to_the_current_branch_notes_nothing(self):
        self.assert_risks(
            [],
            "git push",
            "git push origin topic",
            "git push origin HEAD",
            "git push -u origin HEAD:refs/heads/topic",
            "git push --push-opt main origin topic",
            "git push --recurse-submodules check origin topic",
        )

    def test_a_push_to_another_branch_names_it(self):
        self.assert_risks(
            [to_branch("main")],
            "git push origin main",
            "git push origin HEAD:refs/heads/main",
            "git -C . push origin main",
        )
        self.assert_risks([to_branch("main"), to_branch("side")], "git push origin main side")

    def test_a_plus_and_an_empty_source_are_read_in_an_unknown_folder(self):
        self.assert_risks([FORCE_PUSHES], 'cd "$FOLDER" && git push origin +topic')
        self.assert_risks([deletes("main")], 'cd "$FOLDER" && git push origin :main')
        self.assert_risks([], 'cd "$FOLDER" && git push origin main')

    def test_a_plus_to_another_branch_notes_both_risks(self):
        self.assert_risks([FORCE_PUSHES, to_branch("main")], "git push origin +main")

    def test_a_deleted_branch_is_named(self):
        self.assert_risks(
            [deletes("main")],
            "git push origin :main",
            "git push origin :refs/heads/main",
            "git push --delete origin main",
            "git push -d origin main",
            "git push --del origin main",
        )
        self.assert_risks([deletes("topic")], "git push origin :topic")

    def test_a_tag_is_not_called_a_branch(self):
        self.assert_risks(
            ["pushes the tag v1"],
            "git push origin tag v1",
            "git push origin refs/tags/v1",
            "git push origin HEAD:refs/tags/v1",
        )
        self.assert_risks(
            ["pushes a tag"],
            'git push origin tag "v$VERSION"',
            "git push origin tag v$(cat VERSION)",
            'git push origin "refs/tags/v$VERSION"',
            "git push origin tag",
            "git push origin tag {v1,v2}",
            "git tag | xargs -I{} git push origin tag {}",
        )
        self.assert_risks(["pushes the tag v1"], 'cd "$FOLDER" && git push origin tag v1')
        self.assert_risks(
            ["deletes a tag on the remote (v1)"],
            "git push origin :refs/tags/v1",
            "git push --delete origin tag v1",
        )

    def test_a_refspec_with_a_star_pushes_all_that_match(self):
        self.assert_risks(
            ["pushes every branch or tag that matches refs/heads/*"],
            "git push origin 'refs/heads/*:refs/heads/*'",
            "git push origin refs/heads/*",
        )

    def test_a_lone_colon_pushes_the_matching_branches(self):
        self.assert_risks([MATCHING], "git push origin :")

    def test_the_words_hold_no_url_and_no_variable(self):
        secret = "https://user:token-value@example.com/r.git"

        risks = self.risks_of(f"git push --repo=origin {secret}")

        self.assertNotIn("token-value", " ".join(risks))
        self.assert_risks([], "git push origin $BRANCH")
        self.assert_risks([FORCE_PUSHES], "git push origin +$BRANCH")

    def test_a_repository_that_is_not_there_yet_has_no_current_branch(self):
        self.assert_risks([], "cd / && git push origin main")

    def test_a_detached_head_is_on_no_branch(self):
        self.make_own_project()
        self.git(self.project, "switch", "--quiet", "--detach")

        self.assert_risks([to_branch("topic")], "git push origin topic")

    def test_a_push_setting_that_sends_another_branch_is_named(self):
        self.make_own_project()
        # A remote's name can hold a login, so the words leave it out.
        for key, value, shown in (
            ("push.default", "matching", "push.default"),
            ("remote.origin.push", "refs/heads/*", "remote.\u2026.push"),
            ("remote.origin.mirror", "true", "remote.\u2026.mirror"),
        ):
            self.git(self.project, "config", key, value)

            self.assert_risks([through(shown)], "git push", "git push origin")

            self.git(self.project, "config", "--unset", key)

    def test_a_push_setting_that_cannot_send_another_branch_notes_nothing(self):
        self.make_own_project()
        self.git(self.project, "config", "push.default", "nothing")
        self.git(self.project, "config", "remote.origin.mirror", "false")
        self.git(self.project, "config", "remote.other.push", "refs/heads/*")

        self.assert_risks([], "git push origin")

    def test_the_settings_count_after_a_switch_the_hooks_cannot_follow(self):
        self.make_own_project()
        self.git(self.project, "config", "push.default", "matching")

        self.assert_risks([through("push.default")], "git checkout - && git push")


class SwitchedBranchRiskTest(RiskTestCase):
    def setUp(self):
        super().setUp()
        self.make_own_project()
        self.git(self.project, "branch", "side")
        self.git(self.project, "update-ref", "refs/remotes/origin/theirs", "HEAD")

    def test_a_later_push_is_compared_with_the_branch_switched_to(self):
        for switch in ("git checkout side", "git switch -q side", "git switch -c side"):
            self.assert_risks([], f"{switch} && git push origin side")
            self.assert_risks([to_branch("topic")], f"{switch} && git push origin topic")

    def test_a_branch_of_a_remote_can_be_switched_to(self):
        self.assert_risks([], "git switch theirs && git push origin theirs")
        self.assert_risks([to_branch("topic")], "git switch theirs && git push origin topic")

    def test_a_restored_path_keeps_the_current_branch(self):
        (self.project / "notes.txt").write_text("x", encoding="utf-8")

        for switch in ("git checkout .", "git checkout notes.txt", "git checkout -- side"):
            self.assert_risks([to_branch("main")], f"{switch} && git push origin main")
            self.assert_risks([], f"{switch} && git push origin topic")

    def test_a_checkout_of_head_keeps_the_current_branch(self):
        for switch in ("git checkout HEAD", "git checkout -q @"):
            self.assert_risks([to_branch("main")], f"{switch} && git push origin main")
            self.assert_risks([], f"{switch} && git push origin topic")

    def test_a_push_after_a_rename_is_compared_with_the_new_name(self):
        for rename in ("git branch -m topic new", "git branch -M topic new"):
            self.assert_risks([], f"{rename} && git push origin new")
            self.assert_risks([to_branch("topic")], f"{rename} && git push origin topic")

    def test_a_rename_or_copy_of_another_branch_keeps_the_current_one(self):
        for command in ("git branch -m side new", "git branch -c topic new"):
            self.assert_risks([to_branch("new")], f"{command} && git push origin new")
            self.assert_risks([], f"{command} && git push origin topic")

    def test_the_class_of_a_push_after_a_rename_stays_weakening(self):
        self.assert_command_classes(
            hook_tests.PUSH | hook_tests.WEAKENING,
            "git branch -m topic new && git push origin new",
        )

    def test_after_another_switch_the_branch_is_unknown(self):
        for switch in (
            "git checkout -",
            "git checkout --detach side",
            "git checkout no-such-name",
            "git checkout side notes.txt",
            "git checkout $BRANCH",
            "git branch -m other",
        ):
            self.assert_risks([], f"{switch} && git push origin main")

    def test_a_switch_in_another_repository_keeps_the_current_branch(self):
        other = self.make_repository("other")
        self.git(other, "commit", "--quiet", "--allow-empty", "-m", "First")

        for switch in (
            f"git -C {other} checkout -q -b new",
            f"git -C {other} checkout -",
            f"git -C {other} branch -m main new",
            f"git -C {other} branch -m new",
            f"cd {other} && git switch -c new && cd {self.project}",
        ):
            with self.subTest(switch=switch):
                self.assertIn(to_branch("main"), self.risks_of(f"{switch} && git push origin main"))
                self.assertNotIn(
                    to_branch("topic"), self.risks_of(f"{switch} && git push origin topic")
                )

    def test_a_switch_counts_in_every_folder_of_the_working_copy(self):
        (self.project / "docs").mkdir()

        self.assert_risks([], "git switch -c new && cd docs && git push origin new")
        self.assert_risks(
            [to_branch("topic")], "git -C docs switch -c new && git push origin topic"
        )

    def test_after_a_switch_in_an_unknown_folder_no_branch_is_known(self):
        self.assert_risks([], '(cd "$FOLDER" && git switch side) && git push origin main')
        self.assert_risks(
            [to_branch("main")],
            '(cd "$FOLDER" && git switch -) ; git switch side && git push origin main',
        )

    def test_a_switch_in_a_repository_that_a_variable_names_keeps_the_current_branch(self):
        self.assert_risks(
            [to_branch("main")], 'git --git-dir="$FOLDER" switch side && git push origin main'
        )

    def test_switches_in_other_folders_leave_the_lookups_for_the_push(self):
        folders = [self.make_repository(f"other{number}") for number in range(4)]
        switches = " && ".join(f"git -C {folder} switch main" for folder in folders)

        self.assertIn(to_branch("main"), self.risks_of(f"{switches} && git push origin main"))

    def test_the_lookups_of_repositories_have_a_limit_of_their_own(self):
        switches = " && ".join(f"git -C d{number} switch -c new" for number in range(40))

        lookups = self.lookups_of(switches, "--absolute-git-dir")

        self.assertLessEqual(len(lookups), autonomy_git_classes.MAX_RISK_LOOKUPS)

    def test_the_class_of_a_push_after_a_switch_stays_unclassified(self):
        self.assertEqual(
            self.classify_tool("Bash", {"command": "git checkout side && git push origin main"}),
            hook_tests.PUSH | hook_tests.UNCLASSIFIED,
        )

    def test_risk_lookups_have_a_limit_and_add_no_class(self):
        switches = " && ".join(f"git checkout n{number}" for number in range(40))

        self.assert_command_classes(set(), switches)
        self.assertLessEqual(
            len(self.lookups_of(switches, "for-each-ref")), autonomy_git_classes.MAX_RISK_LOOKUPS
        )

    def lookups_of(self, command, word):
        """Returns the arguments of the Git queries with `word` that classifying `command` runs."""
        with mock.patch.object(autonomy, "run_git", wraps=autonomy.run_git) as run_git:
            self.classify_tool("Bash", {"command": command})
        return [call.args[1] for call in run_git.call_args_list if word in call.args[1]]


class CheckRiskDecisionTest(hook_tests.HookDecisionTestCase):
    """The project of these tests is on branch `main`."""

    CASES = (
        ("git commit --no-verify -m x", SKIPS_HOOKS),
        ("git am -n patch", SKIPS_HOOKS),
        ("LEFTHOOK=0 git commit -m x", changes_hooks_by("LEFTHOOK")),
        ("git -c core.hooksPath=/dev/null commit -m x", HOOKS_PATH),
        ("git push --force", FORCE_PUSHES),
        ("git push origin side", to_branch("side")),
        ("git push --all", EVERY_BRANCH),
        ("git push --tags", PUSHES_TAGS),
        ("git push --mirror", MIRRORS),
        ("git push --prune", PRUNES),
        ("git push origin :side", deletes("side")),
        ("git push origin :", MATCHING),
    )

    def test_yolo_asks_for_each_risk_in_its_words(self):
        self.set_mode("yolo")

        for command, words in self.CASES:
            with self.subTest(command=command):
                self.assertEqual(
                    self.decision("claude", command),
                    (
                        "ask",
                        f"yolo mode: the person's approval is needed, because this call {words}"
                        + STATUS,
                    ),
                )

    def test_auto_still_lets_git_am_n_run(self):
        self.set_mode("auto")

        self.assert_decisions("allow", "claude", "git am -n patch")

    def test_yolo_lets_a_push_of_the_current_branch_run(self):
        self.set_mode("yolo")

        self.assert_decisions("allow", "claude", "git push origin main", "git push -n --force")


if __name__ == "__main__":
    unittest.main()
