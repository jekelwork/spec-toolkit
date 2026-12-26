#!/usr/bin/env python3
"""Run every `scripts/test_*.py` file in its own process, two files at a time.

    python3 scripts/run_unit_tests.py

`repository_checks.py` runs the unit tests through this. It prints one line per finished file,
the full output of each failed file, then the totals and the names of the failed files. It exits 1
when any file fails or there is no test file.

Standard library only.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
# Do not raise this: more files at once slow down the time-limited tests in
# test_autonomy_hooks.py (four at a time on 2 CPUs broke their limit).
TEST_FILE_WORKERS = 2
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


def unit_test_files_largest_first(root: Path) -> list[Path]:
    """The unit test files under `root/scripts`, largest first so the longest does not start last."""
    return sorted((root / "scripts").glob("test_*.py"),
                  key=lambda path: path.stat().st_size, reverse=True)


def run_unit_test_file(root: Path, name: str) -> UnitTestFileResult:
    """Run one test file in its own `unittest discover` process, with `root` as the directory."""
    started = time.monotonic()
    process = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "scripts", "-p", name],
        cwd=root, check=False, stdin=subprocess.DEVNULL, capture_output=True,
        text=True, encoding="utf-8", errors="replace")
    seconds = time.monotonic() - started

    # unittest reports to stderr. Read only that: stdout is buffered, so in one shared pipe a
    # test's print() would land after the report. The last summary is unittest's own.
    summaries = list(SUMMARY_LINE.finditer(process.stderr))
    tests = skipped = 0
    if summaries:
        tests = int(summaries[-1].group(1))
        skipped_count = SKIPPED_COUNT.search(process.stderr, summaries[-1].end())
        skipped = int(skipped_count.group(1)) if skipped_count else 0
    # No summary means the process ended early. Python 3.11 exits 0 when no test ran.
    ran_nothing = tests == 0 and skipped == 0
    failed = process.returncode != 0 or not summaries or ran_nothing
    return UnitTestFileResult(name, tests, skipped, seconds, failed, process.stdout + process.stderr)


def run_unit_tests(root: Path = ROOT) -> int:
    """Run all unit test files under `root`; return 1 on any failure or no test file, else 0."""
    files = unit_test_files_largest_first(root)
    if not files:
        print(f"No test file found: {root / 'scripts'}/test_*.py")
        return 1

    results = []
    with ThreadPoolExecutor(max_workers=TEST_FILE_WORKERS) as executor:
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
