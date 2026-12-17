import subprocess
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from server.main import create_app


@pytest.fixture
def database():
    name = "test_" + uuid4().hex
    with psycopg.connect("postgresql://postgres@db/postgres", autocommit=True) as conn:
        conn.execute(f"CREATE DATABASE {name}")
        try:
            yield "postgresql://postgres@db/" + name
        finally:
            conn.execute(f"DROP DATABASE {name}")


@pytest.fixture
def empty(database):
    with TestClient(
        create_app(database), headers={"origin": "http://testserver"}
    ) as client:
        yield client


@pytest.fixture
def client(empty, database):
    from server.demo import seed

    seed(database)
    seed(database)
    return empty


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


@pytest.fixture
def lesson(empty, tmp_path):
    root, output = tmp_path / "input", tmp_path / "output"
    root.mkdir()
    output.mkdir()
    empty.app.state.media_root, empty.app.state.output = root, output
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
            "12",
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
        {
            "videoId": video["id"],
            "startMs": 0,
            "endMs": 12000,
            "mode": "transcript-stills",
        },
    )
