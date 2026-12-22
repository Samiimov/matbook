import psycopg
from psycopg.types.json import Jsonb
from test_publish import TOKEN

from server import worker
from server.build import build_one

URL = "/api/instructional-builds"


def begin(client, video, **changes):
    body = {
        "videos": [{"id": video, "mode": "transcript-only"}],
        "name": "Camping",
        "instructor": "Coach",
        "focus": "",
        "maxCalls": 10,
    }
    return client.post(URL, json=body | changes)


def index(database, video, starts=(0, 6000, 30000), length=60000, name="lesson.mp4"):
    with psycopg.connect(database) as conn:
        conn.execute(
            """INSERT INTO chapter_indexes(video_id,name,status,revision,chapters,duration_ms)
            VALUES (%s,%s,'completed',1,%s,%s)""",
            (
                video,
                name,
                Jsonb([{"startMs": s, "title": f"Part {s}"} for s in starts]),
                length,
            ),
        )


def made(client):
    (item,) = client.get("/api/instructionals").json()
    return client.get(f"/api/instructionals/{item['id']}").json()


def test_from_nothing_to_instructional(empty, database, lesson):
    root, output, args = lesson
    video = args["videoId"]
    (seen,) = empty.post(f"{URL}/preview", json={"ids": [video]}).json()
    assert (seen["chapters"], seen["calls"], seen["skip"]) == (None, 1, None)
    assert seen["durationMs"] == 12000
    assert empty.get("/api/indexing").json() == []  # looking starts nothing
    assert begin(empty, video).status_code == 202
    (state,) = empty.get(URL).json()
    assert (state["status"], state["settled"], state["videos"]) == ("indexing", 0, 1)
    assert empty.get("/api/instructionals").json() == []
    for _ in range(10):
        if not worker.work_one(database, root, output):
            break
    assert empty.get(URL).json() == []  # done, with nothing to tell
    detail = made(empty)
    assert (detail["name"], detail["instructor"]) == ("Camping", "Coach")
    (part,) = detail["parts"]
    assert (part["startMs"], part["endMs"], part["analysis"]) == (0, 12000, "active")
    (job,) = empty.get("/api/analyses").json()
    assert (job["status"], job["mode"], job["instructor"]) == (
        "waiting",
        "transcript-only",
        "Coach",
    )


def test_reuses_and_skips(empty, database, lesson):
    root, _, args = lesson
    video = args["videoId"]
    index(database, video)
    with psycopg.connect(database) as conn:
        conn.execute(
            """INSERT INTO analyses(video_id,name,start_ms,end_ms,chapter_start_ms,
            chapter_end_ms,mode,status) VALUES (%s,'lesson.mp4',6000,30000,6000,30000,
            'transcript-only','done')""",
            (video,),
        )
    (seen,) = empty.post(f"{URL}/preview", json={"ids": [video, video]}).json()
    assert (seen["chapters"], seen["calls"]) == (3, 1)
    begin(empty, video)
    assert build_one(database, root) and not build_one(database, root)
    detail = made(empty)
    # Six seconds is too short to analyze but still part of the instructional.
    assert [p["analysis"] for p in detail["parts"]] == ["none", "done", "active"]
    assert empty.get(URL).json() == []


def test_call_limit(empty, database, lesson):
    root, _, args = lesson
    index(database, args["videoId"], starts=(0, 20000, 40000))
    begin(empty, args["videoId"], maxCalls=2)
    assert build_one(database, root)
    detail = made(empty)
    assert [p["analysis"] for p in detail["parts"]] == ["active", "active", "none"]
    (note,) = empty.get(URL).json()
    assert note["instructionalId"] == detail["id"]
    assert (
        note["note"]
        == "1 chapter not analyzed: the limit of 2 Codex calls was reached."
    )
    assert empty.delete(f"{URL}/{note['id']}").status_code == 204
    assert empty.get(URL).json() == []
    stopped = empty.post(f"/api/instructionals/{detail['id']}/analyses/cancel").json()
    assert {p["analysis"] for p in stopped["parts"]} == {"none"}
    assert {j["status"] for j in empty.get("/api/analyses").json()} == {"canceled"}


def test_privacy_tightened_while_indexing(empty, database, lesson):
    root, _, args = lesson
    index(database, args["videoId"])
    begin(
        empty,
        args["videoId"],
        videos=[{"id": args["videoId"], "mode": "transcript-stills"}],
    )
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    assert build_one(database, root)
    assert len(made(empty)["parts"]) == 3
    assert empty.get("/api/analyses").json() == []
    assert "local only" in empty.get(URL).json()[0]["note"]
    (seen,) = empty.post(f"{URL}/preview", json={"ids": [args["videoId"]]}).json()
    assert (seen["mode"], seen["calls"]) == ("local-only", 0)


def test_failed_paused_and_canceled_indexing(empty, database, lesson):
    root, _, args = lesson
    video = args["videoId"]
    begin(empty, video)
    empty.post(f"/api/indexing/{video}/pause")
    assert not build_one(database, root)
    assert empty.get(URL).json()[0]["paused"] is True
    empty.post(f"/api/indexing/{video}/cancel")
    assert build_one(database, root)
    (failed,) = empty.get(URL).json()
    assert failed["status"] == "failed" and "could be indexed" in failed["note"]
    assert empty.get("/api/instructionals").json() == []
    empty.delete(f"{URL}/{failed['id']}")
    # Starting again tries the indexing again; canceling the build keeps the index job.
    begin(empty, video)
    (again,) = empty.get(URL).json()
    assert again["status"] == "indexing"
    empty.delete(f"{URL}/{again['id']}")
    assert empty.get("/api/indexing").json()[0]["status"] == "queued"
    assert not build_one(database, root)
    assert empty.delete(f"{URL}/{again['id']}").status_code == 404


def test_bad_requests(empty, lesson):
    video = lesson[2]["videoId"]
    assert begin(empty, "f" * 64).status_code == 409
    assert empty.post(f"{URL}/preview", json={"ids": ["f" * 64]}).status_code == 409
    for bad in ({"videos": []}, {"name": " "}, {"maxCalls": -1}, {"maxCalls": 301}):
        assert begin(empty, video, **bad).status_code == 422, bad
    assert empty.get(URL).json() == [] and empty.get("/api/indexing").json() == []
    del empty.headers["origin"]
    assert begin(empty, video).status_code == 403


def test_codex_limit_pauses_chapters(empty, database, lesson):
    root, output, args = lesson
    empty.app.state.runner_token = "runner-secret"
    index(database, args["videoId"], starts=(0,), length=12000)
    begin(empty, args["videoId"])
    assert build_one(database, root) and worker.prepare_one(database, root, output)

    def claim():
        return empty.post("/api/runner/claim", json={"runner": "r"}, headers=TOKEN)

    job = claim().json()
    empty.post(
        f"/api/runner/jobs/{job['id']}/failure",
        json={"reason": "Codex usage limit reached — retry later"},
        headers=TOKEN | {"X-Lease": job["lease"]},
    )
    (waiting,) = empty.get("/api/analyses").json()
    assert waiting["status"] == "waiting" and "usage limit" in waiting["error"]
    assert claim().status_code == 204  # until the pause ends
    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM settings WHERE key='codex_paused_until'")
    assert claim().json()["id"] == job["id"]
