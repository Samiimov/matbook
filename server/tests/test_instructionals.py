import psycopg
from psycopg.types.json import Jsonb

API = "/api/instructionals"


def indexed(database, lesson, length=12000):
    video = lesson[2]["videoId"]
    with psycopg.connect(database) as conn:
        conn.execute(
            """INSERT INTO chapter_indexes(video_id,name,status,revision,chapters,duration_ms)
            VALUES (%s,'lesson.mp4','completed',1,%s,%s)""",
            (video, Jsonb([{"startMs": 0, "title": "All"}]), length),
        )
    return video


def part(video, start=0, end=6000, title="Opening"):
    return {"videoId": video, "startMs": start, "endMs": end, "title": title}


def create(client, video, **extra):
    body = {
        "name": "Camping Origins",
        "parts": [part(video), part(video, 6000, 12000, "Finish")],
    }
    return client.post(API, json=body | extra)


def test_create_and_list(empty, database, lesson):
    video = indexed(database, lesson)
    created = create(empty, video, instructor="Coach")
    assert created.status_code == 201
    body = created.json()
    assert [p["title"] for p in body["parts"]] == ["Opening", "Finish"]
    assert all(p["available"] and p["analysis"] == "none" for p in body["parts"])
    assert body["instructor"] == "Coach" and body["guides"] == []
    (row,) = empty.get(API).json()
    assert (row["name"], row["parts"], row["guides"]) == ("Camping Origins", 2, 0)
    assert empty.get(f"{API}/{body['id']}").json()["id"] == body["id"]
    assert empty.get(f"{API}/00000000-0000-0000-0000-000000000000").status_code == 404


def test_part_validation(empty, database, lesson):
    video = indexed(database, lesson)

    def make(*parts, name="X"):
        return empty.post(API, json={"name": name, "parts": list(parts)})

    for bad in [
        part(video, 5000, 5000),
        part(video, 5000, 4000),
        part(video, 0, 12001),
        part(video, -1, 5000),
        part(video, 0, 999),
        part(video, 0, 5000, title=""),
    ]:
        assert make(bad).status_code == 422, bad
    assert make().status_code == 422
    assert make(part(video), name=" ").status_code == 422
    assert make(part("f" * 64)).status_code == 409
    assert make(part("not-a-hash")).status_code == 422
    del empty.headers["origin"]
    assert make(part(video)).status_code == 403


def test_unindexed_video_is_refused(empty, lesson):
    video = lesson[2]["videoId"]
    assert create(empty, video).status_code == 409
    assert empty.get(API).json() == []  # a refused request leaves nothing behind


def test_duplicate_parts_are_skipped(empty, database, lesson):
    video = indexed(database, lesson)
    body = create(empty, video, parts=[part(video), part(video)]).json()
    assert len(body["parts"]) == 1
    again = empty.post(f"{API}/{body['id']}/parts", json={"parts": [part(video)]})
    assert again.status_code == 200 and len(again.json()["parts"]) == 1
    more = empty.post(
        f"{API}/{body['id']}/parts", json={"parts": [part(video, 6000, 9000, "Late")]}
    )
    assert [p["title"] for p in more.json()["parts"]] == ["Opening", "Late"]


def test_parts_survive_reindexing(empty, database, lesson):
    video = indexed(database, lesson)
    body = create(empty, video).json()
    with psycopg.connect(database) as conn:
        conn.execute(
            "UPDATE chapter_indexes SET revision=revision+1, chapters='[]'::jsonb"
        )
    after = empty.get(f"{API}/{body['id']}")
    assert after.status_code == 200
    assert after.json()["parts"] == body["parts"]


def test_unavailable_video(empty, database, lesson):
    video = indexed(database, lesson)
    body = create(empty, video).json()
    (lesson[0] / "lesson.mp4").unlink()
    detail = empty.get(f"{API}/{body['id']}")
    assert detail.status_code == 200
    assert [p["available"] for p in detail.json()["parts"]] == [False, False]
    assert empty.get(API).status_code == 200
    assert create(empty, video).status_code == 409
    added = empty.post(
        f"{API}/{body['id']}/parts", json={"parts": [part(video, 1000, 2000)]}
    )
    assert added.status_code == 409


def test_edit_trim_remove_delete(empty, database, lesson):
    video = indexed(database, lesson)
    body = create(empty, video).json()
    key = body["id"]
    edited = empty.patch(
        f"{API}/{key}", json={"name": "Renamed", "summary": "Short summary"}
    ).json()
    assert (edited["name"], edited["summary"]) == ("Renamed", "Short summary")
    assert empty.patch(f"{API}/{key}", json={"name": ""}).status_code == 422
    first, second = body["parts"]
    trimmed = empty.patch(
        f"{API}/{key}/parts/{first['id']}", json={"startMs": 1000, "endMs": 5000}
    ).json()
    assert (trimmed["parts"][0]["startMs"], trimmed["parts"][0]["endMs"]) == (
        1000,
        5000,
    )
    assert (
        empty.patch(
            f"{API}/{key}/parts/{first['id']}", json={"endMs": 20000}
        ).status_code
        == 422
    )
    clash = empty.patch(
        f"{API}/{key}/parts/{first['id']}", json={"startMs": 6000, "endMs": 12000}
    )
    assert clash.status_code == 409
    left = empty.delete(f"{API}/{key}/parts/{first['id']}").json()
    assert [p["id"] for p in left["parts"]] == [second["id"]]
    assert empty.delete(f"{API}/{key}/parts/{second['id']}").status_code == 409
    assert empty.delete(f"{API}/{key}/parts/{first['id']}").status_code == 404
    with psycopg.connect(database) as conn:
        before = conn.execute(
            "SELECT (SELECT count(*) FROM techniques),(SELECT count(*) FROM analyses),"
            "(SELECT count(*) FROM chapter_indexes)"
        ).fetchone()
    assert empty.delete(f"{API}/{key}").status_code == 204
    assert empty.get(f"{API}/{key}").status_code == 404
    with psycopg.connect(database) as conn:
        assert conn.execute(
            "SELECT (SELECT count(*) FROM techniques),(SELECT count(*) FROM analyses),"
            "(SELECT count(*) FROM chapter_indexes),"
            "(SELECT count(*) FROM instructional_parts)"
        ).fetchone() == (*before, 0)


def test_analysis_state(empty, database, lesson):
    video = indexed(database, lesson)
    body = create(empty, video).json()

    def state():
        return empty.get(f"{API}/{body['id']}").json()["parts"][0]["analysis"]

    def analysis(status, start=0, end=6000):
        with psycopg.connect(database) as conn:
            conn.execute(
                """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,status)
                VALUES (%s,'lesson.mp4',%s,%s,'transcript-only',%s)""",
                (video, start, end, status),
            )

    analysis("preparing", 0, 12000)  # reaches outside the part
    assert state() == "none"
    analysis("waiting")
    assert state() == "active"
    analysis("done")
    assert state() == "done"


def test_two_requests_cannot_duplicate_a_part(empty, database, lesson):
    from concurrent.futures import ThreadPoolExecutor

    video = indexed(database, lesson)
    key = create(empty, video, parts=[part(video)]).json()["id"]
    with ThreadPoolExecutor(4) as pool:
        codes = list(
            pool.map(
                lambda _: (
                    empty.post(
                        f"{API}/{key}/parts", json={"parts": [part(video, 6000, 9000)]}
                    ).status_code
                ),
                range(4),
            )
        )
    assert set(codes) == {200}
    assert len(empty.get(f"{API}/{key}").json()["parts"]) == 2
