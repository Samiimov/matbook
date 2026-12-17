"""Automatic sections for whole-video analysis, and merging their results.

Pure functions: times are milliseconds from the start of the video.
"""

import itertools
import re

TARGET_MS = 12 * 60_000
WINDOW_MS = 2 * 60_000
OVERLAP_MS = 60_000
MIN_FINAL_MS = 4 * 60_000
SINGLE_BELOW_MS = 15 * 60_000


def split_sections(segments: list[dict], duration_ms: int) -> list[tuple[int, int]]:
    """About 12-minute sections over the speech, cut at the largest pause near each target.

    Each section after the first starts one minute before the previous cut. A final
    section shorter than four minutes joins the previous one.
    """
    if not segments:
        return []
    ordered = sorted(segments, key=lambda s: s["startMs"])
    first = ordered[0]["startMs"]
    last = min(max(s["endMs"] for s in ordered), duration_ms or 1 << 62)
    if last - first < SINGLE_BELOW_MS:
        return [(first, last)]
    # A possible cut is the start of a segment; its weight is the silence before it.
    cuts = [
        (current["startMs"], current["startMs"] - previous["endMs"])
        for previous, current in itertools.pairwise(ordered)
    ]
    sections, start = [], first
    while last - start > TARGET_MS:
        target = start + TARGET_MS
        nearby = [
            (gap, -abs(at - target), at)
            for at, gap in cuts
            if abs(at - target) <= WINDOW_MS and start + OVERLAP_MS < at < last
        ]
        cut = max(nearby)[2] if nearby else target
        sections.append((start, cut))
        start = cut - OVERLAP_MS
    if sections and last - start < MIN_FINAL_MS:
        sections[-1] = (sections[-1][0], last)
    else:
        sections.append((start, last))
    return sections


def name_key(name: str) -> str:
    return " ".join(re.sub(r"[^0-9a-z]+", " ", name.casefold()).split())


def span(technique: dict) -> tuple[int, int]:
    steps = technique["steps"]
    return min(s["startMs"] for s in steps), max(s["endMs"] for s in steps)


def overlap(a: dict, b: dict) -> int:
    return max(0, min(a["endMs"], b["endMs"]) - max(a["startMs"], b["startMs"]))


def merge_techniques(results: list[list[dict]]) -> list[dict]:
    """Merge the same technique found in overlapping or adjacent sections.

    Same normalized name and role, with spans overlapping or within the one-minute
    overlap, become one technique: steps sorted by time, a step mostly covered by an
    already kept step dropped, tags combined, position from the first occurrence.
    The same name taught again later in the video stays a separate technique.
    """
    merged: list[dict] = []
    for section in results:
        for technique in section:
            start, end = span(technique)
            target = next(
                (
                    m
                    for m in merged
                    if (name_key(m["name"]), m["role"])
                    == (name_key(technique["name"]), technique["role"])
                    and start <= span(m)[1] + OVERLAP_MS
                    and span(m)[0] <= end + OVERLAP_MS
                ),
                None,
            )
            if target is None:
                merged.append(
                    {
                        **technique,
                        "steps": list(technique["steps"]),
                        "tags": list(technique["tags"]),
                    }
                )
                continue
            for step in technique["steps"]:
                length = max(step["endMs"] - step["startMs"], 1)
                if all(overlap(step, kept) * 2 <= length for kept in target["steps"]):
                    target["steps"].append(step)
            target["steps"].sort(key=lambda s: (s["startMs"], s["endMs"]))
            target["tags"] += [t for t in technique["tags"] if t not in target["tags"]]
    return merged
