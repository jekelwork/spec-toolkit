"""Load sync-task-issues.py, whose hyphenated file name rules out a plain `import`.

Use `sync_task_issues_loader.sync`. It is loaded once per process as
`sys.modules["sync_task_issues"]`, so every importer shares one module and its state.
`check_discoverable_code.py` follows `x = sync_task_issues_loader.sync` across files, but not a
function's result: keep `sync` a module-level name.
"""

import importlib.util
from pathlib import Path
import sys


def _load_task_issue_sync():
    module = sys.modules.get("sync_task_issues")
    if module is None:
        spec = importlib.util.spec_from_file_location(
            "sync_task_issues", Path(__file__).resolve().parent / "sync-task-issues.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["sync_task_issues"] = module
        spec.loader.exec_module(module)
    return module


sync = _load_task_issue_sync()
