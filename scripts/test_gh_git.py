"""Tests for gh_git.py (spec 022, contract gh-git-module.md).

The real runner is driven with a stub `spawn` and a stub `sleep`, so no program starts and no test
waits. Token-shaped values are built at run time and are made up.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake_github  # noqa: E402
import gh_git  # noqa: E402

REPLACEMENT_CHARACTER = "\N{REPLACEMENT CHARACTER}"


def completed(returncode=0, stdout=b"", stderr=b""):
    """What a stub `spawn` returns: the exit code and the two output streams as bytes."""
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class StubSpawn:
    """Stands in for starting a process: records each call, answers from `replies` in order (the
    last reply repeats). A reply that is an exception is raised."""

    def __init__(self, *replies):
        self.replies = list(replies) or [completed()]
        self.calls = []

    def __call__(self, argv, *, cwd, env, input, timeout):
        self.calls.append({"argv": argv, "cwd": cwd, "env": env, "input": input,
                           "timeout": timeout})
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, BaseException):
            raise reply
        return reply


def make_runner(*replies):
    """A real runner on a stub `spawn` and a stub `sleep`; returns (runner, spawn, sleeps)."""
    spawn = StubSpawn(*replies)
    sleeps = []
    return gh_git.Runner(spawn=spawn, sleep=sleeps.append), spawn, sleeps


class GhCallTests(unittest.TestCase):
    def test_gh_returns_result_with_text_decoded_as_utf8(self):
        runner, spawn, _ = make_runner(completed(0, "caf\u00e9\n".encode(), b"warn\n"))

        result = runner.gh("issue", "list")

        self.assertEqual(result, gh_git.Result(0, "caf\u00e9\n", "warn\n"))
        self.assertEqual(spawn.calls[0]["argv"], ["gh", "issue", "list"])

    def test_gh_failure_raises_command_error_with_program_and_subcommand_only(self):
        runner, _, _ = make_runner(completed(1, b"partial", b"boom\nsecond line\n"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("issue", "edit", "12", "--title", "A title")

        error = caught.exception
        self.assertEqual(error.command, "gh issue edit")
        self.assertEqual(error.returncode, 1)
        self.assertEqual(error.stdout, "partial")
        self.assertEqual(error.stderr, "boom\nsecond line\n")

    def test_gh_failure_message_is_one_line_with_first_line_of_stderr(self):
        runner, _, _ = make_runner(completed(1, b"", b"boom\nsecond line\n"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("issue", "edit", "12")

        self.assertEqual(str(caught.exception), "gh issue edit failed: boom")

    def test_gh_failure_message_names_what_when_given(self):
        runner, _, _ = make_runner(completed(1, b"", b"boom\n"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("issue", "list", what="the issue list")

        self.assertEqual(str(caught.exception), "the issue list failed: boom")

    def test_gh_api_command_never_names_the_endpoint(self):
        runner, _, _ = make_runner(completed(1, b"", b"boom\n"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("api", "repos/example-org/example/issues")

        self.assertEqual(caught.exception.command, "gh api")

    def test_gh_check_false_returns_result_whatever_the_exit_code(self):
        runner, _, _ = make_runner(completed(3, b"out", b"err"))

        result = runner.gh("pr", "view", check=False)

        self.assertEqual(result, gh_git.Result(3, "out", "err"))

    def test_gh_json_returns_parsed_stdout(self):
        runner, _, _ = make_runner(completed(0, b'[{"number": 7}]'))

        self.assertEqual(runner.gh("issue", "list", json=True), [{"number": 7}])

    def test_gh_json_invalid_output_raises_command_error_naming_the_call(self):
        runner, _, _ = make_runner(completed(0, b"not json"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("issue", "list", json=True, what="the issue list")

        self.assertEqual(str(caught.exception), "the issue list failed: output is not JSON")
        self.assertEqual(caught.exception.returncode, 0)

    def test_gh_json_with_check_false_is_refused(self):
        runner, spawn, _ = make_runner()

        with self.assertRaises(ValueError):
            runner.gh("issue", "list", json=True, check=False)

        self.assertEqual(spawn.calls, [])

    def test_gh_timeout_expiry_raises_command_error_without_returncode(self):
        runner, spawn, _ = make_runner(subprocess.TimeoutExpired(["gh"], 30))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("run", "view", "5", timeout=30)

        self.assertEqual(spawn.calls[0]["timeout"], 30)
        self.assertEqual(str(caught.exception), "gh run view failed: timed out after 30s")
        self.assertIsNone(caught.exception.returncode)

    def test_gh_runs_in_the_repository_root_by_default(self):
        runner, spawn, _ = make_runner()

        runner.gh("issue", "list")

        self.assertEqual(spawn.calls[0]["cwd"], gh_git.ROOT)
        self.assertEqual(gh_git.ROOT, Path(__file__).resolve().parent.parent)

    def test_gh_runs_in_the_given_directory(self):
        runner, spawn, _ = make_runner()

        runner.gh("issue", "list", cwd="/example/dir")

        self.assertEqual(spawn.calls[0]["cwd"], "/example/dir")

    def test_gh_sends_input_on_standard_input(self):
        runner, spawn, _ = make_runner()

        runner.gh("issue", "comment", "--body-file", "-", input="text \u00e9")

        self.assertEqual(spawn.calls[0]["input"], "text \u00e9".encode())

    def test_gh_without_input_closes_standard_input(self):
        runner, spawn, _ = make_runner()

        runner.gh("issue", "list")

        self.assertIsNone(spawn.calls[0]["input"])

    def test_gh_refuses_git_only_options(self):
        runner, _, _ = make_runner()
        options = {"isolated": True, "binary": True, "errors": "replace"}
        for name, value in options.items():
            with self.subTest(name):
                with self.assertRaises(TypeError):
                    runner.gh("issue", "list", **{name: value})


class GhFailureMessageAndDecodingTests(unittest.TestCase):
    def test_gh_failure_with_empty_stderr_ends_the_message_with_the_exit_code(self):
        runner, _, _ = make_runner(completed(3, b"", b""))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("issue", "list")

        self.assertEqual(str(caught.exception), "gh issue list failed: exit 3")

    def test_gh_command_skips_the_value_of_a_leading_repo_option(self):
        runner, _, _ = make_runner(completed(1, b"", b"boom"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("-R", "example-org/example", "issue", "list")

        self.assertEqual(caught.exception.command, "gh issue list")

    def test_gh_command_ignores_the_long_repo_option_in_both_forms(self):
        runner, _, _ = make_runner(completed(1, b"", b"boom"))

        with self.assertRaises(gh_git.CommandError) as separate:
            runner.gh("--repo", "example-org/example", "issue", "list")
        with self.assertRaises(gh_git.CommandError) as joined:
            runner.gh("--repo=example-org/example", "issue", "list")

        self.assertEqual(separate.exception.command, "gh issue list")
        self.assertEqual(joined.exception.command, "gh issue list")

    def test_gh_decodes_invalid_utf8_output_with_replacement_characters(self):
        runner, _, _ = make_runner(completed(0, b"caf\xe9\n", b"w\xe9\n"))

        result = runner.gh("issue", "list")

        self.assertEqual(result.stdout, f"caf{REPLACEMENT_CHARACTER}\n")
        self.assertEqual(result.stderr, f"w{REPLACEMENT_CHARACTER}\n")


class GitCallTests(unittest.TestCase):
    def test_git_command_skips_the_path_after_dash_capital_c(self):
        runner, _, _ = make_runner(completed(1, b"", b"boom"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.git("-C", "/example/secret/path", "status", cwd="/example/repo")

        self.assertEqual(caught.exception.command, "git status")

    def test_git_command_skips_the_values_of_git_dir_work_tree_and_namespace(self):
        runner, _, _ = make_runner(completed(1, b"", b"boom"))

        with self.assertRaises(gh_git.CommandError) as separate:
            runner.git("--git-dir", "/x/.git", "--work-tree", "/x", "--namespace", "ns",
                       "status", cwd="/example/repo")
        with self.assertRaises(gh_git.CommandError) as joined:
            runner.git("--git-dir=/x/.git", "--work-tree=/x", "--namespace=ns", "status",
                       cwd="/example/repo")

        self.assertEqual(separate.exception.command, "git status")
        self.assertEqual(joined.exception.command, "git status")

    def test_git_failure_with_empty_stderr_ends_the_message_with_the_exit_code(self):
        runner, _, _ = make_runner(completed(1, b"", b""))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.git("diff", "--quiet", cwd="/example/repo")

        self.assertEqual(str(caught.exception), "git diff failed: exit 1")

    def test_git_overwrites_an_inherited_allowed_protocol_with_file(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GIT_ALLOW_PROTOCOL": "https:file"}):
            runner.git("status", cwd="/example/repo")

        self.assertEqual(spawn.calls[0]["env"]["GIT_ALLOW_PROTOCOL"], "file")

    def test_git_returns_result_with_text_decoded_as_utf8(self):
        runner, spawn, _ = make_runner(completed(0, b"abc123\n"))

        result = runner.git("rev-parse", "HEAD", cwd="/example/repo")

        self.assertEqual(result, gh_git.Result(0, "abc123\n", ""))
        self.assertEqual(spawn.calls[0]["argv"], ["git", "rev-parse", "HEAD"])
        self.assertEqual(spawn.calls[0]["cwd"], "/example/repo")

    def test_git_failure_raises_command_error_with_program_and_subcommand_only(self):
        runner, _, _ = make_runner(completed(128, b"", b"fatal: bad revision\n"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.git("rev-parse", "no-such-ref", cwd="/example/repo")

        self.assertEqual(caught.exception.command, "git rev-parse")
        self.assertEqual(caught.exception.returncode, 128)
        self.assertEqual(str(caught.exception), "git rev-parse failed: fatal: bad revision")

    def test_git_failure_command_skips_the_values_of_leading_options(self):
        runner, _, _ = make_runner(completed(1, b"", b"nothing to commit\n"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.git("-c", "user.name=Example", "commit", cwd="/example/repo")

        self.assertEqual(caught.exception.command, "git commit")

    def test_git_check_false_returns_result_whatever_the_exit_code(self):
        runner, _, _ = make_runner(completed(1, b"", b"no"))

        result = runner.git("diff", "--quiet", cwd="/example/repo", check=False)

        self.assertEqual(result, gh_git.Result(1, "", "no"))

    def test_git_without_cwd_is_a_type_error(self):
        runner, spawn, _ = make_runner()

        with self.assertRaises(TypeError):
            runner.git("status")

        self.assertEqual(spawn.calls, [])

    def test_git_refuses_gh_only_options(self):
        runner, _, _ = make_runner()
        options = {"board": True, "retry": False, "timeout": 5}
        for name, value in options.items():
            with self.subTest(name):
                with self.assertRaises(TypeError):
                    runner.git("status", cwd="/example/repo", **{name: value})

    def test_missing_program_raises_command_error_without_returncode(self):
        for program in ("gh", "git"):
            with self.subTest(program):
                runner, _, _ = make_runner(
                    FileNotFoundError(f"No such file or directory: '{program}'"))

                with self.assertRaises(gh_git.CommandError) as caught:
                    if program == "gh":
                        runner.gh("issue", "list")
                    else:
                        runner.git("status", cwd="/example/repo")

                self.assertEqual(str(caught.exception),
                                 f"cannot run {program}: No such file or directory: '{program}'")
                self.assertIsNone(caught.exception.returncode)

    def test_git_sets_no_prompt_and_the_c_locale(self):
        runner, spawn, _ = make_runner()

        runner.git("status", cwd="/example/repo")

        env = spawn.calls[0]["env"]
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(env["LC_ALL"], "C")

    def test_git_keeps_inherited_git_variables_by_default(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GIT_DIR": "/example/other/.git"}):
            runner.git("status", cwd="/example/repo")

        self.assertEqual(spawn.calls[0]["env"]["GIT_DIR"], "/example/other/.git")

    def test_git_isolated_drops_every_inherited_git_variable(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GIT_DIR": "/example/other/.git",
                                     "GIT_INDEX_FILE": "/example/other/index"}):
            runner.git("status", cwd="/example/repo", isolated=True)

        env = spawn.calls[0]["env"]
        self.assertFalse("GIT_DIR" in env)
        self.assertFalse("GIT_INDEX_FILE" in env)
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")

    def test_git_binary_returns_stdout_as_bytes(self):
        runner, _, _ = make_runner(completed(0, b"\x00\xff blob"))

        result = runner.git("show", "HEAD:file", cwd="/example/repo", binary=True)

        self.assertEqual(result.stdout, b"\x00\xff blob")

    def test_git_errors_replace_decodes_non_utf8_paths_with_replacement_characters(self):
        runner, _, _ = make_runner(completed(0, b"caf\xe9.txt\n"))

        result = runner.git("ls-files", cwd="/example/repo", errors="replace")

        self.assertEqual(result.stdout, f"caf{REPLACEMENT_CHARACTER}.txt\n")

    def test_git_errors_surrogateescape_keeps_the_undecodable_byte_recoverable(self):
        runner, _, _ = make_runner(completed(0, b"caf\xe9.txt\n"))

        result = runner.git("ls-files", cwd="/example/repo", errors="surrogateescape")

        self.assertEqual(result.stdout, f"caf{chr(0xDCE9)}.txt\n")

    def test_git_sends_input_on_standard_input(self):
        runner, spawn, _ = make_runner()

        runner.git("hash-object", "--stdin", cwd="/example/repo", input="body")

        self.assertEqual(spawn.calls[0]["input"], b"body")


def rate_limited(stderr=b"HTTP 429: Too Many Requests", stdout=b""):
    return completed(1, stdout, stderr)


class RateLimitRetryTests(unittest.TestCase):
    def call_capturing_stderr(self, runner, *args, **options):
        """Run `runner.gh`; return (result or the raised error, text printed to stderr)."""
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed):
            try:
                outcome = runner.gh(*args, **options)
            except gh_git.CommandError as error:
                outcome = error
        return outcome, printed.getvalue()

    def test_gh_retries_after_http_429_and_returns_the_later_success(self):
        runner, spawn, sleeps = make_runner(rate_limited(), completed(0, b"ok"))

        result, printed = self.call_capturing_stderr(runner, "issue", "list")

        self.assertEqual(result, gh_git.Result(0, "ok", ""))
        self.assertEqual(len(spawn.calls), 2)
        self.assertEqual(sleeps, [60])
        self.assertEqual(printed, "GitHub rate limit; waiting 60s before retry 1/5\n")

    def test_gh_retries_on_each_rate_limit_form_in_stderr(self):
        forms = {
            "HTTP 429": b"HTTP 429: Too Many Requests",
            "API rate limit exceeded": b"gh: API rate limit exceeded for user ID 1.",
            "secondary rate limit": b"You have exceeded a secondary rate limit.",
        }
        for name, stderr in forms.items():
            with self.subTest(name):
                runner, spawn, _ = make_runner(rate_limited(stderr), completed())

                self.call_capturing_stderr(runner, "issue", "list")

                self.assertEqual(len(spawn.calls), 2)

    def test_gh_graphql_retries_when_stdout_holds_a_rate_limited_error(self):
        limited = b'{"errors":[{"type":"RATE_LIMITED","message":"API rate limit exceeded"}]}'
        runner, spawn, _ = make_runner(completed(1, limited), completed(0, b"{}"))

        self.call_capturing_stderr(runner, "api", "graphql", "-f", "query=x")

        self.assertEqual(len(spawn.calls), 2)

    def test_gh_gives_up_after_five_retries_and_fails_as_any_other_call(self):
        runner, spawn, sleeps = make_runner(rate_limited())

        error, printed = self.call_capturing_stderr(runner, "issue", "list")

        self.assertIsInstance(error, gh_git.CommandError)
        self.assertEqual(str(error), "gh issue list failed: HTTP 429: Too Many Requests")
        self.assertEqual(len(spawn.calls), 6)
        self.assertEqual(sleeps, [60, 60, 60, 60, 60])
        self.assertEqual(printed.splitlines()[-1],
                         "GitHub rate limit; waiting 60s before retry 5/5")

    def test_gh_check_false_still_retries_and_returns_the_last_result(self):
        runner, spawn, _ = make_runner(rate_limited(), completed(0, b"ok"))

        result, _ = self.call_capturing_stderr(runner, "pr", "view", check=False)

        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(spawn.calls), 2)

    def test_gh_does_not_treat_rate_limit_text_in_stdout_as_a_rate_limit(self):
        runner, spawn, sleeps = make_runner(
            completed(1, b"the issue body says: API rate limit exceeded", b"not found"))

        self.call_capturing_stderr(runner, "issue", "view", "7")

        self.assertEqual(len(spawn.calls), 1)
        self.assertEqual(sleeps, [])

    def test_gh_does_not_treat_rate_limited_in_stdout_of_a_plain_command_as_a_rate_limit(self):
        runner, spawn, _ = make_runner(
            completed(1, b'{"type":"RATE_LIMITED"}', b"not found"))

        self.call_capturing_stderr(runner, "issue", "view", "7")

        self.assertEqual(len(spawn.calls), 1)

    def test_gh_does_not_retry_a_succeeded_call_whose_stderr_mentions_a_limit(self):
        runner, spawn, _ = make_runner(completed(0, b"", b"HTTP 429 seen earlier"))

        self.call_capturing_stderr(runner, "issue", "list")

        self.assertEqual(len(spawn.calls), 1)

    def test_gh_never_retries_commands_that_make_several_requests(self):
        commands = {
            "issue create": ("issue", "create", "--title", "A title"),
            "pr create": ("pr", "create", "--title", "A title"),
            "project flag": ("issue", "edit", "7", "--project", "Board"),
            "joined project flag": ("issue", "edit", "7", "--project=Board"),
        }
        for name, args in commands.items():
            with self.subTest(name):
                runner, spawn, _ = make_runner(rate_limited())

                self.call_capturing_stderr(runner, *args)

                self.assertEqual(len(spawn.calls), 1)

    def test_gh_retry_false_turns_the_retry_off(self):
        runner, spawn, _ = make_runner(rate_limited())

        self.call_capturing_stderr(runner, "issue", "list", retry=False)

        self.assertEqual(len(spawn.calls), 1)

    def test_gh_api_post_keeps_its_retry(self):
        runner, spawn, _ = make_runner(rate_limited(), completed(0, b"{}"))

        self.call_capturing_stderr(runner, "api", "-X", "POST", "repos/example-org/example/issues")

        self.assertEqual(len(spawn.calls), 2)

    def test_git_is_never_retried(self):
        runner, spawn, _ = make_runner(rate_limited())

        with self.assertRaises(gh_git.CommandError):
            runner.git("fetch", cwd="/example/repo")

        self.assertEqual(len(spawn.calls), 1)


BOARD_TOKEN = "example-board-token-1"


class EnvironmentTests(unittest.TestCase):
    def test_gh_env_has_no_board_token_and_sets_pager_and_prompt(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"BOARD_GH_TOKEN": BOARD_TOKEN, "EXAMPLE_VAR": "kept"}):
            runner.gh("issue", "list")

        env = spawn.calls[0]["env"]
        self.assertFalse("BOARD_GH_TOKEN" in env)
        self.assertEqual(env["GH_PAGER"], "cat")
        self.assertEqual(env["GH_PROMPT_DISABLED"], "1")
        self.assertEqual(env["EXAMPLE_VAR"], "kept")

    def test_gh_call_without_board_keeps_the_inherited_gh_token(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"BOARD_GH_TOKEN": BOARD_TOKEN,
                                     "GH_TOKEN": "example-inherited-token"}):
            runner.gh("api", "graphql", "-f", "query=x")

        self.assertEqual(spawn.calls[0]["env"]["GH_TOKEN"], "example-inherited-token")

    def test_gh_board_call_carries_the_board_token_as_gh_token(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"BOARD_GH_TOKEN": BOARD_TOKEN,
                                     "GH_TOKEN": "example-inherited-token"}):
            runner.gh("api", "graphql", "-f", "query=x", board=True)

        env = spawn.calls[0]["env"]
        self.assertEqual(env["GH_TOKEN"], BOARD_TOKEN)
        self.assertFalse("BOARD_GH_TOKEN" in env)

    def test_gh_board_call_with_empty_board_token_keeps_the_inherited_gh_token(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"BOARD_GH_TOKEN": "", "GH_TOKEN": "example-inherited-token"}):
            runner.gh("project", "list", board=True)

        self.assertEqual(spawn.calls[0]["env"]["GH_TOKEN"], "example-inherited-token")

    def test_gh_board_call_accepts_project_commands(self):
        runner, spawn, _ = make_runner()

        runner.gh("project", "item-list", "3", board=True)

        self.assertEqual(len(spawn.calls), 1)

    def test_gh_board_call_on_another_command_is_refused_before_anything_starts(self):
        runner, spawn, _ = make_runner()

        with self.assertRaises(ValueError):
            runner.gh("issue", "list", board=True)

        with self.assertRaises(ValueError):
            runner.gh("api", "user", board=True)

        self.assertEqual(spawn.calls, [])

    def test_git_env_has_no_board_token(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"BOARD_GH_TOKEN": BOARD_TOKEN}):
            runner.git("status", cwd="/example/repo")

        self.assertFalse("BOARD_GH_TOKEN" in spawn.calls[0]["env"])


TOKEN_VARIABLES = {
    "GH_TOKEN": "example-gh-token-aaaa",
    "GITHUB_TOKEN": "example-github-token-bbbb",
    "BOARD_GH_TOKEN": BOARD_TOKEN,
    "GH_ENTERPRISE_TOKEN": "example-enterprise-token-cccc",
    "GITHUB_ENTERPRISE_TOKEN": "example-github-enterprise-token-dddd",
}
CLASSIC_TOKEN = "ghp_" + "a" * 36
FINE_GRAINED_TOKEN = "github_pat_" + "B" * 20


class MaskingTests(unittest.TestCase):
    def failing_gh_error(self, stderr, stdout=""):
        runner, _, _ = make_runner(completed(1, stdout.encode(), stderr.encode()))
        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("issue", "list")
        return caught.exception

    def test_value_of_each_token_variable_is_masked_in_the_error(self):
        stderr = "denied " + " ".join(TOKEN_VARIABLES.values())

        with patch.dict(os.environ, TOKEN_VARIABLES):
            error = self.failing_gh_error(stderr, stdout=stderr)

        self.assertEqual(str(error), "gh issue list failed: denied *** *** *** *** ***")
        self.assertEqual(error.stderr, "denied *** *** *** *** ***")
        self.assertEqual(error.stdout, "denied *** *** *** *** ***")

    def test_token_variable_value_shorter_than_eight_characters_is_not_masked(self):
        with patch.dict(os.environ, {"GH_TOKEN": "short12"}):
            error = self.failing_gh_error("denied short12")

        self.assertEqual(error.stderr, "denied short12")

    def test_empty_token_variable_masks_nothing(self):
        with patch.dict(os.environ, {"GH_TOKEN": "", "BOARD_GH_TOKEN": ""}):
            error = self.failing_gh_error("denied for user")

        self.assertEqual(error.stderr, "denied for user")

    def test_github_token_shaped_strings_are_masked(self):
        stderr = f"bad {CLASSIC_TOKEN} and {FINE_GRAINED_TOKEN}"

        error = self.failing_gh_error(stderr)

        self.assertEqual(error.stderr, "bad *** and ***")

    def test_other_gh_token_prefixes_are_masked(self):
        stderr = "gho_" + "c" * 40 + " ghu_" + "d" * 36 + " ghs_" + "e" * 36 + " ghr_" + "f" * 36

        error = self.failing_gh_error(stderr)

        self.assertEqual(error.stderr, "*** *** *** ***")

    def test_token_shaped_string_that_is_too_short_is_not_masked(self):
        short_token = "ghp_" + "a" * 35

        error = self.failing_gh_error(f"bad {short_token}")

        self.assertEqual(error.stderr, f"bad {short_token}")

    def test_url_credentials_are_masked(self):
        error = self.failing_gh_error("unable to access https://user:secret@github.com/org/repo")

        self.assertEqual(error.stderr, "unable to access https://***@github.com/org/repo")

    def test_result_stderr_is_masked_and_result_stdout_is_not(self):
        runner, _, _ = make_runner(completed(
            0, f"file holds {CLASSIC_TOKEN}".encode(), f"warn {CLASSIC_TOKEN}".encode()))

        result = runner.gh("issue", "view", "7", check=False)

        self.assertEqual(result.stderr, "warn ***")
        self.assertEqual(result.stdout, f"file holds {CLASSIC_TOKEN}")

    def test_git_error_masks_a_token_in_a_remote_url(self):
        runner, _, _ = make_runner(completed(
            128, b"", b"fatal: unable to access https://x-access-token:secret@github.com/o/r\n"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.git("fetch", cwd="/example/repo")

        self.assertEqual(str(caught.exception),
                         "git fetch failed: fatal: unable to access https://***@github.com/o/r")

    def test_real_fine_grained_token_shape_is_masked_whole(self):
        fine_grained = "github_pat_" + "A" * 22 + "_" + "b" * 59

        error = self.failing_gh_error(f"bad {fine_grained} end")

        self.assertEqual(error.stderr, "bad *** end")

    def test_url_userinfo_without_a_colon_is_masked(self):
        error = self.failing_gh_error("unable to access https://opaque123@github.com/org/repo")

        self.assertEqual(error.stderr, "unable to access https://***@github.com/org/repo")

    def test_url_password_holding_a_raw_at_sign_is_masked_whole(self):
        error = self.failing_gh_error("unable to access https://user:p@ss@github.com/org/repo")

        self.assertEqual(error.stderr, "unable to access https://***@github.com/org/repo")

    def test_scp_style_remote_without_a_scheme_is_not_masked(self):
        error = self.failing_gh_error("unable to access git@github.com:org/repo.git")

        self.assertEqual(error.stderr, "unable to access git@github.com:org/repo.git")

    def test_invalid_json_error_masks_a_token_in_stdout(self):
        runner, _, _ = make_runner(completed(0, f"not json {CLASSIC_TOKEN}".encode()))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("issue", "list", json=True)

        self.assertEqual(caught.exception.stdout, "not json ***")

    def test_cannot_run_message_masks_a_token_in_the_reason(self):
        runner, _, _ = make_runner(FileNotFoundError(f"no such file {CLASSIC_TOKEN}"))

        with self.assertRaises(gh_git.CommandError) as caught:
            runner.gh("issue", "list")

        self.assertEqual(str(caught.exception), "cannot run gh: no such file ***")

    def test_call_with_a_token_value_in_args_is_refused_before_it_starts(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GH_TOKEN": TOKEN_VARIABLES["GH_TOKEN"]}):
            with self.assertRaises(ValueError) as caught:
                runner.gh("issue", "comment", "--body", f"see {TOKEN_VARIABLES['GH_TOKEN']}")

        self.assertEqual(spawn.calls, [])
        self.assertNotIn(TOKEN_VARIABLES["GH_TOKEN"], str(caught.exception))

    def test_call_with_a_token_value_in_what_is_refused_before_it_starts(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"BOARD_GH_TOKEN": BOARD_TOKEN}):
            with self.assertRaises(ValueError):
                runner.gh("issue", "list", what=f"list for {BOARD_TOKEN}")

        self.assertEqual(spawn.calls, [])

    def test_git_call_with_a_token_value_in_args_is_refused_before_it_starts(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GITHUB_TOKEN": TOKEN_VARIABLES["GITHUB_TOKEN"]}):
            with self.assertRaises(ValueError):
                runner.git("push", f"https://{TOKEN_VARIABLES['GITHUB_TOKEN']}@example.com/r",
                           cwd="/example/repo")

        self.assertEqual(spawn.calls, [])

    def test_empty_token_variable_does_not_refuse_an_empty_argument(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GH_TOKEN": ""}):
            runner.gh("issue", "comment", "--body", "")

        self.assertEqual(len(spawn.calls), 1)


SCRIPTS_DIRECTORY = str(Path(__file__).resolve().parent)


def run_python_child(code, *, without=()):
    """Run `code` in a new `python3` process that can import `gh_git`; the process environment is
    this one minus the variables in `without`. Returns the finished process."""
    env = {name: value for name, value in os.environ.items() if name not in without}
    return subprocess.run([sys.executable, "-c", code, SCRIPTS_DIRECTORY], env=env,
                          capture_output=True, text=True, check=False)


CHILD_PREAMBLE = "import os, sys; sys.path.insert(0, sys.argv[1]); import gh_git; "


class TestModeTests(unittest.TestCase):
    def test_real_gh_runner_raises_command_error_without_starting_gh(self):
        with patch("subprocess.run") as start:
            with self.assertRaises(gh_git.CommandError) as caught:
                gh_git.run_gh("api", "user")

        start.assert_not_called()
        self.assertEqual(
            str(caught.exception),
            "cannot run gh: test mode refuses the real gh; use gh_git.using(gh=fake)")
        self.assertIsNone(caught.exception.returncode)

    def test_importing_the_module_with_unittest_loaded_sets_gh_git_test(self):
        child = run_python_child(
            "import os, sys, unittest; sys.path.insert(0, sys.argv[1]); import gh_git; "
            "print(os.environ['GH_GIT_TEST'])", without=("GH_GIT_TEST",))

        self.assertEqual(child.stdout.strip(), "1", child.stderr)

    def test_child_process_started_by_a_test_fails_with_the_test_mode_error(self):
        child = run_python_child(CHILD_PREAMBLE + "gh_git.run_gh('api', 'user')")

        self.assertNotEqual(child.returncode, 0)
        self.assertIn("test mode refuses the real gh", child.stderr)

    def test_gh_git_test_variable_alone_turns_test_mode_on_without_unittest(self):
        child = run_python_child(
            CHILD_PREAMBLE + "print('unittest' in sys.modules, gh_git.test_mode())",
            without=("GH_GIT_TEST",)
        )
        child_with_variable = run_python_child(
            CHILD_PREAMBLE + "print('unittest' in sys.modules, gh_git.test_mode())")

        self.assertEqual(child.stdout.strip(), "False False", child.stderr)
        self.assertEqual(child_with_variable.stdout.strip(), "False True",
                         child_with_variable.stderr)

    def test_test_mode_is_remembered_when_unittest_is_loaded_after_the_module(self):
        child = run_python_child(
            CHILD_PREAMBLE + "import unittest; gh_git.test_mode(); "
            "print(os.environ.get('GH_GIT_TEST'))", without=("GH_GIT_TEST",))

        self.assertEqual(child.stdout.strip(), "1", child.stderr)

    def test_refusal_checks_accept_args_given_as_a_list(self):
        gh_git.refuse_unsafe_call(["project", "list"], None, board=True)

        with self.assertRaises(ValueError):
            gh_git.refuse_unsafe_call(["issue", "list"], None, board=True)

    def test_git_env_allows_only_the_file_protocol_in_test_mode(self):
        runner, spawn, _ = make_runner()

        runner.git("status", cwd="/example/repo", isolated=True)

        self.assertEqual(spawn.calls[0]["env"]["GIT_ALLOW_PROTOCOL"], "file")

    def test_git_push_to_a_non_file_remote_is_refused_in_test_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            gh_git.run_git("init", "-q", "-b", "main", cwd=directory)
            gh_git.run_git("-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "x",
                           cwd=directory)
            gh_git.run_git("remote", "add", "origin", "https://example.invalid/org/repo.git",
                           cwd=directory)

            with self.assertRaises(gh_git.CommandError) as caught:
                gh_git.run_git("push", "origin", "main", cwd=directory)

        self.assertIn("transport 'https' not allowed", caught.exception.stderr)


class UsingTests(unittest.TestCase):
    def setUp(self):
        self.fake_calls = []

    def fake_gh(self, *args, **options):
        self.fake_calls.append((args, options))
        return gh_git.Result(0, "from the fake", "")

    def test_using_sends_gh_calls_to_the_fake_with_their_options(self):
        with gh_git.using(gh=self.fake_gh):
            result = gh_git.run_gh("issue", "list", check=False, board=False)

        self.assertEqual(result.stdout, "from the fake")
        self.assertEqual(self.fake_calls, [(("issue", "list"), {"check": False, "board": False})])

    def test_using_restores_the_previous_runner_on_exit(self):
        runner_before = gh_git.RUNNER

        with gh_git.using(gh=self.fake_gh):
            pass

        self.assertIs(gh_git.RUNNER, runner_before)
        with self.assertRaises(gh_git.CommandError):
            gh_git.run_gh("issue", "list")
        self.assertEqual(self.fake_calls, [])

    def test_using_restores_the_previous_runner_when_the_body_raises(self):
        runner_before = gh_git.RUNNER

        with self.assertRaises(RuntimeError):
            with gh_git.using(gh=self.fake_gh):
                raise RuntimeError("body failed")

        self.assertIs(gh_git.RUNNER, runner_before)

    def test_using_nested_restores_the_outer_fake(self):
        outer_calls = []

        def outer_fake(*args, **options):
            outer_calls.append(args)
            return gh_git.Result(0, "outer", "")

        with gh_git.using(gh=outer_fake):
            with gh_git.using(gh=self.fake_gh):
                gh_git.run_gh("pr", "list")
            gh_git.run_gh("issue", "list")

        self.assertEqual(self.fake_calls, [(("pr", "list"), {})])
        self.assertEqual(outer_calls, [("issue", "list")])

    def test_git_keeps_the_real_runner_inside_using(self):
        with tempfile.TemporaryDirectory() as directory:
            with gh_git.using(gh=self.fake_gh):
                result = gh_git.run_git("init", "-q", cwd=directory)

            self.assertEqual(result.returncode, 0)
            self.assertTrue((Path(directory) / ".git").is_dir())
        self.assertEqual(self.fake_calls, [])


LABEL_LIST = ("label", "list", "--json", "name,color,description")


class FakeGitHubAsGhRunnerTests(unittest.TestCase):
    def setUp(self):
        self.fake = fake_github.FakeGitHub()
        self.fake.add_issue(7, "body")

    def test_fake_accepts_every_keyword_argument_of_gh_through_using(self):
        with gh_git.using(gh=self.fake):
            result = gh_git.run_gh("issue", "edit", "7", "--add-label", "bug", check=True,
                                   board=False, retry=True, cwd="/example/dir", input="text",
                                   json=False, what="the label edit", timeout=5)

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.fake.issues[7]["labels"], ["bug"])

    def test_fake_returns_parsed_json_for_json_true(self):
        self.fake.repo_labels["bug"] = {"name": "bug", "color": "ff0000", "description": ""}

        with gh_git.using(gh=self.fake):
            labels = gh_git.run_gh(*LABEL_LIST, json=True)

        self.assertEqual(labels, [{"name": "bug", "color": "ff0000", "description": ""}])

    def test_fake_refuses_json_with_check_false(self):
        with gh_git.using(gh=self.fake):
            with self.assertRaises(ValueError):
                gh_git.run_gh(*LABEL_LIST, json=True, check=False)

    def test_fake_refuses_a_board_call_on_another_command(self):
        with gh_git.using(gh=self.fake):
            with self.assertRaises(ValueError):
                gh_git.run_gh("issue", "list", board=True)

    def test_fake_refuses_a_token_value_in_the_arguments(self):
        with patch.dict(os.environ, {"GH_TOKEN": TOKEN_VARIABLES["GH_TOKEN"]}):
            with gh_git.using(gh=self.fake):
                with self.assertRaises(ValueError):
                    gh_git.run_gh("issue", "comment", "7", "--body", TOKEN_VARIABLES["GH_TOKEN"])

        self.assertEqual(self.fake.calls, [])

    def test_fake_reuses_the_modules_own_refusal_check(self):
        with patch.object(gh_git, "refuse_unsafe_call",
                          side_effect=ValueError("module check")) as module_check:
            with gh_git.using(gh=self.fake):
                with self.assertRaises(ValueError):
                    gh_git.run_gh(*LABEL_LIST)

        module_check.assert_called_once()

    def test_fake_records_each_call_as_call_with_args_and_board(self):
        with gh_git.using(gh=self.fake):
            gh_git.run_gh(*LABEL_LIST, json=True)
            gh_git.run_gh("project", "list", board=True, check=False)

        self.assertEqual(self.fake.recorded_calls, [
            fake_github.Call(LABEL_LIST, False),
            fake_github.Call(("project", "list"), True),
        ])

    def test_fake_call_record_holds_the_arguments_and_the_board_mark_only(self):
        self.assertEqual(fake_github.Call._fields, ("args", "board"))

    def test_fake_raises_assertion_error_on_a_command_it_does_not_understand(self):
        with gh_git.using(gh=self.fake):
            with self.assertRaises(AssertionError):
                gh_git.run_gh("frobnicate", "everything")

    def test_fake_failure_raises_the_modules_command_error(self):
        self.fake.unauthenticated = True

        with gh_git.using(gh=self.fake):
            with self.assertRaises(gh_git.CommandError) as caught:
                gh_git.run_gh("label", "list")

        self.assertEqual(caught.exception.command, "gh label list")
        self.assertEqual(caught.exception.returncode, 4)
        self.assertTrue(str(caught.exception).startswith("gh label list failed: To get started"))

    def test_fake_returns_the_modules_own_result_type(self):
        with gh_git.using(gh=self.fake):
            result = gh_git.run_gh(*LABEL_LIST)

        self.assertIs(type(result), gh_git.Result)

    def test_fake_masks_tokens_in_the_stderr_of_its_result(self):
        answer = SimpleNamespace(returncode=1, stdout="", stderr=f"bad {CLASSIC_TOKEN}")

        with patch.object(self.fake, "_answer", return_value=answer):
            with gh_git.using(gh=self.fake):
                result = gh_git.run_gh(*LABEL_LIST, check=False)

        self.assertEqual(result.stderr, "bad ***")

    def test_fake_failure_with_check_false_returns_the_result(self):
        self.fake.unauthenticated = True

        with gh_git.using(gh=self.fake):
            result = gh_git.run_gh("label", "list", check=False)

        self.assertEqual(result.returncode, 4)

    def test_fake_rate_limit_answer_is_retried_like_the_module_does(self):
        self.fake.answer_rate_limit(times=2)

        printed = io.StringIO()
        with contextlib.redirect_stderr(printed):
            with gh_git.using(gh=self.fake):
                labels = gh_git.run_gh(*LABEL_LIST, json=True)

        self.assertEqual(labels, [])
        self.assertEqual(self.fake.waits, [60, 60])
        self.assertEqual(printed.getvalue(),
                         "GitHub rate limit; waiting 60s before retry 1/5\n"
                         "GitHub rate limit; waiting 60s before retry 2/5\n")
        self.assertEqual(self.fake.calls, [LABEL_LIST])

    def test_fake_rate_limit_answer_fails_after_five_retries(self):
        self.fake.answer_rate_limit(times=6)

        with contextlib.redirect_stderr(io.StringIO()):
            with gh_git.using(gh=self.fake):
                with self.assertRaises(gh_git.CommandError) as caught:
                    gh_git.run_gh(*LABEL_LIST)

        self.assertEqual(self.fake.waits, [60] * 5)
        self.assertEqual(str(caught.exception),
                         "gh label list failed: HTTP 429: Too Many Requests")

    def test_fake_does_not_retry_a_command_the_module_never_retries(self):
        self.fake.answer_rate_limit(times=1)

        with gh_git.using(gh=self.fake):
            with self.assertRaises(gh_git.CommandError):
                gh_git.run_gh("issue", "create", "--title", "A title")

        self.assertEqual(self.fake.waits, [])

    def test_fake_called_positionally_keeps_its_calls_and_exits_on_failure(self):
        self.fake.unauthenticated = True

        with self.assertRaises(SystemExit):
            self.fake("label", "list")

        self.assertEqual(self.fake.calls, [("label", "list")])


BOOTSTRAP_LABEL_CREATE = ["gh", "label", "create", "Epic", "--repo", "acme/widgets",
                          "--color", "6A0DAD", "--description", "Roadmap entry"]


class FakeGitHubRepositorySettingsTests(unittest.TestCase):
    """The fake as the `run(argv, cwd=None)` the bootstrap still calls."""

    def setUp(self):
        self.fake = fake_github.FakeGitHub()

    def write_body_file(self, text):
        handle, path = tempfile.mkstemp(suffix=".json")
        self.addCleanup(os.remove, path)
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        return path

    def test_fake_answers_an_argv_list_with_the_output_text_of_gh(self):
        answer = self.fake(["gh", "repo", "view", "--json", "nameWithOwner"])

        self.assertEqual(answer, '{"nameWithOwner": "acme/widgets"}')
        self.assertEqual(self.fake.calls, [["gh", "repo", "view", "--json", "nameWithOwner"]])

    def test_a_label_created_by_the_bootstrap_is_listed_through_using(self):
        self.fake(BOOTSTRAP_LABEL_CREATE)

        with gh_git.using(gh=self.fake):
            labels = gh_git.run_gh(*LABEL_LIST, json=True)

        self.assertEqual(labels, [
            {"name": "Epic", "color": "6A0DAD", "description": "Roadmap entry"}])

    def test_a_label_that_already_exists_raises_the_bootstrap_error_text(self):
        self.fake.set_label("epic", "000000", "old")

        with self.assertRaises(gh_git.CommandError) as caught:
            self.fake(BOOTSTRAP_LABEL_CREATE)

        self.assertEqual(str(caught.exception), "label already exists (HTTP 422)")

    def test_writes_and_their_plan_area_are_recorded_but_reads_are_not(self):
        self.fake(["gh", "label", "list", "--json", "name,color,description"])
        self.fake(BOOTSTRAP_LABEL_CREATE)

        self.assertEqual(self.fake.writes, [BOOTSTRAP_LABEL_CREATE])
        self.assertEqual(self.fake.area_log, ["Labels"])

    def test_owner_type_board_and_status_options_are_constructor_settings(self):
        fake = fake_github.FakeGitHub(owner_type="User", status_options=["Planned"])

        status = fake.board["fields"][1]

        self.assertEqual(fake.owner_type, "User")
        self.assertEqual([option["name"] for option in status["options"]], ["Planned"])
        self.assertIsNone(fake_github.FakeGitHub(board=False).board)

    def test_the_request_body_is_read_from_the_input_file_before_it_disappears(self):
        path = self.write_body_file('{"approval_policy": "first_time_contributors"}')
        argv = ["gh", "api", "-X", "PUT",
                "repos/acme/widgets/actions/permissions/fork-pr-contributor-approval",
                "--input", path]

        self.fake(argv)

        self.assertEqual(self.fake.request_bodies,
                         [(argv, {"approval_policy": "first_time_contributors"})])
        self.assertEqual(self.fake.fork_approval, "first_time_contributors")

    def test_the_working_directory_of_an_argv_call_is_recorded(self):
        self.fake(["gh", "repo", "view", "--json", "nameWithOwner"], cwd="/example/repo")

        self.assertEqual(self.fake.cwds, {("gh", "repo", "view"): "/example/repo"})

    def test_the_working_directory_and_timeout_through_using_are_recorded(self):
        with gh_git.using(gh=self.fake):
            gh_git.run_gh("repo", "view", "--json", "url", "--jq", ".url", cwd="/example/repo",
                          timeout=5)

        self.assertEqual(self.fake.cwds, {("gh", "repo", "view"): "/example/repo"})
        self.assertEqual(self.fake.timeouts, {("gh", "repo", "view"): 5})

    def test_a_request_body_on_standard_input_is_recorded_through_using(self):
        args = ("api", "repos/o/r/rulesets", "--input", "-")
        self.fake.fail_on = lambda call: True

        with gh_git.using(gh=self.fake):
            gh_git.run_gh(*args, input='{"name": "x"}', check=False)

        self.assertEqual(self.fake.request_bodies, [(["gh", *args], {"name": "x"})])

    def test_a_write_through_using_is_recorded_with_its_plan_area(self):
        args = ("label", "create", "Epic", "--color", "6A0DAD")

        with gh_git.using(gh=self.fake):
            gh_git.run_gh(*LABEL_LIST)
            gh_git.run_gh(*args)

        self.assertEqual(self.fake.writes, [["gh", *args]])
        self.assertEqual(self.fake.area_log, ["Labels"])

    def test_a_graphql_query_in_a_field_is_not_recorded_as_a_write(self):
        query = ("api", "graphql", "-f", "query=query { viewer { login } }")
        mutation = ("api", "graphql", "-f", "query=mutation { x }")
        self.fake.fail_on = lambda call: True

        with gh_git.using(gh=self.fake):
            gh_git.run_gh(*query, check=False)
            gh_git.run_gh(*mutation, check=False)

        self.assertEqual(self.fake.writes, [["gh", *mutation]])
        self.assertEqual(self.fake.area_log, ["Board"])

    def test_a_request_body_that_is_not_json_is_kept_as_its_text(self):
        args = ("api", "graphql", "--input", "-")
        self.fake.fail_on = lambda call: True

        with gh_git.using(gh=self.fake):
            result = gh_git.run_gh(*args, input="not json", check=False)

        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.fake.request_bodies, [(["gh", *args], "not json")])

    def test_a_request_body_flag_without_input_records_no_body(self):
        args = ("api", "repos/o/r/rulesets", "--input", "-")
        self.fake.fail_on = lambda call: True

        with gh_git.using(gh=self.fake):
            result = gh_git.run_gh(*args, check=False)

        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.fake.request_bodies, [])

    def test_an_argv_command_the_fake_does_not_know_raises_assertion_error(self):
        with self.assertRaises(AssertionError):
            self.fake(["gh", "frobnicate", "everything"])


SETTINGS_RULESETS = "repos/acme/widgets/rulesets"
FORK_APPROVAL = "repos/acme/widgets/actions/permissions/fork-pr-contributor-approval"


def graphql_body(query, **variables):
    """The standard input of a `gh api graphql --input -` call."""
    return json.dumps({"query": query, "variables": variables})


class FakeGitHubBootstrapCommandsTests(unittest.TestCase):
    """Every `gh` command `bootstrap_github` uses, sent through `gh_git.using`."""

    def setUp(self):
        self.fake = fake_github.FakeGitHub()
        self.enterContext(gh_git.using(gh=self.fake))

    def test_repo_view_without_a_filter_names_the_settings_repository(self):
        answer = gh_git.run_gh("repo", "view", "--json", "nameWithOwner", json=True,
                               cwd="/example/repo")

        self.assertEqual(answer, {"nameWithOwner": "acme/widgets"})
        self.assertEqual(self.fake.cwds, {("gh", "repo", "view"): "/example/repo"})

    def test_label_create_list_and_edit_of_the_settings_repository(self):
        gh_git.run_gh("label", "create", "Epic", "--repo", "acme/widgets", "--color", "6A0DAD",
                      "--description", "Roadmap entry")
        gh_git.run_gh("label", "edit", "Epic", "--name", "Epic", "--repo", "acme/widgets",
                      "--color", "000000", "--description", "Changed")

        labels = gh_git.run_gh("label", "list", "--repo", "acme/widgets", "--limit", "500",
                               "--json", "name,color,description", json=True)

        self.assertEqual(labels, [{"name": "Epic", "color": "000000", "description": "Changed"}])
        self.assertEqual(self.fake.area_log, ["Labels", "Labels"])

    def test_an_existing_label_fails_with_the_text_of_gh_on_stderr(self):
        self.fake.set_label("Epic", "000000", "old")

        with self.assertRaises(gh_git.CommandError) as caught:
            gh_git.run_gh("label", "create", "Epic", "--repo", "acme/widgets", "--color",
                          "6A0DAD", "--description", "new")

        self.assertEqual(caught.exception.stderr, "label already exists (HTTP 422)")
        self.assertEqual(str(caught.exception),
                         "gh label create failed: label already exists (HTTP 422)")

    def test_secret_and_variable_names_are_listed(self):
        self.fake.secrets = ["PROJECT_BOARD_TOKEN"]
        self.fake.variables = ["PHASE_SYNC_AUTO_APPLY"]

        secrets = gh_git.run_gh("secret", "list", "--repo", "acme/widgets", "--json", "name",
                                json=True)
        variables = gh_git.run_gh("variable", "list", "--repo", "acme/widgets", "--json", "name",
                                  json=True)

        self.assertEqual(secrets, [{"name": "PROJECT_BOARD_TOKEN"}])
        self.assertEqual(variables, [{"name": "PHASE_SYNC_AUTO_APPLY"}])

    def test_organization_secrets_and_variables_are_listed(self):
        self.fake.org_secrets = ["ORG_SECRET"]

        secrets = gh_git.run_gh(
            "api", "repos/acme/widgets/actions/organization-secrets?per_page=100", json=True)
        variables = gh_git.run_gh(
            "api", "repos/acme/widgets/actions/organization-variables?per_page=100", json=True)

        self.assertEqual(secrets["secrets"], [{"name": "ORG_SECRET"}])
        self.assertEqual(variables["variables"], [])

    def test_the_owner_kind_comes_as_plain_text(self):
        result = gh_git.run_gh("api", "users/acme", "--jq", ".type")

        self.assertEqual(result.stdout, "Organization\n")

    def test_a_ruleset_is_written_from_standard_input_then_listed_and_read(self):
        ruleset = {"name": "Default branch protection", "rules": []}

        gh_git.run_gh("api", "-X", "POST", SETTINGS_RULESETS, "--input", "-",
                      input=json.dumps(ruleset))
        gh_git.run_gh("api", "-X", "PUT", f"{SETTINGS_RULESETS}/11", "--input", "-",
                      input=json.dumps({**ruleset, "enforcement": "active"}))
        listed = gh_git.run_gh(
            "api", f"{SETTINGS_RULESETS}?includes_parents=false&per_page=100", json=True)
        read = gh_git.run_gh("api", f"{SETTINGS_RULESETS}/11", json=True)

        self.assertEqual([entry["id"] for entry in listed], [11])
        self.assertEqual(read["enforcement"], "active")
        self.assertEqual(self.fake.area_log, ["Ruleset", "Ruleset"])
        self.assertEqual(self.fake.writes[0],
                         ["gh", "api", "-X", "POST", SETTINGS_RULESETS, "--input", "-"])

    def test_visibility_and_the_fork_approval_policy_are_read_and_written(self):
        private = gh_git.run_gh("api", "repos/acme/widgets", "--jq", ".private", json=True)
        written = gh_git.run_gh(
            "api", "-X", "PUT", FORK_APPROVAL, "--input", "-",
            input=json.dumps({"approval_policy": "first_time_contributors"}))
        read = gh_git.run_gh("api", FORK_APPROVAL, json=True)

        self.assertIs(private, False)
        self.assertEqual(written.stdout, "")  # GitHub answers 204 with no body
        self.assertEqual(read, {"approval_policy": "first_time_contributors"})
        self.assertEqual(self.fake.area_log, ["Actions"])

    def test_a_graphql_request_on_standard_input_is_answered_and_areas_told_apart(self):
        board = gh_git.run_gh(
            "api", "graphql", "--input", "-", json=True,
            input=graphql_body("query { repositoryOwner(login: $login) { projectV2 } }",
                               login="acme", number=3))
        gh_git.run_gh("api", "graphql", "--input", "-",
                      input=graphql_body("mutation { deleteProjectV2View }",
                                         input={"viewId": "V_Epics"}))

        self.assertEqual(board["data"]["repositoryOwner"]["projectV2"]["id"], "PVT_1")
        self.assertEqual(self.fake.area_log, ["Views"])

    def test_a_view_is_created_from_standard_input(self):
        view = {"name": "Mine", "layout": "board", "filter": "label:Epic"}

        gh_git.run_gh("api", "-X", "POST", "orgs/acme/projectsV2/3/views", "--input", "-",
                      input=json.dumps(view))

        self.assertEqual(self.fake.view_requests, [("orgs/acme/projectsV2/3/views", view)])

    def test_a_settings_call_is_recorded_as_the_argv_the_bootstrap_sends(self):
        gh_git.run_gh("secret", "list", "--repo", "acme/widgets", "--json", "name")

        self.assertEqual(self.fake.calls,
                         [["gh", "secret", "list", "--repo", "acme/widgets", "--json", "name"]])
        self.assertEqual(self.fake.recorded_calls, [fake_github.Call(
            ("secret", "list", "--repo", "acme/widgets", "--json", "name"), False)])

    def test_a_settings_command_the_fake_does_not_know_raises_assertion_error(self):
        for args in (("api", "repos/acme/widgets/topics"),
                     ("api", "-X", "DELETE", "repos/acme/widgets/topics"),
                     ("api", "users/acme/keys"),
                     ("secret", "set", "X", "--repo", "acme/widgets")):
            with self.subTest(args=args):
                with self.assertRaises(AssertionError):
                    gh_git.run_gh(*args)

    def test_an_api_write_outside_repositories_users_and_organizations_has_no_plan_area(self):
        with self.assertRaises(AssertionError):
            gh_git.run_gh("api", "-X", "POST", "gists", "--input", "-", input="{}")

        self.assertEqual(self.fake.area_log, [])

    def test_a_stand_in_run_can_answer_the_calls_made_through_gh_git(self):
        seen = []

        def stand_in(argv, cwd=None):
            seen.append((argv, cwd))
            return '{"nameWithOwner": "example/name"}'

        with gh_git.using(gh=fake_github.ForwardingFakeGitHub(stand_in)):
            answer = gh_git.run_gh("repo", "view", "--json", "nameWithOwner", json=True,
                                   cwd="/example/repo")

        self.assertEqual(answer, {"nameWithOwner": "example/name"})
        self.assertEqual(seen, [(["gh", "repo", "view", "--json", "nameWithOwner"],
                                 "/example/repo")])


class ModuleFunctionTests(unittest.TestCase):
    def test_git_function_runs_real_git_in_the_given_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            result = gh_git.run_git("init", "-q", directory, cwd=directory)

            self.assertEqual(result.returncode, 0)
            self.assertTrue((Path(directory) / ".git").is_dir())


class InputRefusalTests(unittest.TestCase):
    """A token value on standard input is refused like one in the arguments."""

    def test_gh_call_with_a_token_value_in_input_is_refused_before_it_starts(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GH_TOKEN": TOKEN_VARIABLES["GH_TOKEN"]}):
            with self.assertRaises(ValueError) as caught:
                runner.gh("api", "-X", "POST", "x", "-F", "body=@-",
                          input=f"text {TOKEN_VARIABLES['GH_TOKEN']}")

        self.assertEqual(spawn.calls, [])
        self.assertNotIn(TOKEN_VARIABLES["GH_TOKEN"], str(caught.exception))

    def test_git_call_with_a_token_value_in_input_is_refused_before_it_starts(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GITHUB_TOKEN": TOKEN_VARIABLES["GITHUB_TOKEN"]}):
            with self.assertRaises(ValueError):
                runner.git("hash-object", "--stdin", cwd="/example/repo",
                           input=TOKEN_VARIABLES["GITHUB_TOKEN"])

        self.assertEqual(spawn.calls, [])

    def test_fake_refuses_a_token_value_in_input(self):
        fake = fake_github.FakeGitHub()

        with patch.dict(os.environ, {"GH_TOKEN": TOKEN_VARIABLES["GH_TOKEN"]}):
            with gh_git.using(gh=fake):
                with self.assertRaises(ValueError):
                    gh_git.run_gh("api", "-X", "POST", "x", input=TOKEN_VARIABLES["GH_TOKEN"])

        self.assertEqual(fake.calls, [])

    def test_a_call_without_input_is_not_refused(self):
        runner, spawn, _ = make_runner()

        with patch.dict(os.environ, {"GH_TOKEN": TOKEN_VARIABLES["GH_TOKEN"]}):
            runner.gh("issue", "list")

        self.assertEqual(len(spawn.calls), 1)


class RateLimitFormTests(unittest.TestCase):
    def retried_calls(self, stderr):
        runner, spawn, _ = make_runner(completed(1, b"", stderr), completed(0, b"ok"))
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                runner.gh("issue", "list")
            except gh_git.CommandError:
                pass
        return len(spawn.calls)

    def test_gh_does_not_retry_when_the_error_only_echoes_the_limit_text(self):
        echoed = b"could not add label: 'API rate limit exceeded' not found"

        self.assertEqual(self.retried_calls(echoed), 1)

    def test_gh_retries_on_the_graphql_form(self):
        stderr = b"GraphQL: API rate limit exceeded for user ID 1."

        self.assertEqual(self.retried_calls(stderr), 2)

    def test_gh_retries_on_the_api_layout_with_the_status_at_the_end_of_the_line(self):
        stderr = b"gh: Too Many Requests (HTTP 429)"

        self.assertEqual(self.retried_calls(stderr), 2)

    def test_gh_does_not_retry_when_a_status_in_brackets_is_not_at_the_end_of_the_line(self):
        stderr = b"could not read the page (HTTP 429) of the list"

        self.assertEqual(self.retried_calls(stderr), 1)

    def test_gh_retries_on_the_forms_gh_prints_at_the_start_of_a_line(self):
        forms = (
            b"HTTP 403: API rate limit exceeded for user ID 1.",
            b"HTTP 403: You have exceeded a secondary rate limit.",
            b"gh: API rate limit exceeded for user ID 1. (HTTP 403)",
            b"warning\nHTTP 429: Too Many Requests",
        )
        for stderr in forms:
            with self.subTest(stderr=stderr):
                self.assertEqual(self.retried_calls(stderr), 2)


class NeverRetriedCommandTests(unittest.TestCase):
    def test_gh_never_retries_the_project_flags_that_add_or_remove_a_card(self):
        commands = {
            "add project": ("issue", "edit", "7", "--add-project", "Board"),
            "remove project": ("issue", "edit", "7", "--remove-project", "Board"),
            "joined add project": ("issue", "edit", "7", "--add-project=Board"),
            "joined remove project": ("pr", "edit", "7", "--remove-project=Board"),
        }
        for name, args in commands.items():
            with self.subTest(name):
                runner, spawn, _ = make_runner(rate_limited())
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(
                        gh_git.CommandError):
                    runner.gh(*args)

                self.assertEqual(len(spawn.calls), 1)


class CommandNameTests(unittest.TestCase):
    def test_a_header_value_before_the_subcommand_is_not_part_of_the_name(self):
        name = gh_git.command_name("gh", ["-H", "Authorization: token abc", "api", "x"])

        self.assertEqual(name, "gh api")

    def test_an_unknown_option_value_that_is_not_a_plain_word_is_not_part_of_the_name(self):
        name = gh_git.command_name("gh", ["--unknown", "a b: c", "issue", "list"])

        self.assertEqual(name, "gh issue list")

    def test_a_token_value_in_the_name_is_masked(self):
        with patch.dict(os.environ, {"GH_TOKEN": TOKEN_VARIABLES["GH_TOKEN"]}):
            name = gh_git.command_name("git", [TOKEN_VARIABLES["GH_TOKEN"], "status"])

        self.assertNotIn(TOKEN_VARIABLES["GH_TOKEN"], name)
        self.assertIn("***", name)

    def test_the_known_options_still_skip_their_values(self):
        self.assertEqual(gh_git.command_name("git", ["-C", "/example/repo", "status"]),
                         "git status")
        self.assertEqual(gh_git.command_name("gh", ["-R", "o/r", "issue", "list"]),
                         "gh issue list")
        self.assertEqual(gh_git.command_name("git", ["-c", "user.name=t", "commit"]),
                         "git commit")


class UrlCredentialMaskingTests(unittest.TestCase):
    def test_json_holding_an_at_sign_after_a_url_is_left_unchanged(self):
        text = '{"url":"https://example.com","by":"me@x"}'

        self.assertEqual(gh_git.mask_tokens(text), text)

    def test_url_credentials_before_a_quote_or_comma_stop_there(self):
        self.assertEqual(gh_git.mask_tokens('{"u":"https://user:pw@example.com/r"}'),
                         '{"u":"https://***@example.com/r"}')


class FakeGitHubTestModeTests(unittest.TestCase):
    def test_importing_the_fake_puts_the_module_in_test_mode(self):
        child = run_python_child(
            "import os, sys; sys.path.insert(0, sys.argv[1]); import fake_github; "
            "print(os.environ.get('GH_GIT_TEST'))", without=("GH_GIT_TEST",))

        self.assertEqual(child.stdout.strip(), "1", child.stderr)


if __name__ == "__main__":
    unittest.main()
