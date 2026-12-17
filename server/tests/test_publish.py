import psycopg
import pytest

from server.analysis import loop_for, validate_result

TOKEN = {"Authorization": "Bearer runner-secret"}


def step(cue, start, end, still, uncertain=()):
    return {
        "cue": cue,
        "detail": cue + " detail",
        "startSec": start,
        "endSec": end,
        "stillSec": still,
        "uncertain": list(uncertain),
    }


RESULT = {
    "techniques": [
        {
            "name": "Knee Cut Pass",
            "position": "Half Guard",
            "role": "top",
            "tags": ["HalfGard", "knee cut", "#passing"],
            "steps": [
                step(
                    "Win the underhook", 1.0, 3.0, 2.0, ["Which arm is the underhook?"]
                ),
                step("Slide the knee", 3.5, 11.9, 11.8),
                step("Clear the foot", 10.0, 12.0, 11.0),
                step("Too late", 11.0, 13.0, 12.0),
                step("Backwards", 5.0, 4.0, 4.5),
                step("Still outside", 2.0, 3.0, 5.0),
                step("  ", 2.0, 3.0, 2.5),
            ],
        },
        {
            "name": "Ghost",
            "position": "Guard",
            "role": "bottom",
            "tags": [],
            "steps": [step("Outside", 20.0, 21.0, 20.5)],
        },
    ]
}


def test_loop_rules():
    assert loop_for(1000, 3000, 2000, 0, 12000) == (1000, 4000, 2000)
    assert loop_for(3500, 11900, 11800, 0, 12000) == (3500, 11500, 7500)
    assert loop_for(10000, 12000, 11000, 0, 12000) == (9000, 12000, 11000)


def test_validation_reasons():
    techniques, reasons = validate_result(RESULT, 0, 12000)
    assert [t["name"] for t in techniques] == ["Knee Cut Pass"]
    knee = techniques[0]
    assert knee["tags"] == ["halfguard", "passing"]
    assert [s["cue"] for s in knee["steps"]] == [
        "Win the underhook",
        "Slide the knee",
        "Clear the foot",
    ]
    assert knee["steps"][0]["uncertain"] == ["Which arm is the underhook?"]
    assert len(reasons) == 6 and reasons[-1] == "Ghost: no valid steps"
    with pytest.raises(ValueError, match="AI output rejected"):
        validate_result({"techniques": "x"}, 0, 12000)
    many = [dict(RESULT["techniques"][0], name=f"Pass {i}") for i in range(9)]
    kept, notes = validate_result({"techniques": many}, 0, 12000)
    assert len(kept) == 8 and notes[-1] == "Only the first 8 techniques were kept."


@pytest.fixture
def claimed(empty, database, lesson):
    from server.worker import prepare_one

    root, output, args = lesson
    empty.app.state.runner_token = "runner-secret"
    key = empty.post("/api/analyses", json=args | {"instructor": "Coach A"}).json()[
        "id"
    ]
    assert prepare_one(database, root, output)
    job = empty.post("/api/runner/claim", json={"runner": "r"}, headers=TOKEN).json()
    return key, TOKEN | {"X-Lease": job["lease"]}


def drain(database, root, output):
    from server.worker import work_one

    for _ in range(40):
        if not work_one(database, root, output):
            return
    raise AssertionError("worker did not settle")


def test_publish(empty, database, lesson, claimed):
    from server.worker import publish_one

    root, output, _ = lesson
    key, headers = claimed
    accepted = empty.post(
        f"/api/runner/jobs/{key}/result", json=RESULT, headers=headers
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "creating-media"
    with psycopg.connect(database) as conn:
        ranges = conn.execute(
            "SELECT start_ms, end_ms, frame_ms FROM excerpts ORDER BY start_ms"
        ).fetchall()
        assert ranges == [(1000, 4000, 2000), (3500, 11500, 7500), (9000, 12000, 11000)]
        # Media for the first step fails; its step still publishes without media.
        conn.execute("UPDATE excerpts SET status='failed' WHERE start_ms=1000")
    assert not publish_one(database, root, output)  # excerpts still queued
    drain(database, root, output)
    data = empty.get(f"/api/analyses/{key}").json()
    assert data["status"] == "done" and len(data["drafts"]) == 1
    assert "Too late" in data["error"]
    guide = empty.get("/api/techniques/" + data["drafts"][0]).json()
    assert (guide["status"], guide["revision"], guide["name"]) == (
        "ai-generated",
        1,
        "Knee Cut Pass",
    )
    assert guide["sources"][0]["title"] == "lesson.mp4"
    assert guide["sources"][0]["instructor"] == "Coach A"
    first, second, third = guide["steps"]
    assert first["excerptId"] is None and second["excerptId"] and third["excerptId"]
    assert first["uncertain"] == ["Which arm is the underhook?"]
    assert second["citations"] == [
        {"sourceId": "video", "startMs": 3500, "endMs": 11900}
    ]
    assert (
        empty.get("/api/techniques", params={"q": "#halfgard"}).json()[0]["name"]
        == "Knee Cut Pass"
    )
    assert not publish_one(database, root, output)
    assert len(empty.get("/api/techniques").json()) == 1


def test_rejected_and_canceled(empty, database, lesson, claimed):
    root, output, _ = lesson
    key, headers = claimed
    rejected = empty.post(
        f"/api/runner/jobs/{key}/result", json={"techniques": "x"}, headers=headers
    )
    data = rejected.json()
    assert data["status"] == "failed" and data["error"].startswith("AI output rejected")
    empty.post(f"/api/analyses/{key}/retry")
    drain(database, root, output)
    job = empty.post("/api/runner/claim", json={"runner": "r"}, headers=TOKEN).json()
    headers = TOKEN | {"X-Lease": job["lease"]}
    assert (
        empty.post(
            f"/api/runner/jobs/{key}/result", json=RESULT, headers=headers
        ).status_code
        == 200
    )
    empty.post(f"/api/analyses/{key}/cancel")
    drain(database, root, output)
    assert empty.get(f"/api/analyses/{key}").json()["status"] == "canceled"
    assert empty.get("/api/techniques").json() == []


def test_nothing_found(empty, database, lesson, claimed):
    root, output, _ = lesson
    key, headers = claimed
    empty.post(
        f"/api/runner/jobs/{key}/result", json={"techniques": []}, headers=headers
    )
    drain(database, root, output)
    data = empty.get(f"/api/analyses/{key}").json()
    assert (data["status"], data["drafts"]) == ("done", [])
    assert data["error"] == "No techniques were found in this section."


def test_non_finite_and_non_object(empty, database, lesson, claimed):
    import json

    root, output, _ = lesson
    key, headers = claimed
    bad = {
        "techniques": [
            dict(RESULT["techniques"][0], steps=[step("x", 1.0, float("inf"), 2.0)])
        ]
    }
    response = empty.post(
        f"/api/runner/jobs/{key}/result",
        content=json.dumps(bad),
        headers=headers | {"Content-Type": "application/json"},
    )
    assert response.status_code == 200
    data = empty.get(f"/api/analyses/{key}").json()
    assert data["status"] == "failed" and data["error"].startswith("AI output rejected")
    empty.post(f"/api/analyses/{key}/retry")
    drain(database, root, output)
    job = empty.post("/api/runner/claim", json={"runner": "r"}, headers=TOKEN).json()
    headers = TOKEN | {"X-Lease": job["lease"]}
    listed = empty.post(f"/api/runner/jobs/{key}/result", json=[1, 2], headers=headers)
    assert listed.status_code == 200
    data = empty.get(f"/api/analyses/{key}").json()
    assert data["status"] == "failed" and data["error"].startswith("AI output rejected")
