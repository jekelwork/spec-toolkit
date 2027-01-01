#!/usr/bin/env python3
"""Run every `test_*.py` file under `scripts/`, a few at a time, each file name in its own process.

A name found in several packages runs once, in one process.

    python3 scripts/run_unit_tests.py

`repository_checks.py` runs the unit tests through this. The largest files start first, after
`test_fresh_export.py` where it exists. It prints one line per finished file,
the full output of each failed file, then the totals and the names of the failed files. It exits 1
when any file fails or there is no test file.

Standard library only.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
# Do not raise these: more files at once slow down the time-limited tests in
# test_autonomy_hooks.py (four at a time on 2 CPUs broke their limit).
LOCAL_TEST_FILE_WORKERS = 2
MAX_CI_TEST_FILE_WORKERS = 4
# Starts before all others, where it exists: it runs the unit tests of an exported copy inside
# itself, so it takes by far the longest although the file is small.
FIRST_STARTED_TEST_FILE = "test_fresh_export.py"
SUMMARY_LINE = re.compile(r"^Ran (\d+) tests? in [\d.]+s$", re.MULTILINE)
SKIPPED_COUNT = re.compile(r"^(?:OK|FAILED|NO TESTS RAN) \(.*?skipped=(\d+)", re.MULTILINE)


@dataclass(frozen=True)
class UnitTestFileResult:
    """The outcome of one test file's run; `failed` covers a run that never reported its tests."""

    name: str
    tests: int
    skipped: int
    seconds: float
    failed: bool
    output: str


def test_file_workers() -> int:
    """How many test files run at once: two, or in CI one per CPU, from two to four."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return LOCAL_TEST_FILE_WORKERS  # a developer's computer also runs other work
    return max(LOCAL_TEST_FILE_WORKERS, min(os.cpu_count() or 0, MAX_CI_TEST_FILE_WORKERS))


def unit_test_files_in_start_order(root: Path) -> list[Path]:
    """One path per unit test file name under `root/scripts`, packages included, in start order.

    `FIRST_STARTED_TEST_FILE` comes first, then the rest, largest first. One run of a name covers
    every package's file of that name, so their sizes add up.
    """
    paths_by_name = {}
    sizes_by_name = Counter()
    for path in sorted((root / "scripts").rglob("test_*.py")):
        paths_by_name.setdefault(path.name, path)
        sizes_by_name[path.name] += path.stat().st_size
    # Size stands in for run time, so that a long run does not start last.
    names = [name for name, _ in sizes_by_name.most_common()]
    names.sort(key=lambda name: name != FIRST_STARTED_TEST_FILE)  # stable: keeps the size order
    return [paths_by_name[name] for name in names]


def run_unit_test_file(root: Path, name: str) -> UnitTestFileResult:
    """Run the test files called `name` in one `unittest discover` process, from `root`."""
    started = time.monotonic()
    process = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "scripts", "-p", name],
        cwd=root, check=False, stdin=subprocess.DEVNULL, capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        # A coloured report (FORCE_COLOR, Python 3.13+) would hide the skip count.
        env={**os.environ, "PYTHON_COLORS": "0"})
    seconds = time.monotonic() - started

    # unittest reports to stderr. Read only that: stdout is buffered, so in one shared pipe a
    # test's print() would land after the report. The last summary is unittest's own.
    summaries = list(SUMMARY_LINE.finditer(process.stderr))
    tests = skipped = 0
    if summaries:
        tests = int(summaries[-1].group(1))
        skipped_count = SKIPPED_COUNT.search(process.stderr, summaries[-1].end())
        skipped = int(skipped_count.group(1)) if skipped_count else 0
    # Nothing ran or skipped also covers a process that ended before its summary.
    # Python 3.11 exits 0 when no test ran.
    ran_nothing = tests == 0 and skipped == 0
    failed = process.returncode != 0 or ran_nothing
    return UnitTestFileResult(name, tests, skipped, seconds, failed, process.stdout + process.stderr)


def run_unit_tests(root: Path = ROOT) -> int:
    """Run all unit test files under `root`; return 1 on any failure or no test file, else 0."""
    files = unit_test_files_in_start_order(root)
    if not files:
        print(f"No test file found: {root / 'scripts'}/test_*.py")
        return 1

    results = []
    with ThreadPoolExecutor(max_workers=test_file_workers()) as executor:
        runs = [executor.submit(run_unit_test_file, root, path.name) for path in files]
        for run in as_completed(runs):
            result = run.result()
            results.append(result)
            status = "FAIL" if result.failed else "ok  "
            print(f"{status} {result.name}: {result.tests} tests, {result.seconds:.1f} s", flush=True)
            if result.failed:
                print(result.output, flush=True)

    tests = sum(result.tests for result in results)
    skipped = sum(result.skipped for result in results)
    print(f"Total: {tests} tests, {skipped} skipped, {len(results)} files")
    failed_names = sorted(result.name for result in results if result.failed)
    if failed_names:
        print(f"Failed: {', '.join(failed_names)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run_unit_tests())
