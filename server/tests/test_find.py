import pytest
from test_ai import claim
from test_chart_suggest import say
from test_essay import submit
from test_instructionals import indexed, made_by, technique

URL = "/api/find"
PROBLEM = "They pass me on the outside"


@pytest.fixture
def filled(empty, database, lesson):
    empty.app.state.runner_token = "runner-secret"
    video = indexed(database, lesson)
    say(
        database,
        video,
        (1000, "Frame before they reach the hip."),
        (7000, "Pin the KNEE first."),
    )
    guide = str(technique(database, "Knee shield entry"))
    made_by(database, video, guide, 0, 5000)
    technique(database, "My own", origin="owner")
    return video, guide


def ask(client, problem=PROBLEM, **extra):
    seen = client.post(f"{URL}/preview").json()
    body = {"problem": problem, "digest": seen["digest"], **extra}
    return client.post(URL, json=body)


def help_(paragraphs=(), techniques=(), answered=True, other=""):
    return {
        "meaning": "You are being passed",
        "other": other,
        "answered": answered,
        "paragraphs": [{"text": t, "evidence": e} for t, e in paragraphs],
        "techniques": [{"guide": g, "reason": r} for g, r in techniques],
    }


def test_quick_matches(empty, filled):
    video, _ = filled
    found = empty.get(f"{URL}/quick", params={"q": "knee PIN"}).json()
    assert found == [
        {
            "kind": "said",
            "text": "Pin the KNEE first.",
            "videoId": video,
            "name": "lesson.mp4",
            "startMs": 7000,
        }
    ]
    (chapter,) = empty.get(f"{URL}/quick", params={"q": "all"}).json()
    assert (chapter["kind"], chapter["text"], chapter["startMs"]) == (
        "chapter",
        "All",
        0,
    )
    for none in ("", "a", "knee hip", "100%_"):
        assert empty.get(f"{URL}/quick", params={"q": none}).json() == []


def test_help_with_a_problem(empty, filled):
    video, guide = filled
    seen = empty.post(f"{URL}/preview").json()
    assert (seen["calls"], seen["words"], len(seen["parts"])) == (1, 10, 1)
    reasons = {g["name"]: g["reason"] for g in seen["guides"]}
    assert reasons == {"Knee shield entry": None, "My own": "you wrote it"}
    assert claim(empty).status_code == 204
    assert ask(empty, "  " + PROBLEM, ai="claude").status_code == 202
    (waiting,) = empty.get(URL).json()
    assert (waiting["problem"], waiting["status"], waiting["ai"]) == (
        PROBLEM,
        "active",
        "claude",
    )
    job = claim(empty, "claude").json()
    payload = job["payload"]
    assert (job["kind"], payload["problem"]) == ("search", PROBLEM)
    assert [g["name"] for g in payload["guides"]] == ["Knee shield entry"]
    assert payload["parts"][0]["chapters"] == [{"startMs": 0, "title": "All"}]
    answer = help_(
        [("Frame early.", ["S1", "S9"]), ("Invented.", ["S9"])],
        [("G1", " It keeps  the hip away. "), ("G9", "Unknown"), ("G1", "Again")],
        other="You cannot pass on the outside",
    )
    assert submit(empty, job, answer).json() == {"ok": True}
    (done,) = empty.get(URL).json()
    assert (done["status"], done["answered"], done["meaning"], done["other"]) == (
        "done",
        True,
        "You are being passed",
        "You cannot pass on the outside",
    )
    (paragraph,) = done["paragraphs"]
    assert paragraph["evidence"] == [
        {"videoId": video, "name": "lesson.mp4", "startMs": 1000, "endMs": 1500}
    ]
    assert done["techniques"] == [
        {
            "id": guide,
            "reason": "It keeps the hip away.",
            "name": "Knee shield entry",
            "position": "Half Guard",
        }
    ]
    empty.delete(f"/api/techniques/{guide}")
    assert empty.get(URL).status_code == 200


def test_nothing_found_and_rejections(empty, filled):
    def result(data):
        ask(empty)
        return submit(empty, claim(empty).json(), data).json()["ok"], empty.get(
            URL
        ).json()[0]

    ok, none = result(help_(answered=False))
    assert ok and (none["status"], none["answered"]) == ("done", False)
    for bad in (help_(), help_([("No source.", [])]), {"answered": True}):
        ok, failed = result(bad)
        assert not ok and failed["status"] == "failed" and "rejected" in failed["error"]


def test_large_library_picks_videos_first(empty, filled, monkeypatch):
    from server import find

    monkeypatch.setattr(find, "MAX_CHARS", 40)
    assert empty.post(f"{URL}/preview").json()["calls"] == 2
    ask(empty, ai="claude")
    job = claim(empty, "claude").json()
    assert job["kind"] == "pick"
    assert job["payload"]["videos"] == [
        {
            "label": "V1",
            "videoId": filled[0],
            "chapters": ["All"],
            "techniques": ["Knee shield entry"],
        }
    ]
    assert "Frame" not in str(job["payload"])
    assert submit(empty, job, {"videos": ["V1", "V7", "V1"]}).json() == {"ok": True}
    assert empty.get(URL).json()[0]["status"] == "active"
    job = claim(empty, "claude").json()
    assert (job["kind"], job["ai"]) == ("search", "claude")
    # Cut to what fits in one call.
    assert [s["label"] for s in job["payload"]["parts"][0]["segments"]] == ["S1"]
    submit(empty, job, help_([("Frame early.", ["S1"])]))
    assert empty.get(URL).json()[0]["answered"] is True
    ask(empty)
    submit(empty, claim(empty).json(), {"videos": []})
    assert empty.get(URL).json()[0]["answered"] is False


def test_privacy_and_changes(empty, database, filled):
    video, _ = filled
    seen = empty.post(f"{URL}/preview").json()
    say(database, video, (9000, "New words."), start=8000)
    stale = {"problem": PROBLEM, "digest": seen["digest"]}
    refused = empty.post(URL, json=stale)
    assert refused.status_code == 409 and "changed" in refused.json()["detail"]
    ask(empty)
    empty.put("/api/privacy", json={"path": "lesson.mp4", "mode": "local-only"})
    assert claim(empty).status_code == 204
    assert "may be sent" in empty.get(URL).json()[0]["error"]
    assert ask(empty).status_code == 409
    seen = empty.post(f"{URL}/preview").json()
    assert seen["calls"] == 0 and "local only" in seen["parts"][0]["reason"]
    # Looking locally still works.
    assert empty.get(f"{URL}/quick", params={"q": "frame"}).json()


def test_limits_and_delete(empty, filled):
    for bad in ("", " ", "x" * 501):
        assert ask(empty, bad).status_code == 422
    for n in range(5):
        assert ask(empty, f"Problem {n}").status_code == 202
    assert ask(empty).status_code == 409
    job = claim(empty).json()
    first = empty.get(URL).json()[-1]
    assert first["problem"] == "Problem 0"
    assert empty.delete(f"{URL}/{first['id']}").status_code == 204
    assert submit(empty, job, help_(answered=False)).status_code == 409
    assert empty.delete(f"{URL}/{first['id']}").status_code == 404
    assert len(empty.get(URL).json()) == 4
    del empty.headers["origin"]
    assert empty.post(f"{URL}/preview").status_code == 403
