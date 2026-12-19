import subprocess

import psycopg
import pytest
from psycopg.rows import dict_row

from server import previews, worker


def test_eviction_protects_recent_playback_and_originals(
    footage, database, monkeypatch
):
    root, output, _ = footage
    folder = output.parent / "previews"
    folder.mkdir()
    monkeypatch.setattr(previews, "BUDGET", 8)
    with psycopg.connect(database, row_factory=dict_row) as conn:
        for name, age in [("older", "2 hours"), ("recent", "5 minutes")]:
            (folder / f"{name}.mp4").write_bytes(b"1234")
            conn.execute(
                "INSERT INTO video_previews VALUES (%s,%s,'ready',now()-%s::interval)",
                (name, name, age),
            )
        previews.make_room(conn, folder, 4)
        assert not (folder / "older.mp4").exists()
        with pytest.raises(OSError):
            previews.make_room(conn, folder, 8)
        assert (folder / "recent.mp4").exists() and (root / "lesson.mp4").exists()


def test_oversized_preview_fails_without_partial_file(
    footage, empty, database, monkeypatch
):
    root, output, data = footage
    monkeypatch.setattr(previews, "BUDGET", 1024)
    endpoint = "/api/previews/" + data["videoId"]
    assert empty.post(endpoint).json()["status"] == "queued"
    assert worker.work_one(database, root, output)
    assert empty.get(endpoint).json()["status"] == "failed"
    assert not list((output.parent / "previews").glob("*.mp4"))


def test_compatibility_preview_is_local_seekable_and_reused(empty, footage, database):
    root, output, data = footage
    source = root / "lesson.mp4"
    original = source.read_bytes()
    endpoint = "/api/previews/" + data["videoId"]
    assert (
        empty.post(endpoint, headers={"origin": "https://other.invalid"}).status_code
        == 403
    )
    assert empty.post(endpoint).json()["status"] == "queued"
    assert empty.post(endpoint).json()["status"] == "queued"
    assert empty.get(endpoint + "/video").status_code == 404
    assert worker.work_one(database, root, output)
    assert empty.get(endpoint).json()["status"] == "ready"
    part = empty.get(endpoint + "/video", headers={"Range": "bytes=0-15"})
    assert part.status_code == 206 and len(part.content) == 16
    (preview,) = (output.parent / "previews").glob("*.mp4")
    codecs = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "csv=p=0",
            preview,
        ],
        text=True,
    )
    assert set(codecs.splitlines()) == {"aac", "h264"}
    assert abs(worker.duration(preview) - 6) <= 0.5
    assert empty.post(endpoint).json()["status"] == "ready"
    assert not worker.work_one(database, root, output)
    assert source.read_bytes() == original
    preview.unlink()
    assert empty.post(endpoint).json()["status"] == "queued"
    source.unlink()
    assert worker.work_one(database, root, output)
    assert empty.get(endpoint).json()["status"] == "failed"
    assert empty.get(endpoint + "/video").status_code == 404
