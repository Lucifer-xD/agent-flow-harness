"""Every test run gets its own empty AFH folder.

AFH opens its database and settings when its modules load (the shared engine the API serves), so without this a test
that goes through the API would write into the real ~/.afh of whoever runs the suite. Set before any test imports afh."""
import asyncio
import asyncio.runners
import io
import os
import tempfile

os.environ["AFH_HOME"] = tempfile.mkdtemp(prefix="afh-tests-")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

CLOSE_WAIT = 30


def _close_or_tell(loop: asyncio.AbstractEventLoop) -> None:
    """What asyncio.run does when its loop closes (cancel what still runs, wait for it), with an end to the wait.

    A task that does not end on a cancel used to hold the whole run, with no word, until the time limit. Python on
    Windows never ends a task that is cancelled while it is starting a program, so a test that leaves one behind (a
    background job still at work when the test returns) did exactly that. Now that test fails and names the task."""
    tasks = asyncio.all_tasks(loop)
    if not tasks:
        return
    for t in tasks:
        t.cancel()
    _, stuck = loop.run_until_complete(asyncio.wait(tasks, timeout=CLOSE_WAIT))
    if stuck:
        out = io.StringIO()
        for t in stuck:
            out.write(f"\n{t!r}\n")
            t.print_stack(file=out)
        raise RuntimeError(f"{len(stuck)} task(s) still alive {CLOSE_WAIT}s after the test's loop closed. "
                           f"Let the test wait for its background work before it returns.{out.getvalue()}")
    for t in tasks:  # as asyncio does: an error nobody read is told, not lost
        if not t.cancelled() and t.exception() is not None:
            loop.call_exception_handler({"message": "unhandled exception during asyncio.run() shutdown", "exception": t.exception(), "task": t})


asyncio.runners._cancel_all_tasks = _close_or_tell
