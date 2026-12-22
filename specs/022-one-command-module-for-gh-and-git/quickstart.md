# Quickstart: validating 022

Run from the repository root.

1. Guard: `python3 -m unittest scripts/test_gh_git_guard.py` passes. Plant
   `subprocess.run(["gh", "api", "user"])` in a script that is not on the guard list: the test
   fails naming that file and line. Remove it. `autonomy.py` passes because the guard's
   `SELF_CONTAINED` list names it with its reason; plant `subprocess.run(["gh", "api", "user"])`
   or `shell=True` in it and the guard fails. Remove it.
2. Module: `python3 -m unittest scripts/test_gh_git.py` covers retry (with a stub `sleep`), the
   error form, `check=False`, `json=True`, token routing (`board=True` only) and masking.
3. Whole suite offline: with the network off, `GH_TOKEN`, `GITHUB_TOKEN` and `BOARD_GH_TOKEN`
   unset and `GH_CONFIG_DIR` pointing at an empty temporary directory (so no `gh` login is found),
   run `python3 scripts/repository_checks.py`; it passes (SC-005). Remove the fake from one test:
   it fails with the module's test-mode error, not a network error, both in the suite and when that
   test file runs on its own, and in a script that test starts as a child process (FR-015).
4. No stand-ins for GitHub calls left (SC-002, after Phase 3):
   `grep -nE '(^|[^A-Za-z0-9_])run=|patch\.object\([a-z_]+, "(gh|run_command|gh_json|project_gh|run_gh|run_timed|run_captured)"|\.sync\.gh\b' scripts/test_*.py | grep -v '^scripts/test_repository_checks.py:'`
   prints nothing (`repository_checks.py`'s own `run=` runs the repository's checks, not
   GitHub calls). Tests may still patch `subprocess.run` of a module for a program other than
   `gh` or `git`, and `gh_git.run_git` to inject a Git failure; scripts' own `git` helpers are
   caught by the guard (step 1).
5. Pilot (SC-006, once per Phase): on a scratch pilot repository, run the roadmap sync dry run,
   `python3 scripts/start_work.py <issue>` and, for Phase 2, a fresh bootstrap; compare with the
   same runs before the Phase: same issues, labels, branches and messages, apart from wording.
