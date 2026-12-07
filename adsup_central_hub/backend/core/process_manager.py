"""Shared subprocess registry and safe process-tree termination across all Hub routers."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from typing import Any

_ACTIVE_PROCESSES: dict[str, Any] = {}


def register_process(name: str, process: Any) -> None:
    """Register or clear a managed background worker process by logical name."""
    if process is None:
        _ACTIVE_PROCESSES.pop(name, None)
    else:
        _ACTIVE_PROCESSES[name] = process


def running_process_count() -> int:
    """Return the number of currently alive managed worker processes."""
    return sum(
        proc is not None and proc.poll() is None
        for proc in _ACTIVE_PROCESSES.values()
    )


def running_process_count_for_prefix(prefix: str) -> int:
    """Return the number of currently alive managed worker processes matching a key prefix."""
    return sum(
        proc is not None and proc.poll() is None
        for name, proc in _ACTIVE_PROCESSES.items()
        if name.startswith(prefix)
    )


def stop_process_tree(process, process_group_id=None, timeout_seconds: int = 5) -> None:
    """Stop a process and every worker it spawned.

    The TikTok scheduler starts account workers with ``Popen`` and redirects
    their output to files. Terminating only the scheduler therefore leaves
    those workers alive. The scheduler is started in its own process group so
    the whole batch can be stopped as one unit.
    """
    if process is None and process_group_id is None:
        return

    if os.name == "nt":
        if process is None:
            return
        # ``/T`` includes descendants; ``/F`` prevents a stuck browser worker
        # from surviving after the operator pressed Stop.
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return

    try:
        if process_group_id is None:
            if process.poll() is not None:
                return
            process_group_id = os.getpgid(process.pid)
        os.killpg(process_group_id, signal.SIGTERM)
    except ProcessLookupError:
        return

    deadline = time.monotonic() + timeout_seconds
    while (
        process is not None
        and process.poll() is None
        and time.monotonic() < deadline
    ):
        time.sleep(0.1)

    if process is None or process.poll() is None:
        try:
            os.killpg(process_group_id, signal.SIGKILL)
        except ProcessLookupError:
            pass


_stop_process_tree = stop_process_tree
