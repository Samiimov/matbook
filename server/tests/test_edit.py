import psycopg

URL = "/api/techniques"
DRAFT = {
    "name": "Practice",
    "position": "Half Guard",
    "role": "top",
    "tags": ["#Half_Guard", "halfgard"],
    "steps": [{"cue": "Start"}],
    "sources": [],
}


def test_edit_conflict_and_flags(empty, database):
    post = empty.post(URL, json=DRAFT)
    assert post.status_code == 201
    g = post.json()
    assert g["status"] == "needs-correction" and not g["tested"]
    assert g["tags"] == ["halfguard"]
    path = URL + "/" + g["id"]
    assert empty.patch(
        path + "/review", json={"revision": 1, "status": "verified"}
    ).is_success
    tested = empty.patch(path + "/review", json={"revision": 1, "tested": True}).json()
    assert tested["tested"] and tested["status"] == "verified"
    updated = dict(DRAFT, revision=1, name="Updated")
    r = empty.put(path, json=updated).json()
    assert (r["revision"], r["status"], r["tested"]) == (2, "needs-correction", True)
    assert empty.put(path, json=dict(updated, name="Stale")).status_code == 409
    assert (
        empty.patch(
            path + "/review", json={"revision": 1, "status": "verified"}
        ).status_code
        == 409
    )
    assert empty.get(path).json()["name"] == "Updated"
    with psycopg.connect(database) as conn:
        assert (
            conn.execute(
                "SELECT draft->>'name' FROM revisions WHERE revision=1"
            ).fetchone()[0]
            == "Practice"
        )


def test_invalid_write(empty):
    for citation in [
        {"sourceId": "a", "startMs": 4, "endMs": 3},
        {"sourceId": "b", "startMs": 3, "endMs": 4},
    ]:
        draft = dict(
            DRAFT,
            sources=[{"id": "a", "instructor": "", "notes": "", "title": "Example"}],
            steps=[{"cue": "Start", "citations": [citation]}],
        )
        assert empty.post(URL, json=draft).status_code == 422
    for changes in [
        {"name": " "},
        {"steps": []},
        {"steps": [{"cue": "Cue", "clipId": "../file"}]},
    ]:
        assert empty.post(URL, json=DRAFT | changes).status_code == 422
    assert (
        empty.post(
            URL, json=DRAFT, headers={"origin": "https://invalid.example"}
        ).status_code
        == 403
    )
    del empty.headers["origin"]
    assert empty.post(URL, json=DRAFT).status_code == 403
