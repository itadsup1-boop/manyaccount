"""Structured subprocess runner for external CLI tools (FFmpeg, FFprobe, Node, etc.)."""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence


@dataclass(frozen=True)
class ProcessResult:
    command: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str
    elapsed_sec: float

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def run_process(
    command: Sequence[str],
    *,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
    check: bool = False,
) -> ProcessResult:
    """Execute an external command safely without shell interpolation."""
    cmd = tuple(str(part) for part in command)
    started = time.monotonic()
    completed = subprocess.run(
        list(cmd),
        cwd=str(cwd) if cwd else None,
        env=dict(env) if env is not None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    elapsed = round(time.monotonic() - started, 3)
    result = ProcessResult(
        command=cmd,
        returncode=int(completed.returncode),
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
        elapsed_sec=elapsed,
    )
    if check and not result.ok:
        raise RuntimeError(
            f"Command failed ({result.returncode}): {' '.join(cmd[:4])} — {result.stderr[:400]}"
        )
    return result
