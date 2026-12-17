import json
import subprocess

from server.analysis import still_times


def request(client, data):
    return client.post("/api/analyses", json=data)


def probe(path):
    return json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=sample_rate,channels",
                "-of",
                "json",
                str(path),
            ]
        )
    )["streams"][0]


def test_still_sampling():
    assert still_times(0, 6000) == [0]
    assert still_times(1000, 31000) == [1000, 11000, 21000]
    times = still_times(0, 300_000)
    assert len(times) == 24 and times[0] == 0 and times[-1] < 300_000
    assert len(still_times(0, 1_200_000)) == 24


def test_validation(empty, lesson):
    _, _, args = lesson
    for change in [
        {"endMs": 9999},
        {"startMs": 0, "endMs": 1_200_001},
        {"startMs": -1},
        {"focus": "x" * 1001},
    ]:
        assert request(empty, args | change).status_code == 422, change
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    refused = request(empty, args)
    assert refused.status_code == 409
    assert refused.json() == {"detail": "This video is set to local only."}
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "transcript-only"})
    assert (
        request(empty, {k: v for k, v in args.items() if k != "mode"}).status_code
        == 422
    )
    created = request(empty, args | {"focus": "Knee cut only", "instructor": "Coach"})
    assert created.status_code == 202
    body = created.json()
    assert (body["mode"], body["status"], body["focus"]) == (
        "transcript-only",
        "preparing",
        "Knee cut only",
    )
    assert empty.get("/api/analyses").json()[0]["id"] == body["id"]
    del empty.headers["origin"]
    assert request(empty, args).status_code == 403


def test_confirmed_mode_is_respected(empty, lesson):
    _, _, args = lesson
    # The dialog showed transcript-only, but the setting has since been loosened.
    created = request(empty, args | {"mode": "transcript-only"}).json()
    assert created["mode"] == "transcript-only"
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "transcript-only"})
    looser = request(empty, args | {"mode": "transcript-stills"}).json()
    assert looser["mode"] == "transcript-only"


def test_prepare(empty, database, lesson):
    from server.worker import prepare_one

    root, output, args = lesson
    job = "/api/analyses/" + request(empty, args).json()["id"]
    assert prepare_one(database, root, output)
    assert not prepare_one(database, root, output)
    data = empty.get(job).json()
    assert data["status"] == "waiting", data
    folder = output / "analysis" / data["id"]
    assert probe(folder / "audio.flac") == {"sample_rate": "16000", "channels": 1}
    assert sorted(p.name for p in folder.glob("still-*.jpg")) == [
        "still-0.jpg",
        "still-10000.jpg",
    ]
    assert empty.post(job + "/cancel").json()["status"] == "canceled"
    retried = empty.post(job + "/retry").json()
    assert retried["status"] == "preparing"


def test_prepare_failures(empty, database, lesson):
    from server.worker import prepare_one

    root, output, args = lesson
    long = request(empty, args | {"startMs": 0, "endMs": 20_000}).json()["id"]
    assert prepare_one(database, root, output)
    data = empty.get("/api/analyses/" + long).json()
    assert data["status"] == "failed" and "after the video" in data["error"]
    missing = request(empty, args).json()["id"]
    (root / "lesson.mp4").unlink()
    assert prepare_one(database, root, output)
    assert empty.get("/api/analyses/" + missing).json()["status"] == "blocked"
    assert empty.post(f"/api/analyses/{missing}/retry").json()["status"] == "preparing"
    assert not list((output / "analysis").glob("*/*"))
