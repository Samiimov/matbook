import itertools

from server.sections import merge_techniques, split_sections

MIN = 60_000


def speech(total_ms, gaps=()):
    """Segments every 10 s (9 s of speech, 1 s gap); `gaps` start a segment later."""
    segments, start = [], 0
    while start < total_ms:
        end = min(start + 9000, total_ms)
        segments.append({"startMs": start, "endMs": end, "text": "x"})
        start += 10_000
    for at in gaps:  # widen the gap before the segment starting at `at`
        for previous, current in itertools.pairwise(segments):
            if current["startMs"] == at:
                previous["endMs"] = at - 9000
    return segments


def test_boundary_at_largest_gap_with_overlap():
    sections = split_sections(speech(40 * MIN, gaps=[11 * MIN + 30_000]), 40 * MIN)
    assert sections[0] == (0, 11 * MIN + 30_000)
    assert sections[1][0] == 10 * MIN + 30_000
    assert sections[-1][1] == 40 * MIN - 1000
    assert all(end - start <= 16 * MIN for start, end in sections)


def test_short_and_empty():
    assert split_sections(speech(14 * MIN), 14 * MIN) == [(0, 14 * MIN - 1000)]
    assert split_sections([], 30 * MIN) == []


def test_short_final_section_joins_previous():
    sections = split_sections(speech(25 * MIN), 25 * MIN)
    assert len(sections) == 2
    assert sections[0] == (0, 12 * MIN)
    assert sections[1] == (11 * MIN, 25 * MIN - 1000)


def technique(name, role, steps, tags=(), position="Half Guard"):
    return {
        "name": name,
        "position": position,
        "role": role,
        "tags": list(tags),
        "steps": [
            {
                "cue": cue,
                "detail": "",
                "startMs": start * 1000,
                "endMs": end * 1000,
                "stillMs": start * 1000,
                "uncertain": [],
                "excerptId": None,
            }
            for cue, start, end in steps
        ],
    }


def test_merge_across_overlap():
    first = technique(
        "Knee Cut Pass",
        "top",
        [("Underhook", 600, 650), ("Knee in", 650, 700)],
        ["halfguard"],
    )
    second = technique(
        "knee-cut  pass",
        "top",
        [("Knee in again", 660, 700), ("Clear foot", 700, 760)],
        ["kneecut"],
        position="Deep Half",
    )
    (merged,) = merge_techniques([[first], [second]])
    assert [s["cue"] for s in merged["steps"]] == ["Underhook", "Knee in", "Clear foot"]
    assert (
        merged["tags"] == ["halfguard", "kneecut"]
        and merged["position"] == "Half Guard"
    )


def test_merge_keeps_separate_teachings_and_roles():
    early = technique("Knee Cut Pass", "top", [("A", 100, 130)])
    late = technique("Knee Cut Pass", "top", [("B", 2000, 2030)])
    bottom = technique("Knee Cut Pass", "bottom", [("C", 110, 140)])
    assert len(merge_techniques([[early, bottom], [late]])) == 3
