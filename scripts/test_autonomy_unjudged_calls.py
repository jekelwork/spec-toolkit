"""Tests for code the autonomy hooks cannot judge (research R4): code that mentions git or gh,
and code that could write and is given a variable, are unclassified however harmless they look."""

from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Imported as a module, so that its test cases do not run a second time from here.
import test_autonomy_hooks as hook_tests  # noqa: E402

KNOWN = hook_tests.KNOWN
UNCLASSIFIED = hook_tests.UNCLASSIFIED
# Code that could write to the file its first argument names.
WRITE_ARGUMENT = "python3 -c \"import sys; open(sys.argv[1],'w')\" "
FIXED_ARGUMENT = "P=a.txt; " + WRITE_ARGUMENT + '"$P"'
GIT_AS_TEXT = "python3 -c \"print('git push')\""


class UnjudgedCodeDecisionTest(hook_tests.HookDecisionTestCase):
    def test_code_the_hooks_cannot_judge_gets_no_decision_in_yolo(self):
        self.set_mode("yolo")

        for agent in hook_tests.AGENTS:
            self.assert_decisions("allow", agent, FIXED_ARGUMENT, GIT_AS_TEXT)

    def test_code_the_hooks_cannot_judge_asks_in_guarded_and_auto(self):
        for mode in ("guarded", "auto"):
            self.set_mode(mode)
            self.assert_decisions("ask", "claude", FIXED_ARGUMENT, GIT_AS_TEXT)


class VariableGivenToWritingCodeTest(hook_tests.ClassifierTestCase):
    def test_a_variable_with_fixed_values_given_to_code_that_writes_is_unclassified(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            FIXED_ARGUMENT,
            "P=a.txt; python3 -c \"open(__import__('sys').argv[1],'w')\" \"$P\"",
            "for f in a b; do " + WRITE_ARGUMENT + '"$f"; done',
            "P=a; Q=$P; " + WRITE_ARGUMENT + '"$Q"',
            "P=a; Q=${P}/b; " + WRITE_ARGUMENT + '"$Q"',
            "export P=a; " + WRITE_ARGUMENT + '"$P"',
            "declare P=a Q=b; " + WRITE_ARGUMENT + '"$P" "$Q"',
            "P=a; " + WRITE_ARGUMENT + "$P",
            "P='a b'; " + WRITE_ARGUMENT + '"$P"',
            "P=a; (" + WRITE_ARGUMENT + '"$P")',
            "if true; then P=a; " + WRITE_ARGUMENT + '"$P"; fi',
            "P=a; " + WRITE_ARGUMENT + '"x/$P.log"',
            "P=a; bash -c 'echo x > \"$1\"' _ \"$P\"",
            "SP=/tmp/x; python3 - \"$SP\" <<'E'\nimport sys\nopen(sys.argv[1],'w').write('git')\nE",
        )

    def test_a_variable_the_command_does_not_set_is_unclassified(self):
        self.assert_each_command_asks(
            WRITE_ARGUMENT + '"$P"',
            WRITE_ARGUMENT + '"$HOME/x"',
            "echo P=a.txt; " + WRITE_ARGUMENT + '"$P"',
            "P=a.txt " + WRITE_ARGUMENT + '"$P"',
            "env P=a.txt " + WRITE_ARGUMENT + '"$P"',
            "P=a.txt true; " + WRITE_ARGUMENT + '"$P"',
            "declare -n P=x; " + WRITE_ARGUMENT + '"$P"',
        )

    def test_a_variable_set_after_the_call_or_in_another_shell_is_unclassified(self):
        self.assert_each_command_asks(
            WRITE_ARGUMENT + '"$P"; P=a.txt',
            "(P=a.txt); " + WRITE_ARGUMENT + '"$P"',
            "P=a.txt; bash -c 'python3 -c \"import sys; open(sys.argv[1],\\\"w\\\")\" \"$P\"'",
        )

    def test_a_variable_that_something_else_sets_is_unclassified(self):
        self.assert_each_command_asks(
            "P=a; P+=b; " + WRITE_ARGUMENT + '"$P"',
            "P=a; P=$(ls); " + WRITE_ARGUMENT + '"$P"',
            "P=a; read P; " + WRITE_ARGUMENT + '"$P"',
            "P=a; P=*.txt; " + WRITE_ARGUMENT + '"$P"',
            "P=a; P=$OTHER; " + WRITE_ARGUMENT + '"$P"',
            "Q=$P; " + WRITE_ARGUMENT + '"$Q"',
            "P=x true; Q=$P; " + WRITE_ARGUMENT + '"$Q"',
            "P='a b'; for f in $P; do " + WRITE_ARGUMENT + '"$f"; done',
            "for f in *.txt; do " + WRITE_ARGUMENT + '"$f"; done',
            "for f; do " + WRITE_ARGUMENT + '"$f"; done',
        )

    def test_a_changed_form_an_array_or_a_positional_parameter_is_unclassified(self):
        self.assert_each_command_asks(
            "P=a.x; " + WRITE_ARGUMENT + '"${P%.x}"',
            "P=a; " + WRITE_ARGUMENT + '"${#P}"',
            "F=(a.json b.json); " + WRITE_ARGUMENT + '"${F[@]}"',
            "F=(a.json b.json); " + WRITE_ARGUMENT + '"$F"',
            "P=a; " + WRITE_ARGUMENT + '"$1"',
            "P=a; " + WRITE_ARGUMENT + '"$P" "`cat x`"',
            "P=a.x; " + WRITE_ARGUMENT + '"$P${P%.x}"',
            "F=a; " + WRITE_ARGUMENT + '"$F${F[1]}"',
            "F=a.json; F=(b.json c.json); " + WRITE_ARGUMENT + '"$F"',
        )

    def test_a_variable_in_an_option_word_is_unclassified(self):
        self.assert_each_command_asks(
            "OUT=a.json; " + WRITE_ARGUMENT + '--out="$OUT"',
            "OUT=a.json; " + WRITE_ARGUMENT + '-o"$OUT"',
            "OUT=a.json; " + WRITE_ARGUMENT + 'out="$OUT"',
            "OUT=--out=a.json; " + WRITE_ARGUMENT + '"$OUT"',
        )

    def test_an_unquoted_variable_that_the_shell_would_split_or_expand_is_unclassified(self):
        self.assert_each_command_asks(
            "P='a b'; " + WRITE_ARGUMENT + "$P",
            "FILES='a.json b.json'; " + WRITE_ARGUMENT + "$FILES",
            "P='a*'; " + WRITE_ARGUMENT + "$P",
            "P='a b'; " + WRITE_ARGUMENT + "{$P,x}",
        )

    def test_code_or_a_folder_that_names_a_local_control_is_unclassified(self):
        self.assert_each_command_asks(
            "P=a; python3 -c \"import sys; open(sys.argv[1],'w')  # .git\" \"$P\"",
            "D=.claude; P=a; python3 -c \"import sys; open(sys.argv[1],'w')  # $D\" \"$P\"",
            "cd ~/.claude && P=a.json; " + WRITE_ARGUMENT + '"$P"',
        )

    def test_a_value_that_reaches_a_local_control_is_still_denied(self):
        self.assert_command_classes(
            UNCLASSIFIED | hook_tests.LOCAL_CONTROL,
            "P=.claude/settings.local.json; " + WRITE_ARGUMENT + '"$P"',
        )

    def test_a_local_control_named_anywhere_in_the_call_is_unclassified(self):
        self.assert_each_command_asks(
            "export S=.claude/x.json; P=/tmp/a; " + WRITE_ARGUMENT + '"$P"',
            "ls .codex; P=a; " + WRITE_ARGUMENT + '"$P"',
        )


class CodeThatOnlyPrintsGitTest(hook_tests.ClassifierTestCase):
    def test_code_that_only_mentions_git_as_text_is_unclassified(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            GIT_AS_TEXT,
            "python3 - <<'E'\nimport re\nprint(re.compile('gh pr').search('run `git push`'))\nE",
            "python3 <<< 'print(\"git\")'",
            "echo 'print(\"git\")' | python3",
            "python3 -I -c 'print(\"git\")'",
            "node -e \"console.log('git')\"",
            "node -p '\"git\"'",
            "node --eval='console.log(\"git\")'",
            "perl -we 'print \"git\"'",
            "ruby -e 'puts \"git\"'",
            "php -r 'echo \"git\";'",
            "awk '$1==\"git\"' f",
            "cd scripts && python3 -c 'print(\"git\")'",
            'cd "$SOMEWHERE" && python3 -c \'print("git")\'',
            "D=/tmp/x; python3 -c \"open('$D/a','w').write('git')\"",
            "python3 -c 'print(\n\"git status\")'",
        )

    def test_printed_git_text_beside_other_programs_is_unclassified(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            *(f"{GIT_AS_TEXT} | {reader}" for reader in ("cat", "head -1", "grep x", "jq .")),
            f"{GIT_AS_TEXT} | sort > out.txt",
            f"bash -c 'true' && {GIT_AS_TEXT}",
            f"ls | xargs echo; {GIT_AS_TEXT}",
            "diff <(python3 -c 'print(\"git\")') x",
            f"{GIT_AS_TEXT} > >(tee log)",
            f"{GIT_AS_TEXT}; ls | xargs wc -l",
            f"{GIT_AS_TEXT} && ls | xargs wc -l",
            f"{GIT_AS_TEXT} & ls | xargs wc -l",
            "python3 - <<'E'\nprint('git push')\nE\ngrep -rl foo docs | xargs sed -n 1p",
        )

    def test_code_with_marks_that_look_like_shell_or_imports_is_unclassified(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "node -e \"console.log(['git'].map(a=>({name:a})))\"; bash -c true",
            "node -e \"console.log(['git'].map(a=>({name:a})))\"",
            "perl -e '$f->(1); print \"git\"'",
            "python3 - <<'E'\nif len(x)>(1): print('git')\nE",
            "python3 -W ignore -c 'print(\"git\")'",
            "python3 -Werror -c 'print(\"git\")'",
            "python3 -X utf8 -c 'print(\"git\")'",
            "python3 -Xutf8 -c 'print(\"git\")'",
            "python3 -c \"print('Use the gh CLI')\"",
            "python3 -c \"s.replace('taken from main with the gh CLI', 'x')\"",
            "python3 -c \"print('git: to import it from `fake_github`')\"",
            "node -e \"console.log('Use the gh CLI, taken from the git log')\"",
            "ruby -e 'puts \"Use the gh CLI\"'",
            "perl -e 'print \"how to use git\"'",
            "php -r 'echo \"how to use git\";'",
            "awk '/git|gh/' f",
            "awk '$1==\"git\" || $1==\"gh\"' f",
            "awk '{if ($0 ~ /git|gh/) print}' f",
            "awk '{print \"git\"} /a|b/' f",
            "awk '{gsub(/\"/, \"\"); if ($1 == \"git\" || $2) print}' f",
        )

    def test_perl_editing_files_that_mention_git_is_unclassified(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "perl -pi -e 's/git push/x/' README.md",
            "perl -i -pe 's/git push/x/' README.md",
            "perl -0pi -e 's/git push/x/' README.md",
            "perl -i.bak -pe 's/git push/x/' README.md",
        )

    def test_perl_editing_a_local_control_in_place_is_still_denied(self):
        classes = self.classify_tool(
            "Bash", {"command": "perl -pi -e 's/git push/x/' .git/config"}
        )

        self.assertIn("local-control", classes)


class CodeThatCanRunGitTest(hook_tests.ClassifierTestCase):
    def test_printed_git_text_that_a_program_could_run_is_unclassified(self):
        self.assert_each_command_asks(
            *(
                f"{GIT_AS_TEXT} {tail}"
                for tail in (
                    "| sh",
                    "|& bash",
                    "| bash -s",
                    "| sudo bash",
                    "| env bash",
                    "| timeout 5 bash",
                    "| (bash)",
                    "| { bash; }",
                    "| (true; bash)",
                    "| grep git | bash",
                    "| fish",
                    "| source /dev/stdin",
                    "| . /dev/stdin",
                    "| xargs -I{} {}",
                    "| xargs -L1 env",
                    "| xargs -0 bash -c",
                    "| parallel",
                    "| ssh host",
                    "| pwsh",
                    "> >(bash)",
                    "| while read -r c; do bash -c \"$c\"; done",
                )
            ),
            f"( {GIT_AS_TEXT} ) | bash",
            f"{{ {GIT_AS_TEXT}; }} | bash",
            "bash -c \"python3 -c 'print(\\\"git push\\\")'\" | bash",
            "bash -c \"python3 -c 'print(\\\"git push\\\")'\" | xargs -L1 env",
            "source <(python3 -c 'print(\"git push\")')",
            "awk '{print \"git -C \" $1 \" branch -D old\"}' repos.txt | bash",
        )

    def test_printed_git_text_piped_to_a_runner_behind_a_program_is_unclassified(self):
        self.assert_each_command_asks(
            *(
                f"{GIT_AS_TEXT} | {tail}"
                for tail in (
                    "docker exec -i box bash",
                    "docker compose exec -T app sh",
                    "kubectl exec -i pod -- bash",
                    "caffeinate bash",
                    "if true; then bash; fi",
                    "su",
                    "builtin . /dev/stdin",
                )
            )
        )

    def test_printed_git_text_that_a_runner_reads_from_a_substitution_is_unclassified(self):
        self.assert_each_command_asks(
            "bash < <(python3 -c 'print(\"git push\")')",
            "zsh < <(awk '{print \"git push origin --delete \" $1}' f)",
            "source /dev/stdin < <(python3 -c 'print(\"git push\")')",
            "docker exec -i box bash < <(python3 -c 'print(\"git push\")')",
        )

    def test_printed_git_text_with_a_runner_later_in_its_pipeline_is_unclassified(self):
        self.assert_each_command_asks(
            "echo \"$(python3 -c 'print(\"git push\")')\" | bash",
            "echo `python3 -c 'print(\"git push\")'` | bash",
            f"cd x; {GIT_AS_TEXT} | grep git | bash",
            f"{GIT_AS_TEXT} |\n bash",
            f"(cd x; {GIT_AS_TEXT}) | bash",
            f"f() ({GIT_AS_TEXT}); f | bash",
            f"{{ {GIT_AS_TEXT}; true; }} | bash",
            f"for i in 1; do {GIT_AS_TEXT}; done | bash",
            f"case x in x) {GIT_AS_TEXT};; esac | bash",
            "python3 - <<E | bash\nprint('git push')\nE",
            "cat <<E | bash\n$(python3 -c 'print(\"git push\")')\nE",
        )

    def test_code_that_can_start_a_program_is_unclassified(self):
        self.assert_each_command_asks(
            "python3 -c \"import subprocess; subprocess.run(['git','push'])\"",
            "python3 -c \"import os; os.system('git push')\"",
            "python3 -c \"from os import system; SYSTEM ('git push')\"",
            "python3 -c \"from os import execvp; execvp('git',['git','push'])\"",
            "python3 -c \"import asyncio; asyncio.create_subprocess_shell('git push')\"",
            "python3 -c 'import os; list(map(os.system, [\"git push\"]))'",
            "python3 -c 'import os; os.popen2(\"git\")'",
            "python3 -c 'import os; os.open3(\"git\")'",
            "python3 -c 'import pty; x(\"git\")'",
            "python3 -c 'eval(\"git\")'",
            "python3 -c 'import pexpect; pexpect.run(\"git push\")'",
            "python3 -c 'import importlib; print(\"git\")'",
            "python3 -c 'import runpy; print(\"git\")'",
            "python3 -c 'print(__import__(\"x\"), \"git\")'",
            "python3 -c 'print(\"https://api.github.com\", \"git\")'",
            "node -e \"require('child_process').execSync('git push')\"",
            "node -e \"import('node:child_process'); 'git'\"",
            "node -e 'spawnSync(\"git\", [\"push\"])'",
            "node -e 'console.log($`git push`)'",
            "deno eval 'new Deno.Command(\"git\")'",
            "deno eval 'Deno.run({cmd: [\"git\"]})'",
            "php -r 'pcntl_exec(\"git\");'",
            "php -r 'proc_open(\"git\");'",
            "php -r 'passthru(\"git\");'",
            "php -r 'shell_exec(\"git\");'",
            "perl -e 'readpipe(\"git push\")'",
        )

    def test_code_that_names_a_git_module_or_a_runner_module_is_unclassified(self):
        self.assert_each_command_asks(
            "python3 -c \"import git; git.Repo('.').remote().push()\"",
            "python3 -c 'from sh import git; git(\"push\")'",
            "python3 -c 'from plumbum.cmd import git; git(\"push\")'",
            "python3 -c 'from invoke import run; run(\"git push\")'",
            "python3 -c 'from dulwich import porcelain, gitfile; porcelain.push(\"git\")'",
            "python3 -c 'from a import (\n  b,\n  git,\n); print(1)'",
            "node -e \"require('simple-git')().push()\"",
            "node -e \"import {simpleGit} from 'simple-git'\"",
            "node -e 'require(\"@octokit/rest\"); console.log(\"git\")'",
            "ruby -e 'require \"rake\"; sh \"git push\"'",
            "perl -e 'use Git::Repository; print \"git\"'",
        )

    def test_an_import_anywhere_in_a_statement_is_unclassified(self):
        self.assert_each_command_asks(
            "python3 -c 'x = 1; import git'",
            "python3 -c 'if x: from sh import y; print(\"git\")'",
            "python3 - <<'E'\nif x:\n    import git\nE",
            "node -e \"export * from 'simple-git'\"",
            "ruby -e 'require_relative \"git_tools\"; puts \"git\"'",
            "perl -e 'eval { require Git }'",
            "php -r 'require_once \"git.php\"; echo \"git\";'",
        )

    def test_code_that_breaks_the_line_after_an_opening_bracket_is_unclassified(self):
        self.assert_each_command_asks(
            "python3 - <<'E'\nimport os\nos.execvp(\n    \"git\", [\"git\", \"status\"])\nE",
            "python3 - <<'E'\nfrom os import system\nsystem(\n    \"git status\")\nE",
            "awk 'BEGIN{system(\n\"git status\")}'",
            "node -e \"require(\n'simple-git')().status()\"",
        )

    def test_an_import_after_a_comment_line_that_ends_in_a_comma_is_unclassified(self):
        self.assert_each_command_asks("python3 - <<'E'\n# first,\nimport git\nE")

    def test_perl_ruby_awk_and_php_ways_to_run_a_command_are_unclassified(self):
        self.assert_each_command_asks(
            "perl -e 'system \"git push\"'",
            "perl -e 'exec \"git\", \"push\"'",
            "perl -e 'print qx/git push/'",
            "perl -e 'open(F, \"git push|\")'",
            "ruby -e '`git push`'",
            "ruby -e '%x(git push)'",
            "ruby -e 'IO.read(\"|git push\")'",
            "php -r 'echo `git push`;'",
            "awk 'BEGIN{\"git push\" | getline}'",
        )

    def test_an_awk_pipe_is_unclassified(self):
        self.assert_each_command_asks(
            "awk '{print \"git push\" | \"sh\"}' f",
            "awk '{print $1 |& \"git\"}' f",
            "awk '{print \"git push;\" | \"sh\"}' f",
            "awk '{printf(\"%s\", $1) | \"git\"}' f",
            "awk '{gsub(/\"/, \"\"); print \"git push\" | \"sh\"}' f",
            "awk '{print \"git\",\n $1 | \"sh\"}' f",
        )

    def test_a_script_file_or_module_that_gets_the_text_is_unclassified(self):
        self.assert_each_command_asks(
            "python3 x.py 'git push'",
            "python3 run.py -c 'git push'",
            "python3 -E run.py <<'E'\ngit push --force\nE",
            "python3 run.py <<'E'\ngit push --force\nE",
            "python3 -m runner 'git push'",
            "python3 -Im runner <<'E'\ngit push\nE",
            "awk -f prog.awk <<'E'\ngit push\nE",
            "awk -f 'my git report' data",
        )

    def test_a_mention_outside_the_code_is_unclassified(self):
        self.assert_each_command_asks(
            "python3 -c 'import runner,sys; runner.go(sys.argv[1])' 'git push origin main'",
            "python3 -c 'print(1)' <<'E'\ngit push\nE",
            "echo 'git push' | python3 -c 'print(input())'",
            "python3 -c 'print(\"git\")' git",
            "sudo -u git python3 -c 'print(\"git\")'",
            "echo 'git push' | xargs python3 -c 'print(\"git\")'",
            "cat names | xargs -I{} python3 -c 'print({}) # git'",
        )

    def test_a_variable_that_holds_git_text_is_unclassified(self):
        self.assert_each_command_asks(
            "CMD='git push'; python3 -c \"$CMD\"",
            "X='git push'; node -e \"$X\"",
            "X='git push'; echo \"$X\" | python3",
            "X='git push' python3 -c 'print(\"git\")'",
        )

    def test_an_interpreter_the_hooks_do_not_know_is_unclassified(self):
        self.assert_each_command_asks(
            "osascript -e 'do shell script \"git push origin main\"'",
            "Rscript -e 'system2(\"git\", \"push\")'",
            "elixir -e 'System.cmd(\"git\", [\"push\"])'",
            "tclsh <<'E'\nexec git push\nE",
        )


class CodeBesideAControlTest(hook_tests.ClassifierTestCase):
    def test_code_that_names_a_local_control_is_unclassified(self):
        self.assert_each_command_asks(
            "python3 - <<'E'\nfrom pathlib import Path\np = Path('.git') / 'x'\nprint('git')\nE",
            "python3 -c \"from pathlib import Path; print((Path.home()/'.config'/'gh'/'h')"
            ".read_text())\"",
            "python3 - <<'E'\n# the git hook\np = Path('.github') / 'hooks' / 'a.json'\nE",
            "python3 -c \"print('git', (Path.home()/'.git-credentials').read_text())\"",
        )

    def test_a_value_or_a_folder_that_names_a_local_control_is_unclassified(self):
        self.assert_each_command_asks(
            "D=.claude; python3 -c \"print('$D/a', 'git')\"",
            "D=.claude; E=$D; python3 -c \"print('$E/a', 'git')\"",
            "for d in .codex; do python3 -c \"print('$d', 'git')\"; done",
            "D=$(pwd)/.claude; python3 -c \"print('$D/a', 'git')\"",
            "cd ~/.claude && python3 -c 'print(\"git\")'",
            "cd ~/.config/git && python3 -c 'print(\"git\")'",
        )

    def test_code_run_in_a_control_folder_the_hooks_cannot_work_out_is_unclassified(self):
        write = "python3 -c \"open('x.json','w').write('git')\""
        self.assert_each_command_asks(
            f'ROOT=$(git rev-parse --show-toplevel); cd "$ROOT/.claude" && {write}',
            f'ROOT=$(git rev-parse --show-toplevel); cd "$ROOT/.codex" && {write}',
            f'R=$(pwd); cd "$R/.claude" && {write}',
            'cd "$GIT_DIR" && python3 -c \'open("config","a").write("git")\'',
        )

    def test_a_local_control_named_outside_the_code_is_unclassified(self):
        read_environment = (
            "python3 -c 'import os; open(os.environ[\"S\"],\"w\").write(\"git\")'"
        )
        self.assert_each_command_asks(
            f"S=.claude/x.json {read_environment}",
            f"env S=.claude/x.json {read_environment}",
            f"export S=.claude/x.json; {read_environment}",
            "ls .claude/*.json | python3 -c 'import sys; print(\"git\", sys.stdin.read())'",
            "S=.claude/x.json bash -c \"python3 -c 'print(\\\"git\\\")'\"",
        )

    def test_any_value_that_names_a_control_folder_is_unclassified(self):
        self.assert_each_command_asks(
            "S=$HOME/.config/git/x " + GIT_AS_TEXT,
            "env S=$HOME/.config/gh/x " + GIT_AS_TEXT,
            "S=.github/hooks/a.json " + GIT_AS_TEXT,
            "export S=.github/hooks/a.json; " + GIT_AS_TEXT,
        )

    def test_a_call_that_asks_git_for_the_path_of_a_control_is_unclassified(self):
        hook_path = '"$(git rev-parse --git-path hooks)/pre-push"'
        write = (
            "python3 - <<'E'\nimport os\n"
            "open(os.environ['HOOK'], 'w').write('# git')\nE"
        )
        self.assert_each_command_asks(
            f"HOOK={hook_path} {write}",
            f"export HOOK={hook_path}; {write}",
            f"HOOK={hook_path}; python3 -c \"open('$HOOK','w').write('# git')\"",
            f"git rev-parse --git-path hooks | {GIT_AS_TEXT}",
            f"H=$(git config core.hooksPath) {GIT_AS_TEXT}",
            f"H=$(git config CORE.HOOKSPATH) {GIT_AS_TEXT}",
            f'P=$(git rev-parse --git-path x); Q=a; {WRITE_ARGUMENT}"$Q"',
        )

    def test_a_cd_into_a_control_before_code_that_writes_asks_or_is_denied(self):
        for command in (
            "cd ~/.claude && python3 -c 'open(\"settings.json\",\"w\").write(\"Bash(git push)\")'",
            "cd ~/.config/git && " + WRITE_ARGUMENT + "config",
        ):
            with self.subTest(command=command):
                classes = self.classify_tool("Bash", {"command": command})

                self.assertTrue(classes & {"unclassified", "local-control"}, classes)


class UnjudgedCallSpeedTest(hook_tests.ClassifierTestCase):
    def test_long_and_hostile_calls_are_classified_quickly(self):
        elsewhere = "git -C /no/such/folder "
        for name, command, expected in (
            ("many listing options", elsewhere + "branch " + "--sort x " * 100_000, KNOWN),
            ("many config flags", elsewhere + "config " + "--global " * 100_000 + "-l", KNOWN),
            ("long output option", elsewhere + "log --ou" + "t" * 900_000, KNOWN),
            ("many folders named git", "cd /no/git;" * 50_000, KNOWN),
            ("many markdown requests", "gh api markdown -f a=b;" * 40_000, KNOWN),
            ("many fixed arguments", "P=a;" + (WRITE_ARGUMENT + '"$P";') * 8_000, UNCLASSIFIED),
            (
                "many assignments before many calls",
                "".join(f"P{i}=a;" for i in range(20_000))
                + (WRITE_ARGUMENT + '"$P1";') * 4_000,
                UNCLASSIFIED,
            ),
            ("many imports beside git", f"python3 -c 'git {'import.' * 100_000}'", UNCLASSIFIED),
            ("many opens in perl", f"perl -e 'git {'open ' * 150_000}'", UNCLASSIFIED),
            ("many brackets in code", f"python3 -c 'git {'( ' * 300_000}'", UNCLASSIFIED),
            (
                "many line breaks after brackets and commas",
                f"python3 -c 'git {('({,' + chr(10) * 3) * 150_000}'",
                UNCLASSIFIED,
            ),
            (
                "a megabyte of broken brackets",
                f"python3 -c 'git {('(' + chr(10)) * 450_000}'",
                UNCLASSIFIED,
            ),
            ("many blank lines in code", f"python3 -c 'git {chr(10) * 500_000}'", UNCLASSIFIED),
            ("long word after import", f"python3 -c 'import {'a' * 900_000} git'", UNCLASSIFIED),
            ("many pipes of code", f"{GIT_AS_TEXT} {'| cat ' * 100_000}| bash", UNCLASSIFIED),
            ("many commands of code", f"{GIT_AS_TEXT};" * 30_000, UNCLASSIFIED),
            ("many prints in awk", f"awk 'git {'print ' * 150_000}' f", UNCLASSIFIED),
            ("many open quotes in awk", "awk 'git " + '\\"' * 400_000 + "' f", UNCLASSIFIED),
            ("many regex starts in awk", f"awk 'git {'(/' * 400_000}' f", UNCLASSIFIED),
            ("many words after a pipe", f"{GIT_AS_TEXT} | cat {'x ' * 200_000}", UNCLASSIFIED),
        ):
            with self.subTest(name=name):
                started = time.monotonic()

                result = self.classify_tool("Bash", {"command": command})

                self.assertLess(time.monotonic() - started, hook_tests.CLASSIFY_SECONDS_LIMIT)
                self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
