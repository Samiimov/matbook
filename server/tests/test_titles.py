import base64

import psycopg
import pytest
from psycopg.types.json import Jsonb
from test_ai import claim
from test_chart_suggest import say
from test_essay import submit
from test_instructionals import API, create, made_by, technique

URL = "/api/chapter-titles"
READ = [
    (0, "Opening", "Automatic"),
    (3000, "KNEE PIN EV ERR S", "Card"),
    (6000, "y 4 Oe", "Card"),
    (9000, "My title", "Card"),
]


@pytest.fixture
def video(empty, database, lesson):
    empty.app.state.runner_token = "runner-secret"
    key = lesson[2]["videoId"]
    read = [{"startMs": s, "title": t, "origin": o} for s, t, o in READ]
    # The owner saved the list after changing one title, which marks every row as theirs.
    now = [{**c, "origin": "Owner"} for c in read]
    now[3]["title"] = "Written by me"
    with psycopg.connect(database) as conn:
        conn.execute(
            """INSERT INTO chapter_indexes(video_id,name,status,revision,candidates,chapters,
            duration_ms) VALUES (%s,'lesson.mp4','completed',2,%s,%s,12000)""",
            (key, Jsonb(read), Jsonb(now)),
        )
        conn.execute("INSERT INTO chapter_images VALUES (%s,3000,%s)", (key, b"jpg"))
    say(database, key, (3500, "Pin the knee."), (6500, "x" * 2000))
    made_by(database, key, technique(database, "Knee Pin Pass"), 3000, 6000)
    return key


def begin(client, key, mode="transcript-stills", **extra):
    return client.post(URL, json={"videos": [{"id": key, "mode": mode}], **extra})


def titles(*items):
    return {"titles": [{"chapter": c, "title": t} for c, t in items]}


def current(client):
    (item,) = client.get("/api/indexing").json()
    return [c["title"] for c in item["chapters"]]


def test_propose_and_apply(empty, video):
    made = create(
        empty,
        video,
        parts=[
            {"videoId": video, "startMs": 3000, "endMs": 6000, "title": READ[1][1]},
            {"videoId": video, "startMs": 6000, "endMs": 9000, "title": "Mine"},
        ],
    ).json()
    (seen,) = empty.post(f"{URL}/preview", json={"ids": [video]}).json()
    assert (seen["chapters"], seen["mode"], seen["reason"]) == (
        2,
        "transcript-stills",
        None,
    )
    assert begin(empty, video, ai="claude").json() == {"queued": 1}
    assert begin(empty, video).status_code == 409  # one at a time
    job = claim(empty, "claude").json()
    one, two = job["payload"]["chapters"]
    assert (one["label"], one["read"], one["techniques"]) == (
        "C1",
        "KNEE PIN EV ERR S",
        ["Knee Pin Pass"],
    )
    assert one["spoken"] == "Pin the knee."
    assert base64.b64decode(one["picture"]) == b"jpg"
    assert two["picture"] is None and len(two["spoken"]) == 1500
    answer = titles(
        ("C1", " Knee  Pin "), ("C2", "Passing to the Back"), ("C9", "Unknown")
    )
    assert submit(empty, job, answer).json() == {"ok": True}
    assert current(empty)[1] == "KNEE PIN EV ERR S"  # nothing changes by itself
    state = empty.get(URL).json()
    assert state["jobs"][0]["active"] is False
    (offer,) = state["proposals"]
    assert (offer["ai"], [t["new"] for t in offer["titles"]]) == (
        "claude",
        ["Knee Pin", "Passing to the Back"],
    )
    applied = empty.post(f"{URL}/{video}/apply", json={"starts": [3000, 6000]})
    assert applied.json() == {"changed": 2}
    assert current(empty) == [
        "Opening",
        "Knee Pin",
        "Passing to the Back",
        "Written by me",
    ]
    parts = empty.get(f"{API}/{made['id']}").json()["parts"]
    assert [p["title"] for p in parts] == ["Knee Pin", "Mine"]
    assert empty.get(URL).json()["proposals"] == []
    (seen,) = empty.post(f"{URL}/preview", json={"ids": [video]}).json()
    assert seen["reason"] == "no titles from text recognition"


def test_owner_changes_win(empty, video):
    begin(empty, video)
    job = claim(empty).json()
    (item,) = empty.get("/api/indexing").json()
    chapters = [{k: c[k] for k in ("title", "startMs")} for c in item["chapters"]]
    chapters[1]["title"] = "Changed meanwhile"
    empty.put(f"/api/indexing/{video}", json={"revision": 2, "chapters": chapters})
    submit(empty, job, titles(("C1", "From AI"), ("C2", "Good")))
    (offer,) = empty.get(URL).json()["proposals"]
    assert [t["new"] for t in offer["titles"]] == ["Good"]
    done = empty.post(f"{URL}/{video}/apply", json={"starts": [3000, 6000]}).json()
    assert done == {"changed": 1}
    assert current(empty)[1:3] == ["Changed meanwhile", "Good"]
    assert empty.post(f"{URL}/{video}/apply", json={"starts": [1]}).status_code == 409


def test_privacy(empty, video, lesson):
    begin(empty, video)
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "transcript-only"})
    job = claim(empty).json()
    assert all(c["picture"] is None for c in job["payload"]["chapters"])
    submit(empty, job, titles())
    assert empty.get(URL).json()["jobs"][0]["error"] == "No better titles found."
    begin(empty, video)
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    assert claim(empty).status_code == 204
    assert "may be sent" in empty.get(URL).json()["jobs"][0]["error"]
    assert begin(empty, video).status_code == 409
    (seen,) = empty.post(f"{URL}/preview", json={"ids": [video]}).json()
    assert "local only" in seen["reason"]


def test_rejects_and_dismisses(empty, video):
    begin(empty, video)
    job = claim(empty).json()
    assert submit(empty, job, {"titles": "x"}).json() == {"ok": False}
    begin(empty, video)
    submit(empty, claim(empty).json(), titles(("C1", "Knee Pin")))
    assert empty.delete(f"{URL}/{video}").status_code == 204
    assert empty.get(URL).json()["proposals"] == []
    assert begin(empty, "f" * 64).status_code == 409
    del empty.headers["origin"]
    assert begin(empty, video).status_code == 403
