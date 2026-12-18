from server.grouping import key, similar
from server.models import Draft


def test_keys_and_similarity():
    assert key("Knee-cut  Pass", "top") == key("knee cut pass", "top")
    assert key("Knee Cut Pass", "top") != key("Knee Cut Pass", "bottom")
    assert similar("Knee Slice", "Knee Cut Pass") >= 0.5
    assert similar("Knee Cut from half guard", "Knee Cut Pass") >= 0.5
    assert similar("Knee Shield", "Knee Cut") < 0.5
    assert similar("Old School Sweep", "Knee Cut Pass") == 0


def test_combined_step_round_trip():
    ref = {
        "techniqueId": "00000000-0000-0000-0000-000000000001",
        "revision": 1,
        "stepIndex": 0,
    }
    draft = Draft(
        name="Knee Cut Pass",
        position="Half Guard",
        role="top",
        tags=[],
        steps=[
            {
                "cue": "Win the underhook",
                "basedOn": [ref],
                "teachers": ["Coach A"],
                "variations": [
                    {"label": "Coach B", "text": "Frame first", "basedOn": [ref]}
                ],
            }
        ],
    )
    step = draft.model_dump(mode="json")["steps"][0]
    assert step["basedOn"] == [ref] and step["teachers"] == ["Coach A"]
    assert step["variations"][0]["label"] == "Coach B"
    assert step["variations"][0]["excerptId"] is None


import psycopg
import pytest
from psycopg.rows import dict_row


def technique(name, role="top", cues=("Win the underhook", "Slide the knee")):
    return {
        "name": name,
        "position": "Half Guard",
        "role": role,
        "tags": ["halfguard"],
        "steps": [
            {
                "cue": c,
                "detail": "",
                "startMs": i * 1000,
                "endMs": i * 1000 + 900,
                "stillMs": i * 1000,
                "uncertain": [],
                "excerptId": None,
            }
            for i, c in enumerate(cues)
        ],
    }


@pytest.fixture
def publish(database):
    """Publish drafts the way analyses do, from a given source video."""
    from server.analysis import create_drafts
    from server.models import Source

    def run(techniques, title="Vol 1.mp4", instructor="Coach A"):
        with psycopg.connect(database, row_factory=dict_row) as conn:
            source = Source(id="video", title=title, instructor=instructor, notes="")
            return [str(k) for k in create_drafts(conn, techniques, {}, source)]

    return run


def cards(client, **params):
    return client.get("/api/techniques", params=params).json()


def test_publish_groups_exact_matches(empty, publish):
    (a,) = publish([technique("Knee Cut Pass")])
    (b, _c) = publish(
        [technique("knee-cut pass"), technique("Knee Cut Pass", role="bottom")],
        title="Vol 2.mp4",
        instructor="Coach B",
    )
    listed = cards(empty)
    assert len(listed) == 2
    (group_card,) = [x for x in listed if x["versionCount"] == 2]
    assert group_card["groupId"] and group_card["role"] == "top"
    group = empty.get(f"/api/groups/{group_card['groupId']}").json()
    assert (
        sorted(v["id"] for v in group["versions"]) == sorted([a, b])
        and group["combined"] is None
    )
    assert [x["name"] for x in cards(empty, q="slide")] == [
        "Knee Cut Pass",
        "Knee Cut Pass",
    ]


def test_split_rename_join_and_memory(empty, publish):
    (a,) = publish([technique("Knee Cut Pass")])
    (b,) = publish([technique("Knee Cut Pass")], title="Vol 2.mp4")
    gid = empty.get(f"/api/techniques/{a}").json()["groupId"]
    assert (
        empty.patch(f"/api/groups/{gid}", json={"name": "Knee Slice Pass"}).json()[
            "name"
        ]
        == "Knee Slice Pass"
    )
    assert (
        empty.post(f"/api/groups/{gid}/split", json={"techniqueId": b}).status_code
        == 200
    )
    # The group ends visibly: two plain cards, no group card with one version.
    assert sorted(x["versionCount"] for x in cards(empty)) == [1, 1]
    # A replacement draft from the same source never rejoins automatically.
    (b2,) = publish([technique("Knee Cut Pass")], title="Vol 2.mp4")
    assert (
        empty.get(f"/api/techniques/{b2}").json()["groupId"] in (None, gid)
        and len(empty.get(f"/api/groups/{gid}").json()["versions"]) == 1
    )
    # Joining by hand works and clears the memory.
    joined = empty.post(
        "/api/groups/join", json={"techniqueId": b, "targetId": a}
    ).json()
    assert sorted(v["id"] for v in joined["versions"]) == sorted([a, b])


def test_backfill_groups_existing_drafts_once(database, empty, publish):
    from server.grouping import backfill

    ids = publish([technique("Knee Cut Pass")]) + publish(
        [technique("Knee Cut Pass")], title="Vol 2.mp4"
    )
    owner = empty.post(
        "/api/techniques",
        json={
            "name": "Knee Cut Pass",
            "position": "Guard",
            "role": "top",
            "tags": [],
            "steps": [{"cue": "x"}],
        },
    ).json()
    with psycopg.connect(database, row_factory=dict_row) as conn:
        conn.execute("UPDATE techniques SET group_id=NULL, origin='owner'")
        conn.execute("DELETE FROM groups")
        conn.execute("DELETE FROM settings WHERE key='groups_v1'")
        conn.execute(
            "INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,status,drafts) VALUES ('x','x',0,1,'transcript-only','done',%s)",
            (ids,),
        )
        backfill(conn)
        rows = conn.execute(
            "SELECT id::text, origin, group_id FROM techniques"
        ).fetchall()
    origin = {r["id"]: r for r in rows}
    assert (
        origin[owner["id"]]["origin"] == "owner"
        and origin[ids[0]]["origin"] == "analysis"
    )
    assert origin[ids[0]]["group_id"] == origin[ids[1]]["group_id"] is not None
    assert origin[owner["id"]]["group_id"] is None


TOKEN = {"Authorization": "Bearer runner-secret"}


def test_suggestions(empty, publish):
    empty.app.state.runner_token = "runner-secret"
    publish([technique("Knee Cut Pass")])
    publish([technique("Knee Cut Pass")], title="Vol 2.mp4")
    (slice_,) = publish([technique("Knee Slice")], title="Vol 3.mp4")
    (variant,) = publish([technique("Knee Cut from half guard")], title="Vol 4.mp4")
    publish([technique("Knee Shield", role="top")], title="Vol 5.mp4")
    found = empty.get("/api/suggestions").json()
    pairs = {(s["a"]["name"], s["b"]["name"]) for s in found}
    assert ("Knee Slice", "Knee Cut Pass") in pairs
    assert ("Knee Cut from half guard", "Knee Cut Pass") in pairs
    assert not any("Knee Shield" in pair for pair in pairs)
    by_name = {s["a"]["name"]: s for s in found if s["b"]["name"] == "Knee Cut Pass"}

    # Ask Codex: a text-only match job, no video needed.
    ask = by_name["Knee Slice"]
    assert empty.post(f"/api/suggestions/{ask['id']}/ask").status_code == 202
    job = empty.post("/api/runner/claim", json={"runner": "r"}, headers=TOKEN).json()
    assert job["kind"] == "match" and job["payload"]["a"]["name"] == "Knee Slice"
    assert job["stills"] == [] and job["payload"]["b"]["cues"]
    held = TOKEN | {"X-Lease": job["lease"]}
    answer = {"same": True, "reason": "Both slice the knee across from half guard."}
    assert (
        empty.post(
            f"/api/runner/jobs/{job['id']}/result", json=answer, headers=held
        ).status_code
        == 200
    )
    (asked,) = [s for s in empty.get("/api/suggestions").json() if s["id"] == ask["id"]]
    assert asked["verdict"] == "same" and asked["reason"].startswith("Both slice")

    assert empty.post(f"/api/suggestions/{ask['id']}/same").status_code == 200
    group = empty.get(
        f"/api/groups/{empty.get(f'/api/techniques/{slice_}').json()['groupId']}"
    ).json()
    assert len(group["versions"]) == 3
    other = by_name["Knee Cut from half guard"]
    assert empty.post(f"/api/suggestions/{other['id']}/different").status_code == 200
    empty.post("/api/suggestions/find")
    names = {
        (s["a"]["name"], s["b"]["name"]) for s in empty.get("/api/suggestions").json()
    }
    assert ("Knee Cut from half guard", "Knee Cut Pass") not in names
    assert empty.get(f"/api/techniques/{variant}").json()["groupId"] is None


def claim_job(client):
    job = client.post("/api/runner/claim", json={"runner": "r"}, headers=TOKEN).json()
    return job, TOKEN | {"X-Lease": job["lease"]}


COMBINED = {
    "steps": [
        {
            "cue": "Win the underhook",
            "detail": "Both coaches start here.",
            "basedOn": [{"version": "V1", "step": 1}, {"version": "V2", "step": 1}],
            "uncertain": [],
            "variations": [
                {
                    "version": "V2",
                    "text": "Frame on the hip first.",
                    "basedOn": [{"version": "V2", "step": 2}],
                }
            ],
        },
        {
            "cue": "Invented",
            "detail": "",
            "basedOn": [{"version": "V9", "step": 1}],
            "uncertain": [],
            "variations": [],
        },
    ]
}


def test_combined_guide_flow(database, empty, publish):
    empty.app.state.runner_token = "runner-secret"
    (a,) = publish(
        [technique("Knee Cut Pass", cues=("Underhook", "Knee across"))],
        title="Vol 1.mp4",
        instructor="Coach A",
    )
    (b,) = publish(
        [technique("Knee Cut Pass", cues=("Underhook too", "Hip frame"))],
        title="Passing.mp4",
        instructor="Coach B",
    )
    own = empty.post(
        "/api/techniques",
        json={
            "name": "My knee cut",
            "position": "Half Guard",
            "role": "top",
            "tags": [],
            "steps": [{"cue": "Mine"}],
        },
    ).json()
    gid = empty.post(
        "/api/groups/join", json={"techniqueId": own["id"], "targetId": a}
    ).json()["id"]

    preview = empty.post(
        f"/api/groups/{gid}/combine/preview", json={"includeOwn": False}
    ).json()
    included = {v["id"]: v["included"] for v in preview["versions"]}
    assert included == {a: True, b: True, own["id"]: False} and preview["calls"] == 1
    assert (
        empty.post(f"/api/groups/{gid}/combine", json={"includeOwn": False}).status_code
        == 202
    )
    assert empty.get(f"/api/groups/{gid}").json()["writing"] is True

    job, held = claim_job(empty)
    assert job["kind"] == "combine" and job["stills"] == []
    # Text-only jobs have no video: heartbeats must not treat them as moved.
    beat = empty.post(
        f"/api/runner/jobs/{job['id']}/heartbeat",
        json={"status": "analyzing"},
        headers=held,
    )
    assert beat.json() == {"mode": "transcript-only", "canceled": False}
    assert [(v["label"], v["teacher"]) for v in job["payload"]["versions"]] == [
        ("V1", "Coach A"),
        ("V2", "Coach B"),
    ]
    assert (
        empty.post(
            f"/api/runner/jobs/{job['id']}/result", json=COMBINED, headers=held
        ).status_code
        == 200
    )

    group = empty.get(f"/api/groups/{gid}").json()
    combined = group["combined"]
    assert (
        combined
        and combined["kind"] == "combined"
        and combined["status"] == "ai-generated"
    )
    (step,) = combined["steps"]
    assert step["teachers"] == ["Coach A", "Coach B"]
    assert step["basedOn"][0] == {"techniqueId": a, "revision": 1, "stepIndex": 0}
    assert (
        step["variations"][0]["label"] == "Coach B"
        and step["variations"][0]["basedOn"][0]["stepIndex"] == 1
    )
    assert group["stale"] is False and group["writing"] is False

    # Editing keeps references, teachers and variations.
    edited = dict(combined, revision=combined["revision"])
    edited["steps"][0]["cue"] = "Win the underhook first"
    saved = empty.put(f"/api/techniques/{combined['id']}", json=edited).json()
    assert (
        saved["steps"][0]["basedOn"] == step["basedOn"]
        and saved["steps"][0]["variations"]
    )

    # A new version makes the guide stale; an update adds a revision.
    publish([technique("Knee Cut Pass")], title="Vol 3.mp4", instructor="Coach A")
    group = empty.get(f"/api/groups/{gid}").json()
    assert group["stale"] is True and group["newVersions"] == 1
    empty.post(f"/api/groups/{gid}/combine", json={"includeOwn": False})
    # The privacy of a version's video is rechecked when the runner claims the job.
    with psycopg.connect(database) as conn:
        conn.execute(
            "INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,status,drafts) VALUES ('x','Series/Vol 1.mp4',0,1,'transcript-only','done',%s)",
            ([a],),
        )
        conn.execute("INSERT INTO privacy VALUES ('Series','local-only')")
    job, held = claim_job(empty)
    # Coach A's Vol 1 version is now excluded; the rest are relabeled V1, V2.
    assert [v["teacher"] for v in job["payload"]["versions"]] == [
        "Coach A · Vol 3.mp4",
        "Coach B",
    ]
    update = {
        "steps": [
            dict(
                COMBINED["steps"][0],
                basedOn=[{"version": "V1", "step": 1}],
                variations=[],
            )
        ]
    }
    empty.post(f"/api/runner/jobs/{job['id']}/result", json=update, headers=held)
    latest = empty.get(f"/api/groups/{gid}").json()["combined"]
    assert (
        latest["revision"] == saved["revision"] + 1
        and latest["status"] == "ai-generated"
    )
    assert latest["steps"][0]["teachers"] == ["Coach A · Vol 3.mp4"]


def test_review_regressions(database, empty, publish):
    empty.app.state.runner_token = "runner-secret"
    # C1: split B out, then Analyze again replaces A: the new A must not regroup with B.
    (a,) = publish([technique("Knee Cut Pass")], title="Vol 1.mp4")
    (b,) = publish([technique("Knee Cut Pass")], title="Vol 2.mp4")
    gid = empty.get(f"/api/techniques/{a}").json()["groupId"]
    empty.post(f"/api/groups/{gid}/split", json={"techniqueId": b})
    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM techniques WHERE id=%s", (a,))
    (_a2,) = publish([technique("Knee Cut Pass")], title="Vol 1.mp4")
    assert empty.get(f"/api/techniques/{b}").json()["groupId"] is None
    assert all(c["versionCount"] == 1 for c in cards(empty))

    # M6: a renamed group is found by its new name.
    (c,) = publish([technique("Backstep")], title="Vol 3.mp4")
    (d,) = publish([technique("Backstep")], title="Vol 4.mp4")
    group = empty.get(f"/api/techniques/{c}").json()["groupId"]
    empty.patch(f"/api/groups/{group}", json={"name": "Reverse knee cut"})
    assert [x["name"] for x in cards(empty, q="reverse")] == ["Reverse knee cut"]

    # I2: a version deleted after queueing is dropped and noted, not a crash.
    empty.post(f"/api/groups/{group}/combine", json={"includeOwn": False})
    # I5: a second submit while writing is refused.
    assert (
        empty.post(
            f"/api/groups/{group}/combine", json={"includeOwn": False}
        ).status_code
        == 409
    )
    job, held = claim_job(empty)
    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM techniques WHERE id=%s", (d,))
    result = empty.post(
        f"/api/runner/jobs/{job['id']}/result", json=COMBINED, headers=held
    )
    assert result.status_code == 200
    with (
        psycopg.connect(database) as conn,
        pytest.raises(psycopg.errors.UniqueViolation),
    ):
        conn.execute(
            "INSERT INTO techniques(id, kind, group_id) VALUES (gen_random_uuid(), 'combined', %s), (gen_random_uuid(), 'combined', %s)",
            (group, group),
        )


def test_match_respects_privacy_and_answers_stick(database, empty, publish):
    empty.app.state.runner_token = "runner-secret"
    (a,) = publish([technique("Knee Cut Pass")])
    (_b,) = publish([technique("Knee Cut Pass")], title="Vol 2.mp4")
    (s,) = publish([technique("Knee Slice")], title="Vol 3.mp4")
    (suggestion,) = empty.get("/api/suggestions").json()
    with psycopg.connect(database) as conn:
        conn.execute(
            "INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,status,drafts) VALUES ('x','Private/Vol 3.mp4',0,1,'transcript-only','done',%s)",
            ([s],),
        )
        conn.execute("INSERT INTO privacy VALUES ('Private','local-only')")
    # I3: nothing from a local-only video is sent to Codex.
    assert empty.post(f"/api/suggestions/{suggestion['id']}/ask").status_code == 409
    # I4: a dismissed pair stays dismissed after renaming and after a new draft id.
    empty.post(f"/api/suggestions/{suggestion['id']}/different")
    gid = empty.get(f"/api/techniques/{a}").json()["groupId"]
    empty.patch(f"/api/groups/{gid}", json={"name": "Knee cut"})
    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM techniques WHERE id=%s", (s,))
    publish([technique("Knee Slice")], title="Vol 3.mp4")
    empty.post("/api/suggestions/find")
    assert empty.get("/api/suggestions").json() == []


OWN = {"position": "Half Guard", "role": "top", "tags": [], "steps": [{"cue": "Mine"}]}


def test_grouping_from_the_editor_and_by_hand(database, empty, publish):
    empty.app.state.runner_token = "runner-secret"
    (a,) = publish([technique("Knee Cut Pass")])
    # Saving a technique with the same name and role groups it.
    own = empty.post("/api/techniques", json=OWN | {"name": "knee cut pass"}).json()
    assert (
        own["groupId"]
        and own["groupId"] == empty.get(f"/api/techniques/{a}").json()["groupId"]
    )
    # After splitting it out, saving it again does not regroup it.
    empty.post(f"/api/groups/{own['groupId']}/split", json={"techniqueId": own["id"]})
    current = empty.get(f"/api/techniques/{own['id']}").json()
    resaved = empty.put(
        f"/api/techniques/{own['id']}", json=current | {"revision": current["revision"]}
    ).json()
    assert resaved["groupId"] is None

    # Group by hand with any technique, including through a group's combined guide.
    (b,) = publish([technique("Backstep")], title="Vol 2.mp4")
    (_c,) = publish([technique("Backstep")], title="Vol 3.mp4")
    gid = empty.get(f"/api/techniques/{b}").json()["groupId"]
    empty.post(f"/api/groups/{gid}/combine", json={"includeOwn": False})
    job, held = claim_job(empty)
    empty.post(f"/api/runner/jobs/{job['id']}/result", json=COMBINED, headers=held)
    combined = empty.get(f"/api/groups/{gid}").json()["combined"]
    (d,) = publish([technique("Reverse step")], title="Vol 4.mp4")
    joined = empty.post(
        "/api/groups/join", json={"techniqueId": d, "targetId": combined["id"]}
    )
    assert joined.status_code == 200 and len(joined.json()["versions"]) == 3


def test_identical_names_suggested_unless_split(database, empty):
    first = empty.post(
        "/api/techniques", json=OWN | {"name": "Old School Sweep", "role": "bottom"}
    ).json()
    second = empty.post(
        "/api/techniques", json=OWN | {"name": "Old School Sweep", "role": "bottom"}
    ).json()
    # Guides made before automatic grouping existed: same name, never grouped.
    with psycopg.connect(database) as conn:
        conn.execute("UPDATE techniques SET group_id=NULL")
        conn.execute("DELETE FROM groups")
    empty.post("/api/suggestions/find")
    (found,) = empty.get("/api/suggestions").json()
    assert {found["a"]["id"], found["b"]["id"]} == {first["id"], second["id"]}
    assert found["score"] == 1.0
    empty.post(f"/api/suggestions/{found['id']}/same")
    gid = empty.get(f"/api/techniques/{first['id']}").json()["groupId"]
    empty.post(f"/api/groups/{gid}/split", json={"techniqueId": second["id"]})
    empty.post("/api/suggestions/find")
    assert empty.get("/api/suggestions").json() == []
