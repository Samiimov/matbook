from test_chart_suggest import claim, setup
from test_essay import submit
from test_instructionals import API

ASK = "What if the shield is low?"


def ask(empty, url, question=ASK):
    seen = empty.post(f"{url}/questions/preview").json()
    return empty.post(
        f"{url}/questions", json={"question": question, "digest": seen["digest"]}
    )


def reply(*items, answered=True):
    return {
        "answered": answered,
        "paragraphs": [{"text": t, "evidence": e} for t, e in items],
    }


def test_question_and_answer(empty, database, lesson):
    video, _, key, url = setup(empty, database, lesson)
    assert empty.get(f"{url}/questions").json() == []
    assert claim(empty).status_code == 204
    made = ask(empty, url, f"  {ASK} ")
    assert made.status_code == 202
    (waiting,) = empty.get(f"{url}/questions").json()
    assert (waiting["question"], waiting["status"]) == (ASK, "active")
    job = claim(empty).json()
    assert (job["kind"], job["stills"]) == ("question", [])
    assert job["payload"]["question"] == ASK
    good = reply(("Smash it.", ["S2", "S9"]), ("Invented.", ["S99"]))
    assert submit(empty, job, good).json() == {"ok": True}
    (done,) = empty.get(f"{url}/questions").json()
    assert (done["status"], done["answered"]) == ("done", True)
    assert done["paragraphs"] == [
        {
            "text": "Smash it.",
            "evidence": [
                {
                    "videoId": video,
                    "name": "lesson.mp4",
                    "startMs": 7000,
                    "endMs": 7500,
                }
            ],
        }
    ]
    (listed,) = [
        j for j in empty.get("/api/analyses").json() if j["kind"] == "question"
    ]
    assert listed["name"] == f"Question: {ASK}" and listed["targetId"] == key


def test_not_covered_and_failures(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)

    def result(data):
        ask(empty, url)
        ok = submit(empty, claim(empty).json(), data).json()["ok"]
        return ok, empty.get(f"{url}/questions").json()[0]

    ok, first = result(reply(answered=False))
    assert ok and first["status"] == "done" and first["answered"] is False
    # Something related is still useful, but must have a source.
    ok, near = result(reply(("Only high shields.", ["S1"]), answered=False))
    assert ok and len(near["paragraphs"]) == 1 and near["answered"] is False
    for bad in (reply(("No source.", [])), reply(), {"answered": "maybe"}):
        ok, failed = result(bad)
        assert not ok and failed["status"] == "failed"
        assert "rejected" in failed["error"] and failed["paragraphs"] == []


def test_limits_and_order(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    for bad in ("", "  ", "x" * 501):
        assert ask(empty, url, bad).status_code == 422
    stale = empty.post(f"{url}/questions", json={"question": ASK, "digest": "x"})
    assert stale.status_code == 409 and "changed" in stale.json()["detail"]
    for n in range(5):
        assert ask(empty, url, f"Question {n}").status_code == 202
    assert ask(empty, url).status_code == 409
    names = [q["question"] for q in empty.get(f"{url}/questions").json()]
    assert names == [f"Question {n}" for n in (4, 3, 2, 1, 0)]
    missing = f"{API}/00000000-0000-0000-0000-000000000000/questions"
    assert empty.get(missing).status_code == 404
    del empty.headers["origin"]
    assert empty.post(f"{url}/questions/preview").status_code == 403


def test_delete_privacy_and_retry(empty, database, lesson):
    _, _, _, url = setup(empty, database, lesson)
    ask(empty, url)
    job = claim(empty).json()
    (item,) = empty.get(f"{url}/questions").json()
    assert empty.delete(f"{url}/questions/{item['id']}").status_code == 204
    assert submit(empty, job, reply(("Late.", ["S1"]))).status_code == 409
    assert empty.get(f"{url}/questions").json() == []
    assert empty.delete(f"{url}/questions/{item['id']}").status_code == 404
    # Retrying the job of a deleted question must not send it again.
    empty.post(f"/api/analyses/{job['id']}/retry")
    assert claim(empty).status_code == 204
    ask(empty, url)
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    assert claim(empty).status_code == 204
    (blocked,) = empty.get(f"{url}/questions").json()
    assert blocked["status"] == "failed" and "may be sent" in blocked["error"]
    assert ask(empty, url).status_code == 409
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "transcript-only"})
    (listed,) = [
        j
        for j in empty.get("/api/analyses").json()
        if j["status"] == "blocked"
        and j["name"] == f"Question: {ASK}"
        and j["id"] != job["id"]
    ]
    empty.post(f"/api/analyses/{listed['id']}/retry")
    assert submit(empty, claim(empty).json(), reply(("Yes.", ["S1"]))).json()["ok"]
    assert empty.get(f"{url}/questions").json()[0]["status"] == "done"
    ask(empty, url)
    job = claim(empty).json()
    assert empty.delete(url).status_code == 204
    assert submit(empty, job, reply(("Late.", ["S1"]))).status_code == 409
