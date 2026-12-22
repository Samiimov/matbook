"""Run `codex exec` with a fixed output schema, isolated in an empty directory."""

import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from .process import AIError, execute, not_ready, reason_for


def signed_in(codex_bin: str = "codex") -> bool:
    executable = shutil.which(codex_bin)
    if not executable:
        return False
    try:
        done = subprocess.run(
            [executable, "login", "status"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    said = (done.stdout + done.stderr).strip().lower()
    return done.returncode == 0 and "not logged in" not in said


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
        raise AIError(not_ready("Codex"))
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
    code = execute("Codex", argv, prompt.encode(), work, log, None, timeout, cancelled)
    if code != 0:
        raise AIError(reason_for("Codex", log.read_text(errors="replace"), code))
    try:
        return json.loads(output.read_text())
    except (OSError, ValueError):
        raise AIError("AI output rejected: not JSON") from None
