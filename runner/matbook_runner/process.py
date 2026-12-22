"""Run an AI's command line in an empty directory, with a time limit and cancellation."""

import os
import signal
import subprocess
import time
from collections.abc import Callable
from pathlib import Path


class AIError(Exception):
    """A failure the owner can act on; the message is shown in Matbook."""


class Cancelled(Exception):
    pass


LIMITS = (
    "usage limit",
    "rate limit",
    "hit your limit",
    "limit reached",
    "limit will reset",
)
SIGN_IN = ("log in", "logged in", "login", "sign in", "authenticat", "oauth token")


def not_ready(name: str) -> str:
    return f"{name} not found or not signed in"


def reason_for(name: str, output: str, code: int) -> str:
    """The server pauses this AI's jobs when the reason starts with "<name> usage limit"."""
    text = output.lower()
    if any(phrase in text for phrase in LIMITS):
        return f"{name} usage limit reached — retry later"
    if any(phrase in text for phrase in SIGN_IN):
        return not_ready(name)
    return f"{name} failed (exit {code})"


def execute(
    name: str,
    argv: list[str],
    stdin: bytes,
    work: Path,
    out: Path,
    err: Path | None,
    timeout: float,
    cancelled: Callable[[], bool],
) -> int:
    with open(out, "wb") as stdout, open(err or os.devnull, "wb") as stderr:
        process = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=stdout,
            stderr=stderr if err else subprocess.STDOUT,
            cwd=work,
            start_new_session=True,
        )
        try:
            process.stdin.write(stdin)
            process.stdin.close()
        except BrokenPipeError:
            pass
        deadline = time.monotonic() + timeout
        while process.poll() is None:
            if cancelled():
                stop(process)
                raise Cancelled()
            if time.monotonic() > deadline:
                stop(process)
                raise AIError(f"{name} timed out")
            time.sleep(0.2)
    return process.returncode


def stop(process: subprocess.Popen):
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    except ProcessLookupError:
        pass
