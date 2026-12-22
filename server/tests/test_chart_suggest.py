import psycopg
from psycopg.types.json import Jsonb
from test_instructional_chart import arrow, box
from test_instructionals import API, create, indexed, made_by, technique

TOKEN = {"Authorization": "Bearer runner-secret"}


def say(database, video, *segments, start=0, end=12000):
    """A finished chapter analysis with a transcript: (startMs, text) pairs."""
    with psycopg.connect(database) as conn:
        conn.execute(
            """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,status,transcript)
            VALUES (%s,'lesson.mp4',%s,%s,'transcript-only','done',%s)""",
            (
                video,
                start,
                end,
                Jsonb(
                    [
                        {"startMs": at, "endMs": at + 500, "text": text}
                        for at, text in segments
                    ]
                ),
            ),
        )


def setup(empty, database, lesson):
    empty.app.state.runner_token = "runner-secret"
    video = indexed(database, lesson)
    guide = technique(database, "Knee shield pass")
    made_by(database, video, guide, 0, 5000)
    say(
        database,
        video,
        (1000, "If the knee shield is high, step over."),
        (7000, "If it is low, smash."),
    )
    key = create(empty, video).json()["id"]
    return video, str(guide), key, f"{API}/{key}"


def queue(empty, url, **options):
    seen = empty.post(f"{url}/suggest/preview", json=options).json()
    return empty.post(f"{url}/suggest", json=options | {"digest": seen["digest"]})


def claim(empty):
    return empty.post("/api/runner/claim", json={"runner": "r"}, headers=TOKEN)


def answer(empty, job, boxes=(), arrows=()):
    return empty.post(
        f"/api/runner/jobs/{job['id']}/result",
        json={"boxes": list(boxes), "arrows": list(arrows)},
        headers=TOKEN | {"X-Lease": job["lease"]},
    )


def new(ref, kind, label, guide="", evidence=("S1",)):
    return {
        "ref": ref,
        "kind": kind,
        "label": label,
        "guide": guide,
        "evidence": list(evidence),
    }


def join(source, target, kind="leads-to", label="", evidence=("S1",)):
    return {
        "from": source,
        "to": target,
        "kind": kind,
        "label": label,
        "evidence": list(evidence),
    }


HALF = new("N1", "position", "Half Guard")
HIGH = new("N2", "situation", "High knee shield")
PASS = new("N3", "technique", "Whatever Codex calls it", "G1")
GOOD = ([HALF, HIGH, PASS], [join("N1", "N2", label="if"), join("N2", "N3")])


def suggest(empty, url, boxes, arrows):
    assert queue(empty, url).status_code == 202
    job = claim(empty).json()
    assert answer(empty, job, boxes, arrows).json()["ok"]
    return empty.get(f"{url}/chart").json()


def test_preview_and_confirm(empty, database, lesson):
    _, guide, _, url = setup(empty, database, lesson)
    seen = empty.post(f"{url}/suggest/preview", json={}).json()
    assert seen["calls"] == 1 and seen["words"] == 13
    assert [p["reason"] for p in seen["parts"]] == [None, None]
    assert [(g["id"], g["reason"]) for g in seen["guides"]] == [(guide, None)]
    assert claim(empty).status_code == 204  # looking sends nothing
    stale = empty.post(f"{url}/suggest", json={"digest": "x"})
    assert stale.status_code == 409
    assert queue(empty, url).status_code == 202
    assert queue(empty, url).status_code == 409  # one at a time
    state = empty.get(f"{url}/suggest").json()
    assert (state["active"], state["done"], state["total"]) == (True, 0, 1)
    job = claim(empty).json()
    assert (job["kind"], job["stills"], job["mode"]) == ("chart", [], "transcript-only")
    payload = job["payload"]
    assert [s["label"] for p in payload["parts"] for s in p["segments"]] == ["S1", "S2"]
    assert payload["guides"][0]["cues"] == ["Cue"]
    beat = empty.post(
        f"/api/runner/jobs/{job['id']}/heartbeat",
        json={"status": "analyzing"},
        headers=TOKEN | {"X-Lease": job["lease"]},
    ).json()
    assert beat == {"mode": "transcript-only", "canceled": False}
    del empty.headers["origin"]
    assert empty.post(f"{url}/suggest/preview", json={}).status_code == 403


def test_changed_content_needs_a_new_review(empty, database, lesson):
    video, _, _, url = setup(empty, database, lesson)
    seen = empty.post(f"{url}/suggest/preview", json={}).json()
    say(database, video, (2000, "Something new."), start=0, end=6000)
    refused = empty.post(f"{url}/suggest", json={"digest": seen["digest"]})
    assert refused.status_code == 409 and "again" in refused.json()["detail"]


def test_applies_as_suggestions(empty, database, lesson):
    video, guide, _, url = setup(empty, database, lesson)
    chart = suggest(empty, url, *GOOD)
    assert [(b["kind"], b["label"], b["status"]) for b in chart["boxes"]] == [
        ("position", "Half Guard", "suggested"),
        ("situation", "High knee shield", "suggested"),
        ("technique", "Knee shield pass", "suggested"),
    ]
    assert chart["boxes"][2]["techniqueId"] == guide
    assert chart["boxes"][0]["evidence"] == [
        {"videoId": video, "name": "lesson.mp4", "startMs": 1000, "endMs": 1500}
    ]
    assert [(a["label"], a["status"]) for a in chart["arrows"]] == [
        ("if", "suggested"),
        ("", "suggested"),
    ]
    xs = [b["x"] for b in chart["boxes"]]
    assert xs == sorted(xs) and len(set(xs)) == 3
    state = empty.get(f"{url}/suggest").json()
    assert (state["active"], state["done"], state["error"]) == (False, 1, None)
    (listed,) = [j for j in empty.get("/api/analyses").json() if j["kind"] == "chart"]
    assert listed["name"] == "Flow chart: Camping Origins"
    assert url.endswith(listed["targetId"])


def test_bad_references_are_dropped(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    chart = suggest(
        empty,
        url,
        [
            HALF,
            new("N2", "situation", "No source", evidence=["S99"]),
            new("N3", "technique", "Bad guide", "G9"),
            new("N4", "situation", "  "),
            new("N1", "position", "Same ref twice"),
        ],
        [
            join("N1", "N2"),
            join("N1", "N1"),
            join("N1", "B7"),
            join("N1", "N3", evidence=[]),
        ],
    )
    assert [b["label"] for b in chart["boxes"]] == ["Half Guard"]
    assert chart["arrows"] == []
    notes = empty.get(f"{url}/suggest").json()["error"]
    assert "No source" in notes
    assert queue(empty, url).status_code == 202
    job = claim(empty).json()
    bad = empty.post(
        f"/api/runner/jobs/{job['id']}/result",
        json={"boxes": "nope"},
        headers=TOKEN | {"X-Lease": job["lease"]},
    )
    assert bad.json() == {"ok": False}
    assert "rejected" in empty.get(f"{url}/suggest").json()["error"]


def test_rerun_keeps_the_owners_work(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    mine = box(empty, f"{url}/chart", "position", "half  GUARD", x=5, y=7)
    chart = suggest(empty, url, *GOOD)
    assert len(chart["boxes"]) == 3 and chart["boxes"][0] == mine  # reused, untouched
    high = next(b for b in chart["boxes"] if b["kind"] == "situation")
    renamed = empty.patch(
        f"{url}/chart/boxes/{high['id']}", json={"label": "Shield up"}
    ).json()
    assert renamed["status"] == "edited"
    first = chart["arrows"][0]
    empty.patch(f"{url}/chart/arrows/{first['id']}", json={"kind": "counter"})
    before = empty.get(f"{url}/chart").json()
    assert suggest(empty, url, *GOOD) == before


def test_rejections_do_not_return(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    chart = suggest(empty, url, *GOOD)
    half, high, guide = chart["boxes"]
    empty.patch(f"{url}/chart/boxes/{high['id']}", json={"label": "Shield up"})
    assert empty.delete(f"{url}/chart/boxes/{high['id']}").status_code == 204
    assert empty.delete(f"{url}/chart/boxes/{guide['id']}").status_code == 204
    again = suggest(empty, url, *GOOD)
    assert [b["id"] for b in again["boxes"]] == [half["id"]] and again["arrows"] == []
    other = box(
        empty, f"{url}/chart", "situation", "High knee shield"
    )  # by hand is fine
    third = suggest(empty, url, *GOOD)
    assert [(a["from"], a["to"]) for a in third["arrows"]] == [
        (half["id"], other["id"])
    ]
    empty.delete(f"{url}/chart/arrows/{third['arrows'][0]['id']}")
    changed = [HALF, HIGH], [join("N1", "N2", "alternative")]
    assert suggest(empty, url, *changed)["arrows"] == []


def test_accept_one_and_all(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    chart = suggest(empty, url, *GOOD)
    first = chart["boxes"][0]["id"]
    done = empty.patch(f"{url}/chart/boxes/{first}", json={"status": "accepted"})
    assert done.json()["status"] == "accepted"
    line = chart["arrows"][0]["id"]
    done = empty.patch(f"{url}/chart/arrows/{line}", json={"status": "accepted"})
    assert done.json()["status"] == "accepted"
    wrong = empty.patch(f"{url}/chart/boxes/{first}", json={"status": "suggested"})
    assert wrong.status_code == 422
    # Moving a suggestion is not an edit.
    second = chart["boxes"][1]["id"]
    moved = empty.patch(f"{url}/chart/boxes/{second}", json={"x": 9})
    assert moved.json()["status"] == "suggested"
    everything = empty.post(f"{url}/chart/suggested", json={"action": "accept"})
    assert everything.status_code == 204
    chart = empty.get(f"{url}/chart").json()
    assert {i["status"] for i in chart["boxes"] + chart["arrows"]} == {"accepted"}


def test_reject_all_keeps_what_the_owner_connected(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    chart = suggest(empty, url, *GOOD)
    mine = box(empty, f"{url}/chart", label="Mine")
    kept = chart["boxes"][1]["id"]
    assert arrow(empty, f"{url}/chart", mine["id"], kept).status_code == 201
    empty.post(f"{url}/chart/suggested", json={"action": "reject"})
    left = empty.get(f"{url}/chart").json()
    assert {b["id"] for b in left["boxes"]} == {mine["id"], kept}
    assert len(left["arrows"]) == 1
    assert suggest(empty, url, *GOOD) == left


def test_privacy_and_reasons(empty, database, lesson):
    _video, guide, _, url = setup(empty, database, lesson)
    own = str(technique(database, "My own", origin="owner"))
    empty.put(f"{url}/guides/{own}")
    reasons = {
        g["id"]: g["reason"]
        for g in empty.post(f"{url}/suggest/preview", json={}).json()["guides"]
    }
    assert reasons[guide] is None and "you wrote it" in reasons[own]
    ticked = empty.post(f"{url}/suggest/preview", json={"includeOwn": True}).json()
    assert all(g["reason"] is None for g in ticked["guides"])
    # Tightened after confirming: the queued job must not go out.
    assert queue(empty, url).status_code == 202
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    assert claim(empty).status_code == 204
    state = empty.get(f"{url}/suggest").json()
    assert state["active"] is False and "may be sent" in state["error"]
    seen = empty.post(f"{url}/suggest/preview", json={}).json()
    assert seen["calls"] == 0
    assert {p["reason"] for p in seen["parts"]} == {"its video is set to local only"}
    assert queue(empty, url).status_code == 409
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "transcript-only"})
    (lesson[0] / "lesson.mp4").unlink()
    seen = empty.post(f"{url}/suggest/preview", json={}).json()
    assert {p["reason"] for p in seen["parts"]} == {"its video was moved or changed"}


def test_boxes_from_local_only_material_are_not_sent(empty, database, lesson):
    _, _guide, _, url = setup(empty, database, lesson)
    suggest(empty, url, *GOOD)
    own = str(technique(database, "Private idea", origin="owner"))
    box(empty, f"{url}/chart", "technique", "Private idea", techniqueId=own)
    queue(empty, url)
    sent = [b["text"] for b in claim(empty).json()["payload"]["boxes"]]
    assert sent == ["Half Guard", "High knee shield", "Knee shield pass"]


def test_part_without_transcript(empty, database, lesson):
    video = indexed(database, lesson)
    say(database, video, (1000, "Words here."), start=0, end=6000)
    key = create(empty, video).json()["id"]
    seen = empty.post(f"{API}/{key}/suggest/preview", json={}).json()
    assert [p["reason"] for p in seen["parts"]] == [None, "not analyzed yet"]


def test_large_instructional_is_split(empty, database, lesson, monkeypatch):
    from server import chart_suggest

    _, _, _, url = setup(empty, database, lesson)
    monkeypatch.setattr(chart_suggest, "MAX_CHARS", 50)
    assert empty.post(f"{url}/suggest/preview", json={}).json()["calls"] == 2
    assert queue(empty, url).status_code == 202
    one = claim(empty).json()
    assert [len(p["segments"]) for p in one["payload"]["parts"]] == [1]
    answer(empty, one, *GOOD)
    assert empty.get(f"{url}/suggest").json()["done"] == 1
    two = claim(empty).json()
    assert len(two["payload"]["boxes"]) == 3  # sees what the first call added
    answer(empty, two, [HALF], [join("N1", "B2", evidence=["S2"])])
    chart = empty.get(f"{url}/chart").json()
    assert len(chart["boxes"]) == 3 and len(chart["arrows"]) == 2
    monkeypatch.setattr(chart_suggest, "MAX_CALLS", 1)
    assert queue(empty, url).status_code == 409


def test_cancel_retry_and_delete(empty, database, lesson):
    _, _, key, url = setup(empty, database, lesson)
    queue(empty, url)
    job = claim(empty).json()
    assert empty.post(f"{url}/suggest/cancel").status_code == 204
    assert answer(empty, job, *GOOD).status_code == 409
    assert empty.get(f"{url}/chart").json()["boxes"] == []
    retried = empty.post(f"/api/analyses/{job['id']}/retry").json()
    assert retried["status"] == "waiting"  # text jobs have no media to prepare
    job = claim(empty).json()
    assert empty.delete(url).status_code == 204
    assert answer(empty, job, *GOOD).status_code == 409
    empty.post(f"/api/analyses/{job['id']}/retry")
    assert claim(empty).status_code == 204
    assert empty.get(f"{API}/{key}/suggest").status_code == 404


def test_guide_deleted_while_codex_writes(empty, database, lesson):
    _, guide, _, url = setup(empty, database, lesson)
    queue(empty, url)
    job = claim(empty).json()
    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM techniques WHERE id=%s", (guide,))
    cites = [new("N1", "position", "Half Guard", evidence=["S1", "G1"]), PASS]
    assert answer(empty, job, cites).json()["ok"]
    (kept,) = empty.get(f"{url}/chart").json()["boxes"]
    assert kept["label"] == "Half Guard"
    assert all("techniqueId" not in e for e in kept["evidence"])
