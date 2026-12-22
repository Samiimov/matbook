import psycopg
import pytest

TOKEN = {"Authorization": "Bearer runner-secret"}


@pytest.fixture
def waiting(empty, database, lesson):
    from server.worker import prepare_one

    root, output, args = lesson
    empty.app.state.runner_token = "runner-secret"
    key = empty.post("/api/analyses", json=args | {"focus": "Knee cut"}).json()["id"]
    assert prepare_one(database, root, output)
    return key


def claim(client, runner="r1"):
    response = client.post("/api/runner/claim", json={"runner": runner}, headers=TOKEN)
    assert response.status_code in (200, 204), response.text
    return response.json() if response.status_code == 200 else None


def held(job):
    return TOKEN | {"X-Lease": job["lease"]}


def test_token_required(empty, waiting):
    for headers in [
        {},
        {"Authorization": "Bearer wrong"},
        {"Authorization": "runner-secret"},
    ]:
        assert (
            empty.post(
                "/api/runner/claim", json={"runner": "x"}, headers=headers
            ).status_code
            == 403
        )
    empty.app.state.runner_token = ""
    assert (
        empty.post(
            "/api/runner/claim",
            json={"runner": "x"},
            headers={"Authorization": "Bearer "},
        ).status_code
        == 403
    )
    assert empty.get("/api/runner-status").json() == {"lastSeen": None, "ais": []}


def test_claim_once_and_lease_expiry(empty, database, waiting):
    job = claim(empty)
    assert job["id"] == waiting and job["focus"] == "Knee cut"
    assert job["mode"] == "transcript-stills" and job["transcript"] is None
    assert [s["name"] for s in job["stills"]] == ["still-0.jpg", "still-10000.jpg"]
    assert claim(empty, "r2") is None
    assert empty.get("/api/analyses/" + waiting).json()["status"] == "transcribing"
    audio = empty.get(f"/api/runner/jobs/{waiting}/audio", headers=held(job))
    assert audio.status_code == 200 and audio.content.startswith(b"fLaC")
    assert (
        empty.get(f"/api/runner/jobs/{waiting}/audio", headers=TOKEN).status_code == 409
    )
    with psycopg.connect(database) as conn:
        conn.execute("UPDATE analyses SET lease_until = now() - interval '1 second'")
    again = claim(empty, "r2")
    assert again["id"] == waiting and again["lease"] != job["lease"]
    assert (
        empty.post(
            f"/api/runner/jobs/{waiting}/heartbeat",
            json={"status": "analyzing"},
            headers=held(job),
        ).status_code
        == 409
    )
    assert empty.get("/api/runner-status").json()["lastSeen"] is not None


def test_policy_tightened(empty, waiting):
    job = claim(empty)
    still = f"/api/runner/jobs/{waiting}/stills/still-0.jpg"
    assert empty.get(still, headers=held(job)).content.startswith(b"\xff\xd8")
    assert empty.get(
        f"/api/runner/jobs/{waiting}/stills/../audio.flac", headers=held(job)
    ).status_code in (403, 404)
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "transcript-only"})
    assert empty.get(still, headers=held(job)).status_code == 403
    beat = empty.post(
        f"/api/runner/jobs/{waiting}/heartbeat",
        json={"status": "analyzing"},
        headers=held(job),
    )
    assert beat.json() == {"mode": "transcript-only", "canceled": False}
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    beat = empty.post(
        f"/api/runner/jobs/{waiting}/heartbeat",
        json={"status": "analyzing"},
        headers=held(job),
    )
    assert beat.json() == {"mode": "local-only", "canceled": True}
    assert empty.get("/api/analyses/" + waiting).json()["status"] == "blocked"
    assert claim(empty) is None


def test_local_only_before_claim(empty, waiting):
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    assert claim(empty) is None
    assert empty.get("/api/analyses/" + waiting).json()["status"] == "blocked"


def test_cancel_and_transcript_retained(empty, database, lesson, waiting):
    from server.worker import prepare_one

    root, output, _ = lesson
    job = claim(empty)
    segments = {
        "segments": [{"startMs": 0, "endMs": 2000, "text": "Grab the underhook."}]
    }
    assert (
        empty.post(
            f"/api/runner/jobs/{waiting}/transcript", json=segments, headers=held(job)
        ).status_code
        == 200
    )
    failure = empty.post(
        f"/api/runner/jobs/{waiting}/failure",
        json={"reason": "Codex usage limit reached — retry later"},
        headers=held(job),
    )
    assert failure.status_code == 200
    data = empty.get("/api/analyses/" + waiting).json()
    assert (data["status"], data["error"]) == (
        "failed",
        "Codex usage limit reached — retry later",
    )
    empty.post(f"/api/analyses/{waiting}/retry")
    assert prepare_one(database, root, output)
    job = claim(empty)
    assert job["transcript"] == segments["segments"]
    empty.post(f"/api/analyses/{waiting}/cancel")
    beat = empty.post(
        f"/api/runner/jobs/{waiting}/heartbeat",
        json={"status": "analyzing"},
        headers=held(job),
    )
    assert beat.json()["canceled"] is True
    result = empty.post(
        f"/api/runner/jobs/{waiting}/result", json={"techniques": []}, headers=held(job)
    )
    assert result.status_code == 409


def test_moved_video_is_blocked(empty, lesson, waiting):
    root, _, _ = lesson
    (root / "Stricter").mkdir()
    (root / "lesson.mp4").rename(root / "Stricter" / "lesson.mp4")
    assert claim(empty) is None
    data = empty.get("/api/analyses/" + waiting).json()
    assert data["status"] == "blocked" and "moved" in data["error"]


def test_moved_during_job(empty, lesson, waiting):
    root, _, _ = lesson
    job = claim(empty)
    (root / "lesson.mp4").rename(root / "renamed.mp4")
    beat = empty.post(
        f"/api/runner/jobs/{waiting}/heartbeat",
        json={"status": "analyzing"},
        headers=held(job),
    )
    assert beat.json()["canceled"] is True
    still = f"/api/runner/jobs/{waiting}/stills/still-0.jpg"
    assert empty.get(still, headers=held(job)).status_code in (403, 409)
