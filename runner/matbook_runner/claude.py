"""Run `claude -p` with a fixed output schema and no tools, in an empty directory."""

import base64
import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from .process import AIError, execute, not_ready, reason_for

SYSTEM = (
    "You turn the material in the user's message into structured data, following the"
    " instructions at its start. Answer only through the structured output."
)
# Nothing but text in and structured data out: no tools, servers, settings, memory files,
# plugins or saved sessions, whatever the signed-in account or machine has configured.
LOCKED_DOWN = [
    "--tools",
    "",
    "--strict-mcp-config",
    "--setting-sources",
    "",
    "--safe-mode",
    "--disable-slash-commands",
    "--no-session-persistence",
]


def signed_in(claude_bin: str = "claude") -> bool:
    executable = shutil.which(claude_bin)
    if not executable:
        return False
    try:
        done = subprocess.run(
            [executable, "auth", "status"],
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def message(prompt: str, images: list[Path]) -> bytes:
    content = [{"type": "text", "text": prompt}]
    for number, image in enumerate(images, 1):
        # The prompt lists the stills by these numbers.
        content.append({"type": "text", "text": f"Image {number}:"})
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.b64encode(image.read_bytes()).decode(),
                },
            }
        )
    line = {"type": "user", "message": {"role": "user", "content": content}}
    return json.dumps(line).encode() + b"\n"


def final_result(output: str) -> dict | None:
    """The last "result" line of the stream; everything before it is progress."""
    found = None
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            found = event
    return found


def run_claude(
    prompt: str,
    images: list[Path],
    schema: Path,
    tmp: Path,
    claude_bin: str = "claude",
    model: str = "sonnet",
    timeout: float = 600,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    executable = shutil.which(claude_bin)
    if not executable:
        raise AIError(not_ready("Claude"))
    work = tmp / "work"
    work.mkdir()
    out, err = tmp / "claude.jsonl", tmp / "claude.err"
    argv = [
        executable,
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",  # required by stream-json output
        *LOCKED_DOWN,
        "--model",
        model,
        "--system-prompt",
        SYSTEM,
        "--json-schema",
        json.dumps(json.loads(schema.read_text())),
    ]
    code = execute(
        "Claude", argv, message(prompt, images), work, out, err, timeout, cancelled
    )
    result = final_result(out.read_text(errors="replace")) or {}
    if code != 0 or result.get("is_error") or not result:
        # Only its own error text: the material itself may well mention limits or logins.
        said = f"{result.get('result') or ''}\n{err.read_text(errors='replace')}"
        raise AIError(reason_for("Claude", said, code))
    answer = result.get("structured_output")
    if not isinstance(answer, dict):
        raise AIError("AI output rejected: not JSON")
    return answer
