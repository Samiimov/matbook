"""Run `codex exec` with a fixed output schema, isolated in an empty directory."""

import json
import os
import shutil
import signal
import subprocess
import time
from collections.abc import Callable
from pathlib import Path


class CodexError(Exception):
    """A failure the owner can act on; the message is shown in Matbook."""


class Cancelled(Exception):
    pass


NOT_READY = "Codex not found or not signed in"


def reason_for(output: str, code: int) -> str:
    text = output.lower()
    if "usage limit" in text or "rate limit" in text:
        return "Codex usage limit reached — retry later"
    if "log in" in text or "logged in" in text or "login" in text or "sign in" in text:
        return NOT_READY
    return f"Codex failed (exit {code})"


def run_codex(
    prompt: str,
    images: list[Path],
    schema: Path,
    tmp: Path,
    codex_bin: str = "codex",
    timeout: float = 600,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    executable = shutil.which(codex_bin)
    if not executable:
        raise CodexError(NOT_READY)
    work = tmp / "work"  # Codex sees only this empty directory.
    work.mkdir()
    output, log = tmp / "out.json", tmp / "codex.log"
    argv = [
        executable,
        "exec",
        "-",  # Prompt from stdin. Before -i, which accepts several files.
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--ephemeral",
        "--color",
        "never",
        "-C",
        str(work),
        "--output-schema",
        str(schema),
        "-o",
        str(output),
    ]
    for image in images:
        argv += ["-i", str(image)]
    with open(log, "wb") as out:
        process = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=out,
            stderr=subprocess.STDOUT,
            cwd=work,
            start_new_session=True,
        )
        try:
            process.stdin.write(prompt.encode())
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
                raise CodexError("Codex timed out")
            time.sleep(0.2)
    if process.returncode != 0:
        raise CodexError(
            reason_for(log.read_text(errors="replace"), process.returncode)
        )
    try:
        return json.loads(output.read_text())
    except (OSError, ValueError):
        raise CodexError("AI output rejected: not JSON") from None


def stop(process: subprocess.Popen):
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    except ProcessLookupError:
        pass
