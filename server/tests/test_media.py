import json
import subprocess

import psycopg
import pytest


def test_catalog(empty, tmp_path):
    empty.app.state.media_root = tmp_path
    folder = tmp_path / "Series"
    folder.mkdir()
    video = folder / "One.mp4"
    video.write_bytes(b"one")
    (folder / "note.txt").touch()
    (folder / ".hidden.mp4").touch()
    (folder / "link.mov").symlink_to(video)
    (tmp_path / "alias").symlink_to(folder)
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "two.webm").touch()
    response = empty.get("/api/media")
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 1 and rows[0]["name"] == "Series/One.mp4"
    video.write_bytes(b"new contents")
    assert empty.get("/api/media").json()[0]["id"] != rows[0]["id"]


@pytest.fixture
def footage(empty, tmp_path):
    root = tmp_path / "input"
    root.mkdir()
    output = tmp_path / "output"
    output.mkdir()
    empty.app.state.media_root = root
    empty.app.state.output = output
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x96:rate=15",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=300",
            "-t",
            "6",
            "-threads",
            "1",
            str(root / "lesson.mp4"),
        ],
        check=True,
    )
    (video,) = empty.get("/api/media").json()
    return (
        root,
        output,
        {"videoId": video["id"], "startMs": 1000, "endMs": 5000, "frameMs": 2500},
    )


def enqueue(client, data):
    response = client.post("/api/excerpts", json=data)
    assert response.status_code == 202
    return "/api/excerpts/" + response.json()["id"]


def test_extract(empty, database, footage):
    root, output, args = footage
    path = enqueue(empty, args)
    from server.worker import run_one

    assert enqueue(empty, args) == path
    preview = empty.get("/api/media/" + args["videoId"], headers={"Range": "bytes=0-9"})
    assert preview.status_code == 206 and len(preview.content) == 10
    draft = {
        "name": "Local guide",
        "position": "Guard",
        "role": "top",
        "tags": [],
        "steps": [{"cue": "First", "excerptId": path.split("/")[-1]}],
    }
    assert empty.post("/api/techniques", json=draft).status_code == 422
    assert empty.get(path + "/still").status_code == 404
    # Simulate a previous worker dying immediately after its claim.
    with psycopg.connect(database) as conn:
        conn.execute("UPDATE excerpts SET status='running'")
    assert run_one(database, root, output)
    assert empty.get(path).json()["status"] == "completed"
    assert not run_one(database, root, output)
    assert empty.get(path + "/still").content.startswith(b"\xff\xd8")
    clip = empty.get(path + "/clip", headers={"Range": "bytes=0-9"})
    assert clip.status_code == 206 and len(clip.content) == 10
    (file,) = output.glob("*.mp4")
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type:format=duration",
                "-of",
                "json",
                str(file),
            ]
        )
    )
    assert info["streams"] == [{"codec_type": "video"}]
    assert float(info["format"]["duration"]) == pytest.approx(4, abs=0.1)
    assert (
        empty.get(path + "/original", headers={"Range": "bytes=4-10"}).status_code
        == 206
    )
    saved = empty.post("/api/techniques", json=draft)
    assert saved.status_code == 201
    assert saved.json()["steps"][0]["excerptId"] == draft["steps"][0]["excerptId"]
    assert empty.get(path).json()["originalAvailable"] is True
    (root / "lesson.mp4").write_bytes(b"replaced")
    assert empty.get(path).json()["originalAvailable"] is False
    assert empty.get(path + "/original").status_code == 404
    assert empty.get(path + "/clip").status_code == 200


def test_bounds_and_cancel(empty, database, footage):
    root, output, args = footage
    for change in [
        {"startMs": -1},
        {"endMs": 3999},
        {"endMs": 9001},
        {"frameMs": 5000},
    ]:
        assert empty.post("/api/excerpts", json=args | change).status_code == 422
    assert (
        empty.post("/api/excerpts", json=args | {"videoId": "a" * 64}).status_code
        == 404
    )
    path = enqueue(empty, args)
    from server.worker import run_one

    assert empty.delete(path).json()["status"] == "canceled"
    assert not run_one(database, root, output)
    retry = enqueue(empty, args)
    (root / "lesson.mp4").unlink()
    assert run_one(database, root, output)
    assert empty.get(retry).json()["status"] == "blocked"
    assert not list(output.iterdir())


def test_cancel_during_processing(empty, database, footage, monkeypatch):
    from server import worker

    root, output, args = footage
    path = enqueue(empty, args)
    render = worker.render

    def cancel_after_frame(*params):
        render(*params)
        assert empty.delete(path).json()["status"] == "canceled"

    monkeypatch.setattr(worker, "render", cancel_after_frame)
    assert worker.run_one(database, root, output)
    assert not list(output.iterdir())
    assert empty.get(path + "/still").status_code == 404


def test_too_short_and_corrupt(empty, database, footage):
    root, output, args = footage
    path = enqueue(empty, args | {"endMs": 8000})
    from server.worker import run_one

    assert run_one(database, root, output)
    assert empty.get(path).json()["status"] == "failed"
    (root / "lesson.mp4").write_bytes(b"not a video")
    retry = enqueue(empty, args | {"videoId": empty.get("/api/media").json()[0]["id"]})
    assert run_one(database, root, output)
    assert empty.get(retry).json()["status"] == "failed"
    assert not list(output.iterdir())
