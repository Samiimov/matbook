from pathlib import Path

TEMPLATE = Path(__file__).with_name("prompt.md").read_text()


def clock(ms: int) -> str:
    return f"{ms // 60000:02d}:{ms % 60000 / 1000:04.1f}"


def build_prompt(job: dict, segments: list[dict], stills: list[dict]) -> str:
    transcript = "\n".join(
        f"[{clock(s['startMs'])}–{clock(s['endMs'])}] {' '.join(s['text'].split())}"
        for s in segments
    )
    listed = "\n".join(
        f"Image {i}: still at {clock(s['ms'])} ({s['ms'] / 1000:.1f} s)"
        for i, s in enumerate(stills, 1)
    )
    return TEMPLATE.format(
        section_start=f"{job['startMs'] / 1000:.1f}",
        section_end=f"{job['endMs'] / 1000:.1f}",
        tags=", ".join(job["tags"]) or "(none yet)",
        focus=job["focus"].strip() or "(none)",
        instructor=job["instructor"].strip() or "(not given)",
        stills=listed or "(none: transcript only)",
        transcript=transcript or "(no speech detected)",
    )


COMBINE = Path(__file__).with_name("combine.md").read_text()
MATCH = Path(__file__).with_name("match.md").read_text()


def describe(version: dict) -> str:
    lines = [
        (
            f"{version['label']} — taught by {version['teacher']} "
            f"({version['name']}, {version['position']}, {version['role']})"
        )
    ]
    for i, step in enumerate(version["steps"], 1):
        detail = f" — {' '.join(step['detail'].split())}" if step.get("detail") else ""
        lines.append(f"  {i}. {' '.join(step['cue'].split())}{detail}")
        lines += [f"     check in video: {q}" for q in step.get("uncertain", [])]
    return "\n".join(lines)


def build_combine_prompt(payload: dict) -> str:
    return COMBINE.format(
        name=payload["name"],
        versions="\n\n".join(describe(v) for v in payload["versions"]),
    )


def build_match_prompt(payload: dict) -> str:
    def side(t):
        return f"{t['name']} ({t['position']}, {t['role']}): " + "; ".join(t["cues"])

    return MATCH.format(a=side(payload["a"]), b=side(payload["b"]))
