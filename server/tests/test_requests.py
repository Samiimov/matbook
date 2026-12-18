import shutil
import subprocess

import psycopg
import pytest

TOKEN = {"Authorization": "Bearer runner-secret"}
SEGMENTS = [
    {"startMs": 0, "endMs": 4000, "text": "Grab the underhook."},
    {"startMs": 4000, "endMs": 9000, "text": "Slide the knee across."},
]


@pytest.fixture
def series(empty, tmp_path):
    root, output = tmp_path / "input", tmp_path / "output"
    (root / "Series").mkdir(parents=True)
    output.mkdir()
    empty.app.state.media_root, empty.app.state.output = root, output
    empty.app.state.runner_token = "runner-secret"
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
            str(root / "Series" / "Vol 2.mp4"),
        ],
        check=True,
    )
    for name in ["Vol 10.mp4", "Vol 1.mp4"]:
        shutil.copy(root / "Series" / "Vol 2.mp4", root / "Series" / name)
    return root, output


def drain(database, root, output):
    from server.worker import work_one

    for _ in range(60):
        if not work_one(database, root, output):
            return
    raise AssertionError("worker did not settle")


def claim(client):
    response = client.post("/api/runner/claim", json={"runner": "r"}, headers=TOKEN)
    return response.json() if response.status_code == 200 else None


def held(job):
    return TOKEN | {"X-Lease": job["lease"]}


def runs(client, key):
    (request,) = [r for r in client.get("/api/requests").json() if r["id"] == key]
    return request["runs"]


def test_preview_and_skips(empty, database, series):
    _root, _output = series
    preview = empty.post("/api/requests/preview", json={"path": "Series"}).json()
    assert [v["name"] for v in preview["videos"]] == [
        "Series/Vol 1.mp4",
        "Series/Vol 2.mp4",
        "Series/Vol 10.mp4",
    ]
    assert all(
        11_000 <= v["durationMs"] <= 13_000 and v["skip"] is None
        for v in preview["videos"]
    )
    assert preview["sections"] == 3
    empty.put("/api/privacy", json={"path": "Series/Vol 10.mp4", "mode": "local-only"})
    assert (
        empty.post("/api/requests/preview", json={"path": "Series"}).json()["videos"][
            2
        ]["skip"]
        == "local-only"
    )
    assert empty.post("/api/requests/preview", json={"path": "Nope"}).status_code == 404
    single = empty.post(
        "/api/requests/preview", json={"path": "Series/Vol 2.mp4"}
    ).json()
    assert [v["name"] for v in single["videos"]] == ["Series/Vol 2.mp4"]
    with psycopg.connect(database) as conn:
        assert conn.execute("SELECT count(*) FROM video_meta").fetchone()[0] == 3


def test_request_flow(empty, database, series):
    root, output = series
    empty.put("/api/privacy", json={"path": "Series/Vol 10.mp4", "mode": "local-only"})
    request = empty.post(
        "/api/requests",
        json={"path": "Series", "focus": "Passing", "instructor": "Coach"},
    )
    assert request.status_code == 201, request.text
    key = request.json()["id"]
    assert [(r["name"], r["status"]) for r in runs(empty, key)] == [
        ("Series/Vol 1.mp4", "queued"),
        ("Series/Vol 2.mp4", "queued"),
        ("Series/Vol 10.mp4", "skipped"),
    ]
    # A second request over the same folder skips videos already queued.
    again = empty.post("/api/requests/preview", json={"path": "Series"}).json()
    assert [v["skip"] for v in again["videos"]] == ["queued", "queued", "local-only"]

    drain(database, root, output)
    job = claim(empty)
    assert job["kind"] == "transcribe" and job["stills"] == []
    audio = empty.get(f"/api/runner/jobs/{job['id']}/audio", headers=held(job))
    assert audio.status_code == 200 and audio.content.startswith(b"fLaC")
    # Only the next video is transcribed ahead.
    second = claim(empty)
    assert second["kind"] == "transcribe"
    assert claim(empty) is None
    for j in (job, second):
        assert (
            empty.post(
                f"/api/runner/jobs/{j['id']}/transcript",
                json={"segments": SEGMENTS},
                headers=held(j),
            ).status_code
            == 200
        )
    drain(database, root, output)
    statuses = [r["status"] for r in runs(empty, key)]
    assert statuses[:2] == ["analyzing", "transcribed"]
    section = claim(empty)
    assert section["kind"] == "section" and section["transcript"] == SEGMENTS
    assert (section["startMs"], section["endMs"], section["focus"]) == (
        0,
        9000,
        "Passing",
    )
    assert [s["name"] for s in section["stills"]] == ["still-0.jpg"]
    assert not (output / "analysis" / section["id"] / "audio.flac").exists()
    with psycopg.connect(database) as conn:
        # One transcript per video fingerprint (path, size, mtime): two videos so far.
        assert conn.execute("SELECT count(*) FROM transcripts").fetchone()[0] == 2
    assert claim(empty) is None  # video 2's sections wait for video 1


def test_pause_cancel_and_blocked(empty, database, series):
    root, output = series
    key = empty.post("/api/requests", json={"path": "Series"}).json()["id"]
    assert empty.post(f"/api/requests/{key}/pause").json()["status"] == "paused"
    drain(database, root, output)
    assert claim(empty) is None
    empty.post(f"/api/requests/{key}/resume")
    (root / "Series" / "Vol 1.mp4").unlink()
    drain(database, root, output)
    assert runs(empty, key)[0]["status"] == "blocked"
    job = claim(empty)
    assert job and job["kind"] == "transcribe"
    assert empty.post(f"/api/requests/{key}/cancel").json()["status"] == "canceled"
    assert {r["status"] for r in runs(empty, key)} == {"blocked", "canceled"}
    beat = empty.post(
        f"/api/runner/jobs/{job['id']}/heartbeat",
        json={"status": "transcribing", "progress": 40},
        headers=held(job),
    )
    assert beat.json()["canceled"] is True
    assert claim(empty) is None


def knee(start, end, name="Knee Cut Pass", cue="Slide the knee"):
    return {
        "name": name,
        "position": "Half Guard",
        "role": "top",
        "tags": ["kneecut"],
        "steps": [
            {
                "cue": cue,
                "detail": "",
                "startMs": start,
                "endMs": end,
                "stillMs": start,
                "uncertain": [],
                "excerptId": None,
            }
        ],
    }


@pytest.fixture
def run_in_db(empty, database, series):
    """A request whose single run is analyzing, with sections inserted directly."""
    key = empty.post(
        "/api/requests", json={"path": "Series/Vol 1.mp4", "instructor": "Coach"}
    ).json()["id"]
    with psycopg.connect(database) as conn:
        run = conn.execute(
            "SELECT id, video_id FROM video_runs WHERE request_id=%s", (key,)
        ).fetchone()
        conn.execute("UPDATE video_runs SET status='analyzing' WHERE id=%s", (run[0],))

    def section(index, status, result=None, error=None):
        from psycopg.types.json import Jsonb

        with psycopg.connect(database) as conn:
            return conn.execute(
                """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,kind,run_id,section_index,
                                        status,result,error)
                   VALUES (%s,'Series/Vol 1.mp4',%s,%s,'transcript-stills','section',%s,%s,%s,%s,%s)
                   RETURNING id""",
                (
                    run[1],
                    index * 660_000,
                    index * 660_000 + 720_000,
                    run[0],
                    index,
                    status,
                    Jsonb(result) if result is not None else None,
                    error,
                ),
            ).fetchone()[0]

    return key, run[0], section


def techniques(client):
    return sorted(c["name"] for c in client.get("/api/techniques").json())


def test_run_publishes_merged_once(empty, database, series, run_in_db):
    root, output = series
    key, _run, section = run_in_db
    section(0, "ready", [knee(600_000, 700_000)])
    last = section(1, "analyzing")
    drain(database, root, output)
    assert techniques(empty) == []  # waits for every section
    with psycopg.connect(database) as conn:
        from psycopg.types.json import Jsonb

        conn.execute(
            "UPDATE analyses SET status='ready', result=%s WHERE id=%s",
            (
                Jsonb(
                    [
                        knee(690_000, 760_000, cue="Clear the foot"),
                        knee(1_300_000, 1_350_000, name="Backstep"),
                    ]
                ),
                last,
            ),
        )
    drain(database, root, output)
    assert techniques(empty) == ["Backstep", "Knee Cut Pass"]
    (merged,) = [
        c for c in empty.get("/api/techniques").json() if c["name"] == "Knee Cut Pass"
    ]
    steps = empty.get("/api/techniques/" + merged["id"]).json()["steps"]
    assert [s["cue"] for s in steps] == ["Slide the knee", "Clear the foot"]
    (run_row,) = runs(empty, key)
    assert run_row["status"] == "done" and len(run_row["drafts"]) == 2
    drain(database, root, output)
    assert len(techniques(empty)) == 2
    assert empty.get("/api/requests").json()[0]["status"] == "done"


def test_cancel_during_last_section_publishes_nothing(
    empty, database, series, run_in_db
):
    root, output = series
    key, _run, section = run_in_db
    section(0, "ready", [knee(600_000, 700_000)])
    section(1, "analyzing")
    empty.post(f"/api/requests/{key}/cancel")
    drain(database, root, output)
    assert techniques(empty) == []


def test_failed_section_and_retry(empty, database, series, run_in_db):
    root, output = series
    key, run, section = run_in_db
    section(0, "ready", [knee(600_000, 700_000)])
    section(1, "failed", error="Codex timed out")
    drain(database, root, output)
    (run_row,) = runs(empty, key)
    assert run_row["status"] == "done" and "Section 2" in run_row["error"]
    retried = empty.post(f"/api/requests/{key}/retry-failed").json()
    assert retried["status"] == "active" and len(retried["runs"]) == 2
    with psycopg.connect(database) as conn:
        from psycopg.types.json import Jsonb

        conn.execute(
            """UPDATE analyses SET status='ready', result=%s
               WHERE run_id=(SELECT id FROM video_runs WHERE retry_of=%s)""",
            (Jsonb([knee(1_300_000, 1_350_000, name="Backstep")]), run),
        )
    drain(database, root, output)
    assert techniques(empty) == ["Backstep", "Knee Cut Pass"]


def test_codex_limit_pauses_sections_not_transcription(empty, database, series):
    root, output = series
    empty.post("/api/requests", json={"path": "Series/Vol 1.mp4"}).json()["id"]
    drain(database, root, output)
    job = claim(empty)
    empty.post(
        f"/api/runner/jobs/{job['id']}/transcript",
        json={"segments": SEGMENTS},
        headers=held(job),
    )
    drain(database, root, output)
    section = claim(empty)
    assert section["kind"] == "section"
    reason = {"reason": "Codex usage limit reached — retry later"}
    empty.post(
        f"/api/runner/jobs/{section['id']}/failure", json=reason, headers=held(section)
    )
    data = empty.get("/api/analyses/" + section["id"]).json()
    assert data["status"] == "waiting"
    assert empty.get("/api/requests").json()[0]["codexPausedUntil"]
    assert claim(empty) is None  # sections wait during the pause
    with psycopg.connect(database) as conn:  # but transcription does not
        conn.execute("UPDATE analyses SET status='waiting' WHERE kind='transcribe'")
    assert claim(empty)["kind"] == "transcribe"
    with psycopg.connect(database) as conn:
        conn.execute(
            "UPDATE settings SET value=(now() - interval '1 minute')::text WHERE key='codex_paused_until'"
        )
        attempts = conn.execute(
            "SELECT attempts FROM analyses WHERE id=%s", (section["id"],)
        ).fetchone()[0]
    assert attempts == 0
    again = claim(empty)
    assert again["id"] == section["id"]
    # Other failures: retried once, then failed.
    empty.post(
        f"/api/runner/jobs/{again['id']}/failure",
        json={"reason": "Codex timed out"},
        headers=held(again),
    )
    assert empty.get("/api/analyses/" + section["id"]).json()["status"] == "waiting"
    third = claim(empty)
    empty.post(
        f"/api/runner/jobs/{third['id']}/failure",
        json={"reason": "Codex timed out"},
        headers=held(third),
    )
    assert empty.get("/api/analyses/" + section["id"]).json()["status"] == "failed"


def test_analyze_again_replaces_only_untouched(empty, database, series):
    from psycopg.types.json import Jsonb

    root, output = series

    def run_with(again, result):
        key = empty.post(
            "/api/requests", json={"path": "Series/Vol 1.mp4", "again": again}
        ).json()["id"]
        with psycopg.connect(database) as conn:
            run, video = conn.execute(
                "SELECT id, video_id FROM video_runs WHERE request_id=%s", (key,)
            ).fetchone()
            conn.execute("UPDATE video_runs SET status='analyzing' WHERE id=%s", (run,))
            conn.execute(
                """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,kind,run_id,section_index,status,result)
                   VALUES (%s,'Series/Vol 1.mp4',0,720000,'transcript-stills','section',%s,0,'ready',%s)""",
                (video, run, Jsonb(result)),
            )
        drain(database, root, output)

    run_with(
        False, [knee(1000, 5000, name="Pass A"), knee(10_000, 20_000, name="Pass B")]
    )
    manual = empty.post(
        "/api/techniques",
        json={
            "name": "Manual",
            "position": "Guard",
            "role": "top",
            "tags": [],
            "steps": [{"cue": "x"}],
        },
    ).json()
    ids = {c["name"]: c["id"] for c in empty.get("/api/techniques").json()}
    edited = empty.get("/api/techniques/" + ids["Pass B"]).json()
    edited.update(revision=1, name="Pass B (mine)")
    assert empty.put("/api/techniques/" + ids["Pass B"], json=edited).status_code == 200
    assert (
        empty.post("/api/requests/preview", json={"path": "Series/Vol 1.mp4"}).json()[
            "videos"
        ][0]["skip"]
        == "analyzed"
    )
    run_with(True, [knee(1000, 5000, name="Pass C")])
    assert techniques(empty) == ["Manual", "Pass B (mine)", "Pass C"]
    assert manual["name"] == "Manual"


def test_one_active_run_per_video(empty, database, series):
    empty.post("/api/requests", json={"path": "Series/Vol 1.mp4"})
    with psycopg.connect(database) as conn:
        request, video = conn.execute(
            "SELECT request_id, video_id FROM video_runs"
        ).fetchone()
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(
                "INSERT INTO video_runs(request_id,position,video_id,name,mode) VALUES (%s,9,%s,'x','transcript-stills')",
                (request, video),
            )


def test_failed_rerun_keeps_earlier_drafts(empty, database, series, run_in_db):
    root, output = series
    _key, _run, section = run_in_db
    section(0, "ready", [knee(1000, 5000, name="Pass A")])
    drain(database, root, output)
    again = empty.post(
        "/api/requests", json={"path": "Series/Vol 1.mp4", "again": True}
    ).json()["id"]
    with psycopg.connect(database) as conn:
        run2, video = conn.execute(
            "SELECT id, video_id FROM video_runs WHERE request_id=%s", (again,)
        ).fetchone()
        conn.execute("UPDATE video_runs SET status='analyzing' WHERE id=%s", (run2,))
        conn.execute(
            """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,kind,run_id,section_index,status,error)
               VALUES (%s,'Series/Vol 1.mp4',0,720000,'transcript-stills','section',%s,0,'failed','Codex timed out')""",
            (video, run2),
        )
    drain(database, root, output)
    assert techniques(empty) == ["Pass A"]
    (failed_run,) = runs(empty, again)
    assert failed_run["status"] == "failed"


def test_completely_failed_video_is_offered_again(empty, database, series, run_in_db):
    root, output = series
    key, _run, section = run_in_db
    section(0, "failed", error="Codex not found or not signed in")
    drain(database, root, output)
    assert runs(empty, key)[0]["status"] == "failed"
    preview = empty.post(
        "/api/requests/preview", json={"path": "Series/Vol 1.mp4"}
    ).json()
    assert preview["videos"][0]["skip"] is None


def test_rejected_output_gets_second_attempt(empty, database, series):
    root, output = series
    empty.post("/api/requests", json={"path": "Series/Vol 1.mp4"})
    drain(database, root, output)
    job = claim(empty)
    empty.post(
        f"/api/runner/jobs/{job['id']}/transcript",
        json={"segments": SEGMENTS},
        headers=held(job),
    )
    drain(database, root, output)
    for expected in ["waiting", "failed"]:
        section = claim(empty)
        empty.post(
            f"/api/runner/jobs/{section['id']}/result",
            json={"techniques": "x"},
            headers=held(section),
        )
        data = empty.get("/api/analyses/" + section["id"]).json()
        assert data["status"] == expected and data["error"].startswith(
            "AI output rejected"
        )


def test_changed_before_turn_blocks(empty, database, series):
    root, output = series
    key = empty.post("/api/requests", json={"path": "Series"}).json()["id"]
    drain(database, root, output)
    for _ in range(2):
        job = claim(empty)
        empty.post(
            f"/api/runner/jobs/{job['id']}/transcript",
            json={"segments": SEGMENTS},
            headers=held(job),
        )
    drain(database, root, output)  # video 1's sections are created
    # Video 2 was transcribed ahead; now it changes before its turn.
    (root / "Series" / "Vol 2.mp4").write_bytes(b"changed")
    with psycopg.connect(database) as conn:  # video 1's sections all fail
        conn.execute("UPDATE analyses SET status='failed' WHERE kind='section'")
    drain(database, root, output)
    assert [r["status"] for r in runs(empty, key)][1] == "blocked"


def test_whole_video_audio_timeout_scales():
    from server.worker import audio_timeout

    assert audio_timeout(10_000) == 300
    assert audio_timeout(6 * 3600_000) >= 3 * 3600


def test_video_status(empty, database, series, run_in_db):
    root, output = series

    def status(name):
        (video,) = [v for v in empty.get("/api/videos").json() if v["name"] == name]
        return video["status"]

    assert status("Series/Vol 2.mp4") is None
    assert status("Series/Vol 1.mp4") == "active"  # its run is analyzing
    _key, _run, section = run_in_db
    section(0, "ready", [knee(1000, 5000)])
    drain(database, root, output)
    assert status("Series/Vol 1.mp4") == "analyzed"


def events(client, key, after=None):
    params = {"after": after} if after is not None else {}
    return client.get(f"/api/requests/{key}/events", params=params).json()


def test_activity_for_one_video(empty, database, series):
    root, output = series
    key = empty.post(
        "/api/requests", json={"path": "Series/Vol 1.mp4", "focus": "Passing"}
    ).json()["id"]
    drain(database, root, output)
    job = claim(empty)
    empty.post(
        f"/api/runner/jobs/{job['id']}/transcript",
        json={"segments": SEGMENTS},
        headers=held(job),
    )
    drain(database, root, output)
    section = claim(empty)
    result = {
        "techniques": [
            {
                "name": "Knee Cut Pass",
                "position": "Half Guard",
                "role": "top",
                "tags": ["kneecut"],
                "steps": [
                    {
                        "cue": "Slide",
                        "detail": "",
                        "startSec": 1,
                        "endSec": 4,
                        "stillSec": 2,
                        "uncertain": [],
                    },
                    {
                        "cue": "Late",
                        "detail": "",
                        "startSec": 8,
                        "endSec": 30,
                        "stillSec": 9,
                        "uncertain": [],
                    },
                ],
            }
        ]
    }
    empty.post(
        f"/api/runner/jobs/{section['id']}/result", json=result, headers=held(section)
    )
    drain(database, root, output)
    log = list(reversed(events(empty, key)))
    assert [e["kind"] for e in log] == [
        "started",
        "audio",
        "transcribing",
        "transcript",
        "stills",
        "sent",
        "section-done",
        "published",
        "finished",
    ]
    text = {e["kind"]: e["message"] for e in log}
    assert text["started"] == 'Started: 1 video · focus "Passing"'
    assert text["audio"] == "Audio extracted from Vol 1.mp4 (12 s)"
    assert (
        text["transcript"] == "Transcript ready: 2 segments, 9 s of speech → 1 section"
    )
    assert text["sent"] == "Section 1 sent to Codex: transcript (7 words) + 1 still"
    assert text["section-done"].startswith(
        "Section 1 done: 1 technique: Knee Cut Pass (1 step)"
    )
    assert "outside the analyzed section" in text["section-done"]
    assert text["published"] == "Vol 1.mp4 done: 1 draft published"
    assert log[0]["video"] is None and log[1]["video"] == "Series/Vol 1.mp4"
    newest = log[-1]["id"]
    assert events(empty, key, after=newest) == []
    assert [e["kind"] for e in events(empty, key, after=log[-3]["id"])] == [
        "finished",
        "published",
    ]


def test_activity_problems(empty, database, series):
    root, output = series
    key = empty.post("/api/requests", json={"path": "Series/Vol 1.mp4"}).json()["id"]
    drain(database, root, output)
    job = claim(empty)
    empty.post(
        f"/api/runner/jobs/{job['id']}/transcript",
        json={"segments": SEGMENTS},
        headers=held(job),
    )
    drain(database, root, output)
    section = claim(empty)
    limit = {"reason": "Codex usage limit reached — retry later"}
    empty.post(
        f"/api/runner/jobs/{section['id']}/failure", json=limit, headers=held(section)
    )
    with psycopg.connect(database) as conn:
        conn.execute("UPDATE settings SET value=(now() - interval '1 minute')::text")
    for _ in range(2):
        section = claim(empty)
        empty.post(
            f"/api/runner/jobs/{section['id']}/failure",
            json={"reason": "Codex timed out"},
            headers=held(section),
        )
    empty.post(f"/api/requests/{key}/pause")
    empty.post(f"/api/requests/{key}/cancel")
    log = {e["kind"]: e["message"] for e in events(empty, key)}
    assert log["limit"].startswith("Codex limit reached: waiting until")
    assert log["retrying"] == "Section 1 failed: Codex timed out. Trying once more."
    assert (
        log["failed"] == "Section 1 failed: Codex timed out. Giving up on this section."
    )
    assert "paused" in log and "canceled" in log


def test_live_line_and_estimate(empty, database, series):
    root, output = series
    key = empty.post("/api/requests", json={"path": "Series/Vol 1.mp4"}).json()["id"]
    drain(database, root, output)
    job = claim(empty)
    with psycopg.connect(database) as conn:
        conn.execute(
            "UPDATE analyses SET progress=25, claimed_at=now() - interval '60 seconds' WHERE id=%s",
            (job["id"],),
        )
    (request,) = empty.get("/api/requests").json()
    assert request["live"] == "Transcribing Vol 1.mp4 … 25%"
    # 180 s more transcription + one section at the default 3 minutes.
    assert 350_000 <= request["etaMs"] <= 370_000
    empty.post(
        f"/api/runner/jobs/{job['id']}/transcript",
        json={"segments": SEGMENTS},
        headers=held(job),
    )
    drain(database, root, output)
    claim(empty)
    (request,) = empty.get("/api/requests").json()
    assert request["live"] == "Section 1: Codex is working" and request["liveSince"]
    empty.post(f"/api/requests/{key}/pause")
    (request,) = empty.get("/api/requests").json()
    assert request["live"] == "Paused"
    empty.post(f"/api/requests/{key}/cancel")
    (request,) = empty.get("/api/requests").json()
    assert request["live"] is None and request["etaMs"] is None
