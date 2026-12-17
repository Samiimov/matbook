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
