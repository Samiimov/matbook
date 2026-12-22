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


CHART = Path(__file__).with_name("chart.md").read_text()


ESSAY = Path(__file__).with_name("essay.md").read_text()
QUESTION = Path(__file__).with_name("question.md").read_text()


def guide_lines(payload: dict) -> str:
    return (
        "\n".join(
            f"{g['label']}: {g['name']} ({g['position']}, {g['role']}): "
            + "; ".join(" ".join(c.split()) for c in g["cues"])
            for g in payload["guides"]
        )
        or "(none)"
    )


def part_lines(payload: dict) -> str:
    lines = []
    for part in payload["parts"]:
        lines.append(f"{part['label']} — {part['title']}")
        lines += [f"  {s['label']}: {s['text']}" for s in part["segments"]]
    return "\n".join(lines)


def build_essay_prompt(payload: dict) -> str:
    return ESSAY.format(
        name=payload["name"],
        instructor=payload["instructor"].strip() or "(not given)",
        guides=guide_lines(payload),
        parts=part_lines(payload),
    )


def build_question_prompt(payload: dict) -> str:
    return QUESTION.format(
        name=payload["name"],
        instructor=payload["instructor"].strip() or "(not given)",
        question=" ".join(payload["question"].split()),
        guides=guide_lines(payload),
        parts=part_lines(payload),
    )


def build_chart_prompt(payload: dict) -> str:
    boxes = [
        f"{b['label']}: {b['kind']}: {b['text']}"
        + (f" (guide {b['guide']})" if b["guide"] else "")
        for b in payload["boxes"]
    ]
    return CHART.format(
        name=payload["name"],
        instructor=payload["instructor"].strip() or "(not given)",
        guides=guide_lines(payload),
        boxes="\n".join(boxes) or "(none)",
        parts=part_lines(payload),
    )


TITLES = Path(__file__).with_name("titles.md").read_text()


def build_titles_prompt(payload: dict) -> str:
    lines, number = [], 0
    for chapter in payload["chapters"]:
        picture = "none"
        if chapter.get("picture"):
            number += 1
            picture = f"Image {number}"
        lines += [
            f"{chapter['label']} at {clock(chapter['startMs'])}",
            f"  Recognized text: {chapter['read']}",
            f"  Picture: {picture}",
            f"  Techniques found: {'; '.join(chapter['techniques']) or '(none)'}",
            f"  Said at the start: {chapter['spoken'] or '(not transcribed)'}",
        ]
    return TITLES.format(chapters="\n".join(lines))


PICK = Path(__file__).with_name("pick.md").read_text()
SEARCH = Path(__file__).with_name("search.md").read_text()


def build_pick_prompt(payload: dict) -> str:
    lines = []
    for video in payload["videos"]:
        lines += [
            video["label"],
            f"  Chapters: {'; '.join(video['chapters']) or '(not indexed)'}",
            f"  Techniques: {'; '.join(video['techniques']) or '(none)'}",
        ]
    return PICK.format(
        problem=" ".join(payload["problem"].split()), videos="\n".join(lines)
    )


def build_search_prompt(payload: dict) -> str:
    lines = []
    for part in payload["parts"]:
        lines.append(f"{part['label']}")
        chapters = sorted(part["chapters"], key=lambda c: c["startMs"])
        for segment in part["segments"]:
            while chapters and chapters[0]["startMs"] <= segment["startMs"]:
                current = chapters.pop(0)
                if not chapters or chapters[0]["startMs"] > segment["startMs"]:
                    lines.append(f"  Chapter: {current['title']}")
            lines.append(f"  {segment['label']}: {segment['text']}")
    return SEARCH.format(
        problem=" ".join(payload["problem"].split()),
        guides=guide_lines(payload),
        parts="\n".join(lines),
    )
