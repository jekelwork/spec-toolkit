"""Tests for the named risks of the autonomy hooks (research R4, FR-028): what each mode answers
for a noted risk and for a call without one, and the words of the ask."""

from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomy_call_notes  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
