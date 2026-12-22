import psycopg
from test_build import begin, index
from test_chart_suggest import setup
from test_publish import RESULT, TOKEN, drain

from server.build import build_one
from server.worker import prepare_one


def claim(client, *ais):
    body = {"runner": "r"} | ({"ais": list(ais)} if ais else {})
    return client.post("/api/runner/claim", json=body, headers=TOKEN)


def fail(client, job, reason):
    return client.post(
        f"/api/runner/jobs/{job['id']}/failure",
        json={"reason": reason},
        headers=TOKEN | {"X-Lease": job["lease"]},
    )


def test_default_and_what_is_signed_in(empty):
    empty.app.state.runner_token = "runner-secret"
    assert empty.get("/api/ai").json() == {"default": "codex", "ready": []}
    assert (
        empty.put("/api/ai", json={"default": "claude"}).json()["default"] == "claude"
    )
    assert empty.put("/api/ai", json={"default": "other"}).status_code == 422
    claim(empty, "claude")
    assert empty.get("/api/ai").json() == {"default": "claude", "ready": ["claude"]}
    assert empty.get("/api/runner-status").json()["ais"] == ["claude"]
    claim(empty)  # a runner from before Claude
    assert empty.get("/api/ai").json()["ready"] == ["codex"]
    del empty.headers["origin"]
    assert empty.put("/api/ai", json={"default": "codex"}).status_code == 403


def test_a_job_waits_for_its_own_ai(empty, database, lesson):
    root, output, args = lesson
    empty.app.state.runner_token = "runner-secret"
    made = empty.post("/api/analyses", json=args | {"ai": "claude"}).json()
    assert made["ai"] == "claude"
    assert empty.post("/api/analyses", json=args | {"ai": "x"}).status_code == 422
    assert prepare_one(database, root, output)
    assert claim(empty, "codex").status_code == 204
    assert claim(empty).status_code == 204
    job = claim(empty, "codex", "claude").json()
    assert (job["id"], job["ai"]) == (made["id"], "claude")
    empty.post(
        f"/api/runner/jobs/{job['id']}/result",
        json=RESULT,
        headers=TOKEN | {"X-Lease": job["lease"]},
    )
    drain(database, root, output)
    done = empty.get(f"/api/analyses/{made['id']}").json()
    guide = empty.get("/api/techniques/" + done["drafts"][0]).json()
    assert guide["sources"][0]["notes"].startswith("AI draft by Claude from 0:00")


def test_limits_are_separate(empty, database, lesson):
    root, output, args = lesson
    empty.app.state.runner_token = "runner-secret"
    index(database, args["videoId"], starts=(0,), length=12000)
    begin(empty, args["videoId"], ai="claude")
    assert build_one(database, root)
    empty.post("/api/analyses", json=args)  # Codex, by default
    while prepare_one(database, root, output):
        pass
    both = ("codex", "claude")
    job = claim(empty, *both).json()
    assert job["ai"] == "claude"
    fail(empty, job, "Claude usage limit reached — retry later")
    other = claim(empty, *both).json()
    assert other["ai"] == "codex"  # not held up
    # Another AI's message is an ordinary failure, not a pause.
    fail(empty, other, "Claude usage limit reached — retry later")
    states = {j["ai"]: j["status"] for j in empty.get("/api/analyses").json()}
    assert states == {"claude": "waiting", "codex": "failed"}
    assert claim(empty, *both).status_code == 204
    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM settings WHERE key='claude_paused_until'")
    again = claim(empty, *both).json()
    assert (again["id"], again["ai"]) == (job["id"], "claude")  # never switched


def test_every_text_job_keeps_the_choice(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    seen = empty.post(f"{url}/suggest/preview", json={}).json()
    chosen = {"digest": seen["digest"], "ai": "claude"}
    assert empty.post(f"{url}/suggest", json=chosen).status_code == 202
    seen = empty.post(f"{url}/essay/preview").json()
    chosen = {"digest": seen["digest"], "ai": "claude"}
    assert empty.post(f"{url}/essay", json=chosen).status_code == 202
    asked = {"question": "Why?", **chosen}
    assert empty.post(f"{url}/questions", json=asked).status_code == 202
    assert {
        j["ai"] for j in empty.get("/api/analyses").json() if j["kind"] != "section"
    } == {"claude"}
    assert empty.get(f"{url}/suggest").json()["ai"] == "claude"
    assert empty.get(f"{url}/questions").json()[0]["ai"] == "claude"
    jobs = {}
    while (found := claim(empty, "claude")).status_code == 200:
        jobs[found.json()["kind"]] = found.json()
    assert set(jobs) == {"chart", "essay", "question"}
    job = jobs["essay"]
    empty.post(
        f"/api/runner/jobs/{job['id']}/result",
        json={"paragraphs": [{"text": "Text.", "evidence": ["S1"]}]},
        headers=TOKEN | {"X-Lease": job["lease"]},
    )
    assert empty.get(f"{url}/essay").json()["essay"]["ai"] == "claude"


def test_whole_video_request(empty, database, lesson):
    from server.worker import work_one

    root, output, _ = lesson
    empty.app.state.runner_token = "runner-secret"
    made = empty.post("/api/requests", json={"path": "lesson.mp4", "ai": "claude"})
    assert made.json()["ai"] == "claude"
    for _ in range(4):
        work_one(database, root, output)
    # Whisper needs no AI sign-in.
    job = claim(empty, "codex").json()
    assert job["kind"] == "transcribe"
    empty.post(
        f"/api/runner/jobs/{job['id']}/transcript",
        json={"segments": [{"startMs": 0, "endMs": 9000, "text": "Slide the knee."}]},
        headers=TOKEN | {"X-Lease": job["lease"]},
    )
    for _ in range(6):
        work_one(database, root, output)
    assert claim(empty, "codex").status_code == 204
    (state,) = empty.get("/api/requests").json()
    assert state["live"] == "Waiting: the runner is not signed in to Claude"
    assert claim(empty, "claude").json()["ai"] == "claude"
    assert "Claude is working" in empty.get("/api/requests").json()[0]["live"]
