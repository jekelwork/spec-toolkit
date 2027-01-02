"""Tests for the ask before a comment or a review in the person's name (research R12, FR-029): which
calls post, the setting that turns the ask off, and what each mode answers."""

from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomy_call_notes  # noqa: E402
import autonomy_posting_calls  # noqa: E402

# Imported as modules, so that their test cases do not run a second time from here.
import test_autonomy_hooks as hook_tests  # noqa: E402
import test_autonomy_named_risks as risk_tests  # noqa: E402

POST = frozenset({"post"})
ASKED_ANYWAY = POST | hook_tests.KNOWN
OFF = "ask_before_posting = false"


def posts(what, way):
    return f"posts a {what} in the person's name ({way})"


def changes(what, way):
    return f"changes a {what} in the person's name ({way})"


def graphql(query):
    return f"gh api graphql -f query='{query}'"


# (command, its words): `gh` commands that no other rule asks about.
POSTING_COMMANDS = (
    ("gh issue comment 5 --body x", posts("comment", "gh issue comment")),
    ("gh issue comment 5 --edit-last -b x", changes("comment", "gh issue comment")),
    ("gh issue comment 5 --delete-last=false -b x", posts("comment", "gh issue comment")),
    ("gh issue comment 5 --body --help", posts("comment", "gh issue comment")),
    ("gh -R o/n pr comment 5 -F notes.md", posts("comment", "gh pr comment")),
    ("gh pr review 5 --approve", posts("review", "gh pr review")),
    ("gh issue close 5 --comment x", posts("comment", "gh issue close")),
    ("gh issue close 5 --comment=x", posts("comment", "gh issue close")),
    ("gh issue reopen 5 -c x", posts("comment", "gh issue reopen")),
    ("gh pr close 5 -dc x", posts("comment", "gh pr close")),
    ("gh pr reopen 5 -cx", posts("comment", "gh pr reopen")),
)
# Those that `guarded` and `auto` ask about for another reason too.
POSTING_REQUESTS = (
    ("gh discussion comment 5 --body x", posts("comment", "gh discussion comment")),
    ("gh discussion comment 5 --edit --body x", changes("comment", "gh discussion comment")),
    (
        "gh api repos/o/n/issues/5/comments -f body=x",
        posts("comment", "gh api POST repos/o/n/issues/5/comments"),
    ),
    (
        "gh api -X PATCH /repos/o/n/issues/comments/7 -f body=x",
        changes("comment", "gh api PATCH repos/o/n/issues/comments/7"),
    ),
    (
        "gh api repos/o/n/pulls/5/comments/7/replies -f body=x",
        posts("comment", "gh api POST repos/o/n/pulls/5/comments/7/replies"),
    ),
    (
        'gh api "$PULL/comments" -f body=x',
        posts("comment", "gh api POST $PULL/comments"),
    ),
    (
        'gh api "repos/$REPO/issues/5/comments" -f body=x',
        posts("comment", "gh api POST repos/$REPO/issues/5/comments"),
    ),
    (
        'gh api "repos/$OWNER/$REPO/pulls/5/reviews" -f event=APPROVE',
        posts("review", "gh api POST repos/$OWNER/$REPO/pulls/5/reviews"),
    ),
    (
        "gh api repos/{owner}/{repo}/commits/abc/comments -f body=x",
        posts("comment", "gh api POST repos/{owner}/{repo}/commits/abc/comments"),
    ),
    (
        "gh api -X PATCH repos/o/n/comments/7 -f body=x",
        changes("comment", "gh api PATCH repos/o/n/comments/7"),
    ),
    (
        "gh api repos/o/n/pulls/5/reviews -f event=APPROVE",
        posts("review", "gh api POST repos/o/n/pulls/5/reviews"),
    ),
    (
        "gh api -X PUT repos/o/n/pulls/5/reviews/7 -f body=x",
        changes("review", "gh api PUT repos/o/n/pulls/5/reviews/7"),
    ),
    (
        "gh api repos/o/n/pulls/5/reviews/7/events -f event=COMMENT",
        posts("review", "gh api POST repos/o/n/pulls/5/reviews/7/events"),
    ),
    (graphql("mutation { addComment { id } }"), posts("comment", "GraphQL addComment")),
    (
        graphql("mutation { updateIssueComment { id } }"),
        changes("comment", "GraphQL updateIssueComment"),
    ),
    (
        graphql("mutation { addDiscussionComment { id } }"),
        posts("comment", "GraphQL addDiscussionComment"),
    ),
    (
        graphql("mutation { submitPullRequestReview { id } }"),
        posts("review", "GraphQL submitPullRequestReview"),
    ),
    (
        graphql("mutation { addPullRequestReviewThreadReply { id } }"),
        posts("comment", "GraphQL addPullRequestReviewThreadReply"),
    ),
    (
        graphql("mutation { updatePullRequestReview { id } }"),
        changes("review", "GraphQL updatePullRequestReview"),
    ),
)
# (MCP tool, its words), which `guarded` and `auto` ask about for another reason too.
POSTING_TOOLS = tuple(
    (f"mcp__github__{tool}", words(what, f"the tool {tool} of the MCP server github"))
    for tool, what, words in (
        ("add_issue_comment", "comment", posts),
        ("addIssueComment", "comment", posts),
        ("add_reply_to_pull_request_comment", "comment", posts),
        ("update_issue_comment", "comment", changes),
        ("edit_issue_comment", "comment", changes),
        ("pull_request_review_write", "review", posts),
        ("create_pull_request_review", "review", posts),
        ("submit_pending_pull_request_review", "review", posts),
    )
)


class PostingCallTestCase(hook_tests.ClassifierTestCase):
    def posts_of(self, command):
        """Returns (classes, the words of the posts, the words of the other risks)."""
        classes = self.classify_tool("Bash", {"command": command})
        notes = autonomy_call_notes.CALL_NOTES
        return classes, list(notes.posts), list(notes.risks)

    def assert_no_post(self, *commands):
        for command in commands:
            with self.subTest(command=command):
                classes, posted, _risks = self.posts_of(command)

                self.assertNotIn("post", classes)
                self.assertEqual(posted, [])


class PostingCommandTest(PostingCallTestCase):
    def test_a_command_that_posts_is_named(self):
        for command, words in POSTING_COMMANDS:
            with self.subTest(command=command):
                self.assertEqual(self.posts_of(command), (POST, [words], []))

    def test_a_request_that_posts_keeps_the_class_it_had(self):
        for command, words in POSTING_REQUESTS:
            with self.subTest(command=command):
                self.assertEqual(self.posts_of(command), (ASKED_ANYWAY, [words], []))

    def test_a_command_that_posts_nothing_is_no_post(self):
        self.assert_no_post(
            "gh issue comment 5 --delete-last --yes",
            "gh pr comment 5 --delete-last=true",
            "gh discussion comment 5 --delete",
            "gh discussion create --title x",
            "gh issue comment --help",
            "gh pr review -h",
            "gh issue comment 5 --help",
            "gh issue close 5",
            "gh issue close 5 --reason completed",
            "gh pr close 5 --delete-branch",
            "gh pr view 5 --comments",
            "gh issue edit 5 --body x",
        )

    def test_a_request_that_posts_nothing_is_no_post(self):
        self.assert_no_post(
            "gh api repos/o/n/issues/5/comments",
            "gh api -X DELETE repos/o/n/issues/comments/7",
            "gh api -X PUT repos/o/n/pulls/5/reviews/7/dismissals -f message=x",
            "gh api repos/o/n/issues/comments/7/reactions -f content=eyes",
            "gh api -X PUT repos/o/n/contents/comments -f message=x",
            "gh api -X PATCH repos/o/n/git/refs/heads/comments -f sha=x",
            graphql("mutation { deleteIssueComment { id } }"),
            graphql("mutation { resolveReviewThread { id } }"),
            graphql("mutation { requestReviews { id } }"),
            graphql('query { search(query: "addComment") { issueCount } }'),
        )

    def test_a_change_of_something_named_like_a_post_is_still_a_change_on_github(self):
        for request in (
            "PATCH repos/o/reviews",
            "POST repos/o/reviews/rulesets",
            "POST repos/o/comments/merges",
            "PATCH repos/o/n/actions/variables/reviews",
            "PATCH repos/o/n/labels/comments",
            "PATCH repos/$REPO/git/refs/heads/comments",
            "PUT repos/$OWNER/$REPO/contents/src/comments/foo.md",
            "PUT repos/$REPO/contents/$FOLDER/comments/foo.md",
            "PATCH repos/$OWNER/$REPO/git/refs/heads/comments",
        ):
            with self.subTest(request=request):
                self.assertEqual(
                    self.posts_of(f"gh api -X {request} -f x=y"),
                    (hook_tests.KNOWN, [], [f"changes something on GitHub ({request})"]),
                )

    def test_a_request_that_only_deletes_still_changes_something_on_github(self):
        self.assertEqual(
            self.posts_of("gh api -X DELETE repos/o/n/issues/comments/7"),
            (
                hook_tests.KNOWN,
                [],
                ["changes something on GitHub (DELETE repos/o/n/issues/comments/7)"],
            ),
        )

    def test_another_change_in_the_same_query_is_named_too(self):
        classes, posted, risks = self.posts_of(
            graphql("mutation { addComment { id } closeIssue { id } }")
        )

        self.assertEqual(classes, ASKED_ANYWAY)
        self.assertEqual(posted, [posts("comment", "GraphQL addComment")])
        self.assertEqual(risks, ["changes something on GitHub (GraphQL closeIssue)"])

    def test_a_query_with_a_graphql_variable_stays_unclassified(self):
        classes, posted, risks = self.posts_of(
            graphql("mutation($id: ID!) { addComment(input: {subjectId: $id}) { id } }")
        )

        self.assertEqual(classes, POST | hook_tests.UNCLASSIFIED)
        self.assertEqual((posted, risks), ([posts("comment", "GraphQL addComment")], []))

    def test_a_command_of_the_shell_in_the_path_is_not_shown(self):
        _classes, posted, _risks = self.posts_of(
            'gh api "repos/o/n/issues/$(cat number)/comments" -f body=secret-value'
        )

        self.assertEqual(posted, [posts("comment", "gh api POST")])

    def test_a_command_of_the_shell_in_the_path_can_hold_slashes(self):
        for path in (
            "repos/$(cat a/b/c)/issues/5/comments",
            "repos/`cat a/b/c`/issues/5/comments",
            "repos/o/n/issues/comments/$(cat a/b/c)",
        ):
            with self.subTest(path=path):
                _classes, posted, _risks = self.posts_of(f'gh api "{path}" -f body=x')

                self.assertEqual(posted, [posts("comment", "gh api POST")])

    def test_a_post_inside_another_program_is_found(self):
        for command in (
            "timeout 9 gh issue comment 5 -b x",
            "for n in 1 2; do gh issue comment $n -b x; done",
            "echo 5 | xargs gh issue comment -b x",
            "bash -c 'gh issue comment 5 -b x'",
        ):
            with self.subTest(command=command):
                classes, posted, _risks = self.posts_of(command)

                self.assertIn("post", classes)
                self.assertEqual(posted, [posts("comment", "gh issue comment")])

    def test_a_post_given_as_text_to_another_program_stays_unclassified(self):
        for command in (
            "gh issue list | xargs -n1 sh -c 'gh issue comment \"$1\" -b x' _",
            "gh issue list | xargs bash -c 'gh issue comment $0 -b x'",
            "gh issue list | xargs -I{} sh -c 'gh issue comment {} -b x'",
        ):
            with self.subTest(command=command):
                classes, _posted, _risks = self.posts_of(command)

                self.assertLessEqual(POST | hook_tests.UNCLASSIFIED, classes)


class PostingToolTest(PostingCallTestCase):
    def posts_of_tool(self, name):
        classes = self.classify_tool(name, {"body": "secret-value"})
        notes = autonomy_call_notes.CALL_NOTES
        return classes, list(notes.posts), list(notes.risks)

    def test_a_tool_that_posts_is_named_with_its_server(self):
        for tool, words in POSTING_TOOLS:
            with self.subTest(tool=tool):
                self.assertEqual(self.posts_of_tool(tool), (ASKED_ANYWAY, [words], []))

    def test_a_tool_keeps_the_class_that_its_name_has(self):
        for tool, classes in (
            ("mcp__github__create_commit_comment", hook_tests.COMMIT | hook_tests.PUSH),
            ("mcp__gitlab__create_merge_request_comment", hook_tests.MERGE),
        ):
            with self.subTest(tool=tool):
                self.assertEqual(self.posts_of_tool(tool)[0], classes | POST)

    def test_a_tool_that_posts_nothing_is_no_post(self):
        for tool in (
            "mcp__github__get_issue_comments",
            "mcp__github__list_reviews",
            "mcp__github__delete_pending_pull_request_review",
            "mcp__github__dismiss_pull_request_review",
            "mcp__github__resolve_review_thread",
            "mcp__github__request_copilot_review",
            "mcp__github__create_issue",
            "mcp__other__add_issue_comment",
        ):
            with self.subTest(tool=tool):
                classes, posted, _risks = self.posts_of_tool(tool)

                self.assertNotIn("post", classes)
                self.assertEqual(posted, [])


class UnparsedPostTest(PostingCallTestCase):
    def test_a_command_that_posts_is_found_in_a_text_that_cannot_be_parsed(self):
        for text, command in (
            ("gh issue comment 5 --body \"it's", "gh issue comment"),
            ("gh pr  review 5 --body 'open", "gh pr review"),
            ("gh discussion comment 5 'open", "gh discussion comment"),
            ("gh issue close 5 --comment 'open", "gh issue close"),
            ("gh pr reopen 5 -c 'open", "gh pr reopen"),
            ("gh issue close 5 \\\n  --comment 'open", "gh issue close"),
            ("gh -R o/n issue comment 5 --body 'open", "gh issue comment"),
            ("gh pr --repo=o/n review 5 --body 'open", "gh pr review"),
        ):
            with self.subTest(text=text):
                classes, posted, risks = self.posts_of(text)

                self.assertEqual(classes, POST | hook_tests.UNCLASSIFIED)
                self.assertEqual(
                    posted, [f"names {command} in a command the hook cannot parse"]
                )
                self.assertEqual(risks, [])

    def test_other_text_that_cannot_be_parsed_is_no_post(self):
        self.assert_no_post(
            "gh issue view 5 --comments 'open",
            "gh issue close 5 'open",
            "gh issue close 5; ls -c 'open",
            "gh pr comment-stats 'open",
        )

    def test_a_long_text_is_searched_quickly(self):
        for part in ("gh issue close ", "gh pr ", "-c ", "gh -R ", "gh  ", "\\\n"):
            with self.subTest(part=part):
                started = time.monotonic()

                autonomy_posting_calls.posting_commands_in(part * 60_000)

                self.assertLess(time.monotonic() - started, 2)

    def test_a_long_path_is_read_quickly(self):
        for part in ("$", "$(", "`", "/comments", "/$", "$/"):
            with self.subTest(part=part):
                started = time.monotonic()

                autonomy_posting_calls.post_of_api_request("POST", "repos/" + part * 60_000)

                self.assertLess(time.monotonic() - started, 2)


class PostingDecisionTestCase(hook_tests.HookDecisionTestCase):
    def use_settings(self, *lines):
        """Gives the commit the hooks run from an [autonomy] section with these `lines`."""
        section = "\n".join(('max_mode = "yolo"', *lines))
        self.use_context(f'[project]\nname = "Example"\n\n[autonomy]\n{section}\n')

    def use_context(self, text):
        self.commit_context(self.clone, text)
        self.commit = self.git(self.clone, "rev-parse", "HEAD")


class PostingDecisionTest(PostingDecisionTestCase):
    def test_every_way_to_post_asks_in_every_mode(self):
        for mode in hook_tests.MODES:
            self.set_mode(mode)
            for command, words in (*POSTING_COMMANDS, *POSTING_REQUESTS):
                with self.subTest(mode=mode, command=command):
                    self.assertEqual(
                        self.decision("claude", command),
                        (
                            "ask",
                            f"{mode} mode: the person's approval is needed, because this call "
                            f"{words}{risk_tests.STATUS}",
                        ),
                    )
            for tool, words in POSTING_TOOLS:
                with self.subTest(mode=mode, tool=tool):
                    decision, reason = self.decision("claude", tool=tool, tool_input={})

                    self.assertEqual(decision, "ask")
                    self.assertIn(words, reason)

    def test_without_the_ask_yolo_lets_every_way_to_post_run(self):
        self.use_settings(OFF)
        self.set_mode("yolo")

        self.assert_decisions(
            "allow",
            "claude",
            *(command for command, _words in (*POSTING_COMMANDS, *POSTING_REQUESTS)),
            "gh issue comment 5 --body \"it's",
        )
        for tool, _words in POSTING_TOOLS:
            with self.subTest(tool=tool):
                self.assertEqual(self.decision("claude", tool=tool, tool_input={})[0], "allow")

    def test_without_the_ask_guarded_and_auto_answer_as_for_any_other_call(self):
        self.use_settings(OFF)
        for mode in ("guarded", "auto"):
            self.set_mode(mode)
            self.assert_decisions("allow", "claude", *(c for c, _words in POSTING_COMMANDS))
            for command, words in (
                *POSTING_REQUESTS,
                (
                    "gh issue comment 5 --body \"it's",
                    "names gh issue comment in a command the hook cannot parse",
                ),
                (
                    "gh issue list | xargs -n1 sh -c 'gh issue comment \"$1\" -b x' _",
                    posts("comment", "gh issue comment"),
                ),
            ):
                with self.subTest(mode=mode, command=command):
                    decision, reason = self.decision("claude", command)

                    self.assertEqual(decision, "ask")
                    self.assertIn(words, reason)
            for tool, _words in POSTING_TOOLS:
                with self.subTest(mode=mode, tool=tool):
                    self.assertEqual(self.decision("claude", tool=tool, tool_input={})[0], "ask")

    def test_a_post_beside_another_risk_names_both(self):
        self.set_mode("yolo")

        _decision, reason = self.decision(
            "claude", "gh issue comment 5 -b x && git push --force"
        )

        self.assertIn(
            f"because this call force-pushes and {posts('comment', 'gh issue comment')}", reason
        )

    def test_without_the_ask_another_risk_is_named_alone_in_yolo(self):
        self.use_settings(OFF)
        self.set_mode("yolo")

        for command in (
            "gh issue comment 5 -b x && git push --force",
            "gh pr comment 5 -b x; gh auth token; git push --force",
        ):
            decision, reason = self.decision("claude", command)

            self.assertEqual(decision, "ask")
            self.assertIn("force-pushes", reason)
            self.assertNotIn("in the person's name", reason)

    def test_a_post_beside_a_merge_asks_about_both(self):
        self.set_mode("yolo")

        _decision, reason = self.decision(
            "claude", f"{hook_tests.MERGE_COMMAND} && gh pr comment 5 -b x"
        )

        self.assertIn("to merge, and because this call posts a comment", reason)

    def test_without_the_ask_a_post_beside_a_merge_still_asks_to_merge(self):
        self.use_settings(OFF)
        self.set_mode("yolo")

        decision, reason = self.decision(
            "claude", f"{hook_tests.MERGE_COMMAND} && gh pr comment 5 -b x"
        )

        self.assertEqual(decision, "ask")
        self.assertIn("to merge", reason)
        self.assertNotIn("in the person's name", reason)

    def test_a_deny_still_wins_over_a_post(self):
        for setting in ("ask_before_posting = true", OFF):
            self.use_settings(setting)
            for mode in hook_tests.MODES:
                self.set_mode(mode)
                self.assert_decisions(
                    "deny",
                    "claude",
                    f"gh issue comment 5 -b x && {hook_tests.LOCAL_CONTROL_COMMAND}",
                )

    def test_a_post_of_a_sub_agent_asks_and_is_not_denied(self):
        for mode in hook_tests.MODES:
            self.set_mode(mode)
            self.assert_decisions("ask", "claude", "gh issue comment 5 -b x", agent_id="a0")
        self.assertEqual(
            self.decision(
                "claude", tool="mcp__github__create_commit_comment", tool_input={}, agent_id="a0"
            )[0],
            "deny",
        )

    def test_codex_gets_no_answer_in_guarded_and_is_told_to_ask_in_the_other_modes(self):
        self.set_mode("guarded")
        self.assert_decisions("allow", "codex", "gh issue comment 5 -b x")

        for mode in ("auto", "yolo"):
            self.set_mode(mode)
            decision, reason = self.decision("codex", "gh issue comment 5 -b x")

            self.assertEqual(decision, "deny")
            self.assertTrue(reason.startswith("Ask the person: "), reason)
            self.assertIn(posts("comment", "gh issue comment"), reason)


class PostingSettingTest(PostingDecisionTestCase):
    """With the ask off, yolo lets a comment run, so the answer shows how the setting was read."""

    COMMAND = "gh issue comment 5 -b x"

    def setUp(self):
        super().setUp()
        self.set_mode("yolo")

    def test_only_the_boolean_false_turns_the_ask_off(self):
        for value, expected in (
            ("false", "allow"),
            ("true", "ask"),
            ("0", "ask"),
            ('"false"', "ask"),
            ("[]", "ask"),
            ("{}", "ask"),
        ):
            self.use_settings(f"ask_before_posting = {value}")
            with self.subTest(value=value):
                self.assert_decisions(expected, "claude", self.COMMAND)

    def test_false_that_is_not_in_the_commit_the_hooks_run_from_does_not_count(self):
        commit = self.commit
        self.use_settings(OFF)

        for commit_read, expected in ((commit, "ask"), (self.commit, "allow")):
            self.commit = commit_read
            self.assert_decisions(expected, "claude", self.COMMAND)

    def test_a_context_that_cannot_be_read_keeps_the_ask(self):
        for text in (
            f"[autonomy\n{OFF}\n",
            f'autonomy = "{OFF}"\n',
            f"autonomy = [{{ {OFF} }}]\n",
            f"{OFF}\n",
        ):
            self.use_context(text)
            with self.subTest(text=text):
                # Without a readable max_mode the mode is guarded, which asks as well.
                self.assert_decisions("ask", "claude", self.COMMAND)
                self.assertTrue(
                    autonomy_posting_calls.asks_before_posting(str(self.clone), self.commit)
                )

    def test_a_missing_context_keeps_the_ask(self):
        self.git(self.clone, "rm", "--quiet", "project-context.toml")
        self.git(self.clone, "commit", "--quiet", "-m", "Remove the context")
        self.commit = self.git(self.clone, "rev-parse", "HEAD")

        self.assert_decisions("ask", "claude", self.COMMAND)
        self.assertTrue(
            autonomy_posting_calls.asks_before_posting(str(self.clone), self.commit)
        )


if __name__ == "__main__":
    unittest.main()
