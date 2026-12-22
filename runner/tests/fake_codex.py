#!/usr/bin/env python3
"""Stand-in for `codex exec` used by tests. Never contacts any service.

FAKE_CODEX_MODE: ok (default), limit, login, invalid, sleep.
FAKE_CODEX_LOG: optional file; one JSON line per call with argv, cwd and stdin.
"""

import json
import os
import sys
import time

RESULT = {
    "techniques": [
        {
            "name": "Knee Cut Pass",
            "position": "Half Guard",
            "role": "top",
            "tags": ["halfguard", "kneecut"],
            "steps": [
                {
                    "cue": "Win the underhook",
                    "detail": "Stay chest to chest while controlling the far arm.",
                    "startSec": 1.0,
                    "endSec": 4.0,
                    "stillSec": 2.0,
                    "uncertain": ["Which arm is the underhook?"],
                },
                {
                    "cue": "Slide the knee across",
                    "detail": "Drive the knee over the near thigh toward the mat.",
                    "startSec": 4.0,
                    "endSec": 9.0,
                    "stillSec": 6.0,
                    "uncertain": [],
                },
            ],
        }
    ]
}


COMBINED = {
    "steps": [
        {
            "cue": "Win the underhook",
            "detail": "Both versions start here.",
            "basedOn": [{"version": "V1", "step": 1}, {"version": "V2", "step": 1}],
            "uncertain": [],
            "variations": [
                {
                    "version": "V2",
                    "text": "Frame on the hip first.",
                    "basedOn": [{"version": "V2", "step": 2}],
                }
            ],
        },
        {
            "cue": "Slide the knee across",
            "detail": "",
            "basedOn": [{"version": "V1", "step": 2}],
            "uncertain": [],
            "variations": [],
        },
    ]
}
MATCH = {
    "same": True,
    "reason": "Both describe slicing the knee across from half guard.",
}

CHART = {
    "boxes": [
        {
            "ref": "N1",
            "kind": "position",
            "label": "Half Guard",
            "guide": "",
            "evidence": ["S1"],
        },
        {
            "ref": "N2",
            "kind": "situation",
            "label": "High knee shield",
            "guide": "",
            "evidence": ["S1"],
        },
        {
            "ref": "N3",
            "kind": "technique",
            "label": "Knee cut",
            "guide": "G1",
            "evidence": ["S2", "G1"],
        },
    ],
    "arrows": [
        {
            "from": "N1",
            "to": "N2",
            "kind": "leads-to",
            "label": "if",
            "evidence": ["S1"],
        },
        {
            "from": "N2",
            "to": "N3",
            "kind": "leads-to",
            "label": "",
            "evidence": ["S2"],
        },
    ],
}

ESSAY = {
    "paragraphs": [
        {"text": "The pass begins with the underhook.", "evidence": ["S1", "G1"]},
        {"text": "Only then does the knee slide across.", "evidence": ["S2"]},
    ]
}


TITLES = {"titles": [{"chapter": "C1", "title": "Knee Pin Passing"}]}
HELP = {
    "meaning": "Your guard gets passed",
    "other": "I cannot pass the guard",
    "answered": True,
    "paragraphs": [{"text": "Win the underhook early.", "evidence": ["S1", "G1"]}],
    "techniques": [{"guide": "G1", "reason": "It keeps them from settling."}],
}
ANSWERS = {
    "pick_schema.json": {"videos": ["V1"]},
    "search_schema.json": HELP,
    "titles_schema.json": TITLES,
    "combine_schema.json": COMBINED,
    "match_schema.json": MATCH,
    "chart_schema.json": CHART,
    "essay_schema.json": ESSAY,
    "question_schema.json": {"answered": True, **ESSAY},
}


def main():
    argv = sys.argv[1:]
    if argv == ["login", "status"]:
        signed_in = os.environ.get("FAKE_CODEX_MODE") != "login"
        print("Logged in using ChatGPT" if signed_in else "Not logged in")
        return 0 if signed_in else 1
    prompt = sys.stdin.read() if "-" in argv else ""
    log = os.environ.get("FAKE_CODEX_LOG")
    if log:
        with open(log, "a") as f:
            f.write(
                json.dumps({"argv": argv, "cwd": os.getcwd(), "stdin": prompt}) + "\n"
            )
    mode = os.environ.get("FAKE_CODEX_MODE", "ok")
    if mode == "limit":
        print("ERROR: You've hit your usage limit. Try again later.")
        return 1
    if mode == "login":
        print("Error: Not logged in. Run codex login.")
        return 1
    if mode == "sleep":
        time.sleep(60)
    output = argv[argv.index("-o") + 1]
    schema = os.path.basename(argv[argv.index("--output-schema") + 1])
    result = ANSWERS.get(schema, RESULT)
    with open(output, "w") as f:
        f.write("not json" if mode == "invalid" else json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
