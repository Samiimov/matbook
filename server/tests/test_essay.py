from test_chart_suggest import TOKEN, claim, say, setup
from test_instructionals import API, create, indexed


def queue(empty, url):
    seen = empty.post(f"{url}/essay/preview").json()
    return empty.post(f"{url}/essay", json={"digest": seen["digest"]})


def submit(empty, job, data):
    return empty.post(
        f"/api/runner/jobs/{job['id']}/result",
        json=data,
        headers=TOKEN | {"X-Lease": job["lease"]},
    )


def paragraphs(*items):
    return {"paragraphs": [{"text": t, "evidence": e} for t, e in items]}


GOOD = paragraphs(
    ("The shield decides the pass.", ["S1", "G1"]), ("A low one is smashed.", ["S2"])
)


def written(empty, url, data=GOOD):
    assert queue(empty, url).status_code == 202
    assert submit(empty, claim(empty).json(), data).json() == {"ok": True}
    return empty.get(f"{url}/essay").json()


def test_write_from_transcripts(empty, database, lesson):
    video, guide, key, url = setup(empty, database, lesson)
    assert empty.get(f"{url}/essay").json()["essay"] is None
    seen = empty.post(f"{url}/essay/preview").json()
    assert (seen["calls"], seen["words"]) == (1, 13)
    assert claim(empty).status_code == 204
    assert empty.post(f"{url}/essay", json={"digest": "x"}).status_code == 409
    assert queue(empty, url).status_code == 202
    assert queue(empty, url).status_code == 409
    assert empty.get(f"{url}/essay").json()["job"]["active"] is True
    job = claim(empty).json()
    assert (job["kind"], job["stills"], job["mode"]) == ("essay", [], "transcript-only")
    assert "boxes" not in job["payload"]
    assert submit(empty, job, GOOD).json() == {"ok": True}
    data = empty.get(f"{url}/essay").json()
    first, second = data["essay"]["paragraphs"]
    assert first["text"] == "The shield decides the pass."
    assert first["evidence"] == [
        {"videoId": video, "name": "lesson.mp4", "startMs": 1000, "endMs": 1500},
        {"techniqueId": guide, "name": "Knee shield pass"},
    ]
    assert second["evidence"][0]["startMs"] == 7000
    assert (data["essay"]["parts"], data["essay"]["edited"]) == (2, False)
    assert (data["job"]["active"], data["job"]["error"]) == (False, None)
    (listed,) = [j for j in empty.get("/api/analyses").json() if j["kind"] == "essay"]
    assert (listed["name"], listed["targetId"]) == ("Essay: Camping Origins", key)


def test_untraceable_text_is_dropped(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    data = written(
        empty,
        url,
        paragraphs(("Kept.", ["S1", "S77"]), ("Invented.", ["S99"]), ("  ", ["S1"])),
    )
    assert [p["text"] for p in data["essay"]["paragraphs"]] == ["Kept."]
    assert "could not be traced" in data["job"]["error"]
    for bad in (paragraphs(("Invented.", [])), {"text": "x"}):
        queue(empty, url)
        assert submit(empty, claim(empty).json(), bad).json() == {"ok": False}
        after = empty.get(f"{url}/essay").json()
        assert after["essay"] == data["essay"]  # a failure never replaces the text
        assert "rejected" in after["job"]["error"]
    # An earlier failure with the same text is not shown beside a new success.
    assert written(empty, url)["job"]["error"] is None


def test_edit_rewrite_and_restore(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    first = written(empty, url)["essay"]
    text = "The shield decides the pass.\n\n\nMy own ending,\nin two lines."
    saved = empty.put(f"{url}/essay", json={"text": text}).json()["essay"]
    assert saved["edited"] is True and saved["canRestore"] is False
    assert saved["paragraphs"] == [
        first["paragraphs"][0],
        {"text": "My own ending,\nin two lines.", "evidence": []},
    ]
    again = written(empty, url)["essay"]
    assert again["paragraphs"] == first["paragraphs"]
    assert (again["edited"], again["canRestore"]) == (False, True)
    back = empty.post(f"{url}/essay/restore").json()["essay"]
    assert back["paragraphs"] == saved["paragraphs"] and back["edited"] is True
    swapped = empty.post(f"{url}/essay/restore").json()["essay"]
    assert swapped["paragraphs"] == first["paragraphs"]  # and back again
    assert empty.put(f"{url}/essay", json={"text": " \n "}).status_code == 422
    assert empty.put(f"{url}/essay", json={"text": "x" * 20001}).status_code == 422
    del empty.headers["origin"]
    assert empty.put(f"{url}/essay", json={"text": "x"}).status_code == 403


def test_nothing_to_edit_or_restore(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    assert empty.put(f"{url}/essay", json={"text": "x"}).status_code == 409
    assert empty.post(f"{url}/essay/restore").status_code == 409
    missing = f"{API}/00000000-0000-0000-0000-000000000000/essay"
    assert empty.get(missing).status_code == 404
    assert empty.post(f"{missing}/preview").status_code == 404


def test_privacy_is_rechecked(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    queue(empty, url)
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    assert claim(empty).status_code == 204
    assert "may be sent" in empty.get(f"{url}/essay").json()["job"]["error"]
    seen = empty.post(f"{url}/essay/preview").json()
    assert seen["calls"] == 0 and seen["parts"][0]["reason"]
    assert queue(empty, url).status_code == 409


def test_too_long_cancel_and_delete(empty, database, lesson, monkeypatch):
    from server import essay

    _, _, _, url = setup(empty, database, lesson)
    monkeypatch.setattr(essay, "MAX_CHARS", 50)
    seen = empty.post(f"{url}/essay/preview").json()
    assert seen["calls"] > seen["maxCalls"]
    assert queue(empty, url).status_code == 409
    monkeypatch.setattr(essay, "MAX_CHARS", 1000)
    queue(empty, url)
    job = claim(empty).json()
    assert empty.post(f"{url}/essay/cancel").status_code == 204
    assert submit(empty, job, GOOD).status_code == 409
    queue(empty, url)
    job = claim(empty).json()
    assert empty.delete(url).status_code == 204
    assert submit(empty, job, GOOD).status_code == 409


def test_runs_beside_suggestions(empty, database, lesson):
    video = indexed(database, lesson)
    empty.app.state.runner_token = "runner-secret"
    say(database, video, (1000, "Words."))
    url = f"{API}/{create(empty, video).json()['id']}"
    seen = empty.post(f"{url}/suggest/preview", json={}).json()
    assert empty.post(f"{url}/suggest", json={"digest": seen["digest"]}).is_success
    assert queue(empty, url).status_code == 202
    assert empty.post(f"{url}/suggest/cancel").status_code == 204
    assert empty.get(f"{url}/essay").json()["job"]["active"] is True
