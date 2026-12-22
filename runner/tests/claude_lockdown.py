"""Runs in the runner container against the real Claude CLI, which is not signed in there."""

import json
import subprocess
import tempfile

from matbook_runner.claude import LOCKED_DOWN, message, signed_in

assert not signed_in("claude")
stream = ["--input-format", "stream-json", "--output-format", "stream-json"]
done = subprocess.run(
    ["claude", "-p", *stream, "--verbose", *LOCKED_DOWN]
    + ["--json-schema", '{"type":"object"}'],
    input=message("Hello", []),
    capture_output=True,
    cwd=tempfile.mkdtemp(),
    timeout=60,
    check=False,
)
events = [json.loads(line) for line in done.stdout.splitlines()]
start = next(e for e in events if e.get("subtype") == "init")
assert start["tools"] == ["StructuredOutput"] and not start["mcp_servers"], start
assert "Not logged in" in events[-1]["result"], events[-1]
