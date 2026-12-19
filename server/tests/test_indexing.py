import subprocess

import psycopg

from server import worker

URL = "/api/indexing"


def queue(client, key, **options):
    return client.post(URL, json={"ids": [key], **options})


def test_local_job_controls_recovery_and_catalog(empty, footage, database):
    root, output, video = footage
    key = video["videoId"]
    assert empty.put(
        "/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"}
    ).is_success
    assert queue(empty, key).json() == {"queued": 1}
    assert queue(empty, key).json() == {"queued": 0}
    assert empty.post(URL + "/" + key + "/pause").is_success
    assert not worker.work_one(database, root, output)
    assert empty.post(URL + "/" + key + "/resume").is_success
    with psycopg.connect(database) as db:
        db.execute("UPDATE chapter_indexes SET status='running'")
    assert worker.work_one(database, root, output)
    (item,) = empty.get(URL).json()
    assert item["status"] == "completed", item
    assert item["durationMs"] == 6000 and item["chapters"][0]["startMs"] == 0
    assert empty.get(URL + "/" + key + "/image/0").content.startswith(b"\xff\xd8")
    assert queue(empty, key).json() == {"queued": 0}
    with psycopg.connect(database) as db:
        for table in ("requests", "analyses", "techniques", "transcripts"):
            assert db.execute("SELECT count(*) FROM " + table).fetchone()[0] == 0


def test_edited_index_survives_rescan(empty, footage, database):
    root, output, video = footage
    key = video["videoId"]
    assert queue(empty, key).is_success
    worker.work_one(database, root, output)
    path = URL + "/" + key
    (item,) = empty.get(URL).json()
    body = {
        "revision": item["revision"],
        "chapters": [
            {"title": "Introduction", "startMs": 0},
            {"title": "Butterfly sweep", "startMs": 2100},
        ],
    }
    assert empty.put(path, json=body).is_success
    assert empty.put(path, json=body).status_code == 409
    body["revision"] += 1
    body["chapters"][1]["startMs"] = 6000
    assert empty.put(path, json=body).status_code == 422
    assert queue(empty, key, again=True).json()["queued"] == 1
    assert worker.work_one(database, root, output)
    (item,) = empty.get(URL, params={"q": "BUTTERFLY"}).json()
    assert item["chapters"][1]["title"] == "Butterfly sweep"
    assert item["review"] and item["candidates"][0]["startMs"] == 0
    assert empty.get(URL, params={"q": "unrelated"}).json() == []


def test_frozen_sources_cancel_and_retry(empty, footage, database):
    root, output, video = footage
    key = video["videoId"]
    assert queue(empty, "a" * 64).status_code == 409
    assert queue(empty, key).is_success
    (root / "another.mp4").write_bytes(b"not a movie")
    path = URL + "/" + key
    assert empty.post(path + "/cancel").is_success
    assert not worker.work_one(database, root, output)
    assert empty.post(path + "/retry").is_success
    (root / "lesson.mp4").unlink()
    assert worker.work_one(database, root, output)
    (item,) = empty.get(URL).json()
    assert item["status"] == "blocked" and not item["chapters"]


def test_cancel_mid_scan_never_publishes(empty, footage, database, monkeypatch):
    from server import cards

    root, output, video = footage
    key = video["videoId"]
    queue(empty, key)

    def interrupted(*args, **kwargs):
        assert empty.post(URL + "/" + key + "/cancel").is_success
        return [], [bytes(366)] * 12

    monkeypatch.setattr(cards, "scan", interrupted)
    assert worker.work_one(database, root, output)
    (item,) = empty.get(URL).json()
    assert item["status"] == "canceled" and not item["chapters"]


def test_profile_version_and_reindex_preview(empty, footage, database):
    root, output, video = footage
    key = video["videoId"]
    assert queue(empty, key).is_success
    assert worker.work_one(database, root, output)
    example = {"name": "White cards", "positive": True, "startMs": 1000, "revision": 1}
    path = URL + "/profiles/" + key
    assert empty.post(path, json=example).json() == {"version": 1}
    assert empty.post(path, json={**example, "positive": False}).json() == {
        "version": 2
    }
    (profile,) = empty.get(URL + "/profiles").json()
    assert profile["count"] == 1 and profile["version"] == 2
    assert (
        queue(empty, key, again=True, profile=profile["name"], version=1).status_code
        == 409
    )
    assert queue(empty, key, again=True, profile=profile["name"], version=2).is_success
    assert worker.work_one(database, root, output)
    (item,) = empty.get(URL).json()
    assert item["review"] and item["revision"] == 2
    assert item["profile"] == "White cards"


def test_profile_matching_rejects_negative_examples():
    from server.cards import chapter_runs

    samples = [bytes([170] * 366)] * 8
    example = samples[0][::8]
    assert chapter_runs([(0, 8)], samples, [(example, False)]) == []
    assert chapter_runs([(0, 8)], samples, [(example, True)]) == [(0, 8)]


def test_batch_controls_do_not_touch_another_selection(empty, footage):
    root, _, video = footage
    (root / "second.mp4").write_bytes(b"another file")
    keys = [v["id"] for v in empty.get("/api/media").json()]
    assert empty.post(URL, json={"ids": keys}).json() == {"queued": 2}
    assert empty.post(
        URL + "/queue/pause", json={"ids": [video["videoId"]]}
    ).json() == {"updated": 1}
    assert sorted(i["status"] for i in empty.get(URL).json()) == ["paused", "queued"]


def test_read_real_chapter_metadata_and_protect_edits(empty, footage, database):
    root, output, _ = footage
    meta = root / "chapters.txt"
    meta.write_text(
        ";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=2500\ntitle=Intro\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=2500\nEND=6000\ntitle=Half guard\n"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            root / "lesson.mp4",
            "-i",
            meta,
            "-map_chapters",
            "1",
            "-codec",
            "copy",
            root / "embedded.mp4",
        ],
        check=True,
    )
    key = next(
        x["id"] for x in empty.get("/api/media").json() if x["name"] == "embedded.mp4"
    )
    assert (
        empty.post(
            URL, json={"ids": [key]}, headers={"origin": "https://other.invalid"}
        ).status_code
        == 403
    )
    assert queue(empty, key).is_success
    assert worker.work_one(database, root, output)
    (item,) = empty.get(URL).json()
    assert [(c["startMs"], c["title"]) for c in item["chapters"]] == [
        (0, "Intro"),
        (2500, "Half guard"),
    ]
    assert (
        empty.get(URL + "/" + key + "/image/2500").headers["content-type"]
        == "image/jpeg"
    )


def test_embedded_precedence_and_no_gaps():
    from server.indexing import reconcile

    result = reconcile(
        15000,
        [(3000, "Metadata"), (20000, "Past end")],
        [(3500, "OCR", 5500), (10000, "Other", 12000)],
    )
    assert [row["startMs"] for row in result] == [0, 3000, 10000]
    assert result[1]["title"] == "Metadata" and result[1]["raw"] == "OCR"
    assert result[2]["contentMs"] == 12000
