import psycopg
from psycopg.types.json import Jsonb
from test_publish import RESULT, TOKEN, drain

from server import worker

API = "/api/chapter-analyses"


def indexed(database, lesson, starts=(0,), length=12000):
    video = lesson[2]["videoId"]
    chapters = [{"startMs": s, "title": f"Part {i}"} for i, s in enumerate(starts)]
    with psycopg.connect(database) as conn:
        conn.execute(
            """INSERT INTO chapter_indexes(video_id,name,status,revision,chapters,duration_ms)
            VALUES (%s,'lesson.mp4','done',1,%s,%s)""",
            (video, Jsonb(chapters), length),
        )
    return {
        "videoId": video,
        "revision": 1,
        "starts": list(starts),
        "mode": "transcript-stills",
    }


def indexed_args(args):
    return {k: v for k, v in args.items() if k != "approved"}


def test_skip_done_parts_and_reject_superseded_retry(empty, database, lesson):
    args = indexed(database, lesson, length=1200002)
    initial = args | {"approved": [[0, 600001], [600001, 1200002]]}
    assert empty.post(API, json=initial).status_code == 202
    with psycopg.connect(database) as conn:
        conn.execute("UPDATE analyses SET status='done' WHERE start_ms=0")
        old = conn.execute(
            "UPDATE analyses SET status='failed' WHERE start_ms>0 RETURNING id"
        ).fetchone()[0]
    retry = empty.post(API + "/preview", json=args).json()
    assert retry["calls"] == 1 and retry["ranges"][0]["startMs"] == 600001
    assert empty.post(API, json=initial).status_code == 409
    assert (
        empty.post(API, json=args | {"approved": [[600001, 1200002]]}).status_code
        == 202
    )
    assert empty.post(f"/api/analyses/{old}/retry").status_code == 409


def test_nonadjacent_and_split_without_extra_context(empty, database, lesson):
    args = indexed(database, lesson, (0, 6000, 18000, 45000), 1245001)
    assert empty.post(API + "/preview", json=args).status_code == 422
    args["starts"] = [45000, 6000, 6000]
    plan = empty.post(API + "/preview", json=args).json()
    assert plan["calls"] == 3 and plan["stills"] == 50
    assert plan["durationMs"] == 1212001
    args["approved"] = [[6000, 18000], [45000, 645000], [645000, 1245001]]
    assert empty.get("/api/analyses").json() == []
    assert empty.post(API, json=args).status_code == 202
    jobs = sorted(empty.get("/api/analyses").json(), key=lambda j: j["startMs"])
    assert [(j["startMs"], j["endMs"]) for j in jobs] == [
        (6000, 18000),
        (45000, 645000),
        (645000, 1245001),
    ]
    assert empty.post(API, json=args | {"again": True}).status_code == 409
    assert len(empty.get("/api/analyses").json()) == 3
    assert empty.post(API, json=args | {"starts": [18000, 6000]}).status_code == 409
    assert len(empty.get("/api/analyses").json()) == 3


def test_revalidate_selection(empty, database, lesson):
    args = indexed(database, lesson) | {"approved": [[0, 12000]]}
    assert empty.post(API, json=args | {"revision": 2}).status_code == 409
    assert empty.post(API, json=args | {"starts": [1]}).status_code == 409
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "transcript-only"})
    assert empty.post(API + "/preview", json=indexed_args(args)).json()["stills"] == 0
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    assert empty.post(API, json=args).status_code == 409
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "transcript-stills"})
    (lesson[0] / "lesson.mp4").unlink()
    assert empty.post(API, json=args).status_code == 409
    assert empty.get("/api/analyses").json() == []
    del empty.headers["origin"]
    assert empty.post(API, json=args).status_code == 403


def test_chapter_publish_and_repeat(empty, database, lesson):
    root, output, _ = lesson
    args = indexed(database, lesson) | {
        "approved": [[0, 12000]],
        "instructor": " Coach ",
        "focus": " Passing ",
        "mode": "transcript-only",
    }
    assert empty.post(API, json=args).status_code == 202
    empty.app.state.runner_token = "runner-secret"
    assert worker.prepare_one(database, root, output)
    job = empty.post("/api/runner/claim", json={"runner": "test"}, headers=TOKEN).json()
    assert (
        job["startMs"],
        job["endMs"],
        job["instructor"],
        job["focus"],
        job["stills"],
    ) == (0, 12000, "Coach", "Passing", [])
    assert empty.post(
        f"/api/runner/jobs/{job['id']}/result",
        json=RESULT,
        headers=TOKEN | {"X-Lease": job["lease"]},
    ).is_success
    drain(database, root, output)
    (status,) = empty.get(API).json()
    assert (status["startMs"], status["endMs"], status["status"]) == (0, 12000, "done")
    (draft,) = status["drafts"]
    assert draft["name"] == "Knee Cut Pass"
    assert empty.post(API, json=args).status_code == 409
    assert empty.post(API, json=args | {"again": True}).status_code == 202
    (current,) = empty.get(API).json()
    assert current["status"] == "preparing" and current["drafts"] == [draft]
    assert empty.get("/api/techniques/" + draft["id"]).is_success
