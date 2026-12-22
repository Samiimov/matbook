#!/usr/bin/env python3
"""Stand-in for `claude -p` used by tests. Never contacts any service.

FAKE_CLAUDE_MODE: ok (default), limit, login, invalid, sleep.
FAKE_CLAUDE_LOG: optional file; one JSON line per call with argv, cwd and stdin.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fake_codex import CHART, COMBINED, ESSAY, HELP, MATCH, RESULT, TITLES


def answer(schema):
    properties = schema["properties"]
    if "meaning" in properties:
        return HELP
    if "videos" in properties:
        return {"videos": ["V1"]}
    if "techniques" in properties:
        return RESULT
    if "boxes" in properties:
        return CHART
    if "titles" in properties:
        return TITLES
    if "same" in properties:
        return MATCH
    if "steps" in properties:
        return COMBINED
    return ({"answered": True} if "answered" in properties else {}) | ESSAY


def main():
    argv = sys.argv[1:]
    mode = os.environ.get("FAKE_CLAUDE_MODE", "ok")
    if argv == ["auth", "status"]:
        return 1 if mode == "login" else 0
    message = sys.stdin.read()
    if log := os.environ.get("FAKE_CLAUDE_LOG"):
        line = {"argv": argv, "cwd": os.getcwd(), "stdin": message}
        with open(log, "a") as f:
            f.write(json.dumps(line) + "\n")
    if mode == "sleep":
        time.sleep(60)
    result = {"type": "result", "subtype": "success", "is_error": False, "result": ""}
    if mode == "limit":
        result |= {"is_error": True, "result": "You've hit your limit · resets 3pm"}
    elif mode == "login":
        result |= {"is_error": True, "result": "Not logged in · Please run /login"}
    elif mode == "broken":
        result |= {"is_error": True, "result": "Something else"}
    elif mode != "invalid":
        schema = json.loads(argv[argv.index("--json-schema") + 1])
        result["structured_output"] = answer(schema)
    # Words of the material must never be mistaken for the CLI's own errors.
    said = {"type": "assistant", "message": {"content": "usage limit, please log in"}}
    print(json.dumps({"type": "system", "subtype": "init"}))
    print(json.dumps(said))
    print(json.dumps(result))
    return 1 if result["is_error"] else 0


if __name__ == "__main__":
    sys.exit(main())
