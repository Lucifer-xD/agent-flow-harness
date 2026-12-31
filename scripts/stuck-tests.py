"""Run the tests and, when a test's event loop cannot close, say which task is stuck and where.

    python scripts/stuck-tests.py tests -q -k "claude_code"

asyncio.run() ends by cancelling what is still running and waiting for it. A task that does not end on a cancel
makes the whole run sit there with no word until the time limit. Here that wait is 20 seconds: after it, every task
still alive is printed with its stack and the run stops with exit code 3."""

import asyncio
import asyncio.runners
import os
import sys

import pytest

WAIT = 20


def close_or_tell(loop: asyncio.AbstractEventLoop) -> None:
    tasks = asyncio.all_tasks(loop)
    if not tasks:
        return
    for t in tasks:
        t.cancel()

    async def wait() -> None:
        _, stuck = await asyncio.wait(tasks, timeout=WAIT)
        if stuck:
            err = sys.__stderr__
            print(f"\n{len(stuck)} task(s) did not end {WAIT}s after a cancel:", file=err)
            for t in stuck:
                print("\n" + repr(t), file=err)
                t.print_stack(file=err)
            err.flush()
            os._exit(3)

    loop.run_until_complete(wait())


asyncio.runners._cancel_all_tasks = close_or_tell
sys.path.insert(0, os.getcwd())  # as `python -m pytest` does: the tests import afh from the folder they run in
sys.exit(pytest.main(sys.argv[1:]))
