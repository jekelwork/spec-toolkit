"""Load sync-task-issues.py, whose hyphenated file name rules out a plain `import`.

Use `sync_task_issues_loader.sync`: every importer shares this one module and its state. A
directly started `sync-task-issues.py` is a separate copy. `check_discoverable_code.py` follows
`x = sync_task_issues_loader.sync` across files, but not a function's result: keep `sync` a
module-level name.
"""

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "sync_task_issues", Path(__file__).with_name("sync-task-issues.py"))
sync = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sync)
