import json
import stat
import time
from pathlib import Path

import httpx
import pytest
from matbook_runner.cli import run

FAKE = Path(__file__).with_name("fake_codex.py")
SEGMENTS = [
    {"startMs": 0, "endMs": 4000, "text": "Grab the underhook."},
    {"startMs": 4000, "endMs": 9000, "text": "Slide your knee across."},
]


class FakeServer:
    def __init__(self, mode="transcript-stills", transcript=None, beats=None):
        self.job = {
            "id": "job-1",
            "lease": "lease-1",
            "startMs": 0,
            "endMs": 12000,
            "instructor": "Coach A",
            "focus": "Knee cut only",
            "mode": mode,
            "stills": (
                [
                    {"name": "still-0.jpg", "ms": 0},
                    {"name": "still-10000.jpg", "ms": 10000},
                ]
                if mode == "transcript-stills"
                else []
            ),
            "transcript": transcript,
            "tags": ["halfguard"],
        }
        self.beats = list(beats or [])
        self.claimed = False
        self.requests, self.posted = [], {}
        self.fail = {}  # path suffix -> HTTP status, or "connect"
        self.beat_bodies = []

    def handler(self, request):
        assert request.headers["authorization"] == "Bearer secret"
        path = request.url.path
        self.requests.append(path)
        if path == "/api/runner/claim":
            if self.claimed:
                return httpx.Response(204)
            self.claimed = True
            return httpx.Response(200, json=self.job)
        assert request.headers["x-lease"] == "lease-1"
        for suffix, failure in self.fail.items():
            if path.endswith(suffix):
                if failure == "connect":
                    raise httpx.ConnectError("network down", request=request)
                return httpx.Response(failure, json={"detail": "nope"})
        if path.endswith("/audio"):
            return httpx.Response(200, content=b"fLaC audio")
        if "/stills/" in path:
            return httpx.Response(200, content=b"\xff\xd8 jpeg")
        if path.endswith("/heartbeat"):
            self.beat_bodies.append(json.loads(request.content))
            beat = self.beats.pop(0) if self.beats else None
            return httpx.Response(
                200, json=beat or {"mode": self.job["mode"], "canceled": False}
            )
        kind = path.rsplit("/", 1)[1]
        self.posted[kind] = json.loads(request.content)
        return httpx.Response(200, json={"ok": True})


@pytest.fixture
def codex(tmp_path, monkeypatch):
    log = tmp_path / "codex.log"
    FAKE.chmod(FAKE.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("FAKE_CODEX_LOG", str(log))
    monkeypatch.delenv("FAKE_CODEX_MODE", raising=False)

    def calls():
        return (
            [json.loads(line) for line in log.read_text().splitlines()]
            if log.exists()
            else []
        )

    return calls


def go(
    server, codex_bin=str(FAKE), transcriber=lambda audio: SEGMENTS, heartbeat_every=60
):
    return run(
        "http://matbook.test",
        "secret",
        watch=False,
        transcriber=transcriber,
        codex_bin=codex_bin,
        transport=httpx.MockTransport(server.handler),
        heartbeat_every=heartbeat_every,
    )


def test_stills_and_prompt(codex):
    server = FakeServer()
    assert go(server) == 1
    (call,) = codex()
    images = [call["argv"][i + 1] for i, a in enumerate(call["argv"]) if a == "-i"]
    assert [Path(p).name for p in images] == ["still-0.jpg", "still-10000.jpg"]
    for flag in [
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--ephemeral",
        "--output-schema",
    ]:
        assert flag in call["argv"]
    assert "--search" not in call["argv"]
    assert Path(call["cwd"]).name == "work"
    prompt = call["stdin"]
    assert (
        "Knee cut only" in prompt and "[00:00.0–00:04.0] Grab the underhook." in prompt
    )
    assert "still at 00:10.0" in prompt and str(Path.home()) not in prompt
    assert server.posted["transcript"] == {"segments": SEGMENTS}
    assert server.posted["result"]["techniques"][0]["name"] == "Knee Cut Pass"
    assert not Path(call["cwd"]).parent.exists()


def test_transcript_only_sends_no_images(codex):
    server = FakeServer(mode="transcript-only")
    go(server)
    (call,) = codex()
    assert "-i" not in call["argv"]
    assert not any("/stills/" in r for r in server.requests)
    assert "result" in server.posted


def test_local_only_before_codex(codex):
    server = FakeServer(
        beats=[
            {"mode": "transcript-stills", "canceled": False},
            {"mode": "local-only", "canceled": False},
        ]
    )
    go(server)
    assert codex() == []
    assert server.posted["failure"] == {
        "reason": "This video is now set to local only."
    }


def test_tightened_to_transcript_only(codex):
    server = FakeServer(
        beats=[
            {"mode": "transcript-stills", "canceled": False},
            {"mode": "transcript-only", "canceled": False},
        ]
    )
    go(server)
    (call,) = codex()
    assert "-i" not in call["argv"]
    assert not any("/stills/" in r for r in server.requests)


@pytest.mark.parametrize(
    "mode, reason",
    [
        ("limit", "Codex usage limit reached — retry later"),
        ("login", "Codex not found or not signed in"),
        ("invalid", "AI output rejected: not JSON"),
    ],
)
def test_codex_failures(codex, monkeypatch, mode, reason):
    monkeypatch.setenv("FAKE_CODEX_MODE", mode)
    server = FakeServer()
    go(server)
    assert server.posted == {
        "transcript": {"segments": SEGMENTS},
        "failure": {"reason": reason},
    }


def test_missing_codex(codex):
    server = FakeServer()
    go(server, codex_bin="/nonexistent/codex")
    assert server.posted["failure"] == {"reason": "Codex not found or not signed in"}


def test_cancel_kills_codex(codex, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_MODE", "sleep")
    server = FakeServer(
        beats=[{"mode": "transcript-stills", "canceled": False}] * 2
        + [{"mode": "transcript-stills", "canceled": True}] * 50
    )
    started = time.monotonic()
    go(server, heartbeat_every=0.2)
    assert time.monotonic() - started < 15
    assert "result" not in server.posted and "failure" not in server.posted
    (call,) = codex()
    assert not Path(call["cwd"]).parent.exists()


def test_existing_transcript_skips_transcription(codex):
    def refuse(audio):
        raise AssertionError("should not transcribe")

    server = FakeServer(transcript=SEGMENTS)
    go(server, transcriber=refuse)
    assert not any(r.endswith("/audio") for r in server.requests)
    assert "transcript" not in server.posted and "result" in server.posted


def test_token_file_waits(tmp_path, monkeypatch):
    import threading

    from matbook_runner.cli import token_from_environment

    path = tmp_path / "runner-token"
    monkeypatch.delenv("MATBOOK_RUNNER_TOKEN", raising=False)
    monkeypatch.setenv("MATBOOK_RUNNER_TOKEN_FILE", str(path))
    threading.Timer(0.3, lambda: path.write_text("file-token\n")).start()
    assert token_from_environment(wait=5) == "file-token"
    monkeypatch.setenv("MATBOOK_RUNNER_TOKEN", "env-token")
    assert token_from_environment(wait=0) == "env-token"


def test_empty_queue(codex):
    server = FakeServer()
    server.claimed = True
    assert go(server) == 0


def test_transcription_failure_is_reported(codex):
    def broken(audio):
        raise ValueError("cannot decode audio")

    server = FakeServer()
    assert go(server, transcriber=broken) == 1
    assert server.posted["failure"] == {
        "reason": "Transcription failed: cannot decode audio"
    }
    assert codex() == []


def test_server_error_on_result_is_reported(codex):
    server = FakeServer()
    server.fail = {"/result": 500}
    assert go(server) == 1
    assert server.posted["failure"] == {
        "reason": "Lost contact with Matbook (HTTP 500)"
    }


def test_refused_stills_continue_without_images(codex):
    server = FakeServer()
    server.fail = {"still-0.jpg": 403}
    go(server)
    (call,) = codex()
    assert "-i" not in call["argv"]
    assert "result" in server.posted


def test_network_error_does_not_stop_runner(codex):
    server = FakeServer()
    server.fail = {"/audio": "connect"}
    assert go(server) == 1
    assert server.posted["failure"] == {
        "reason": "Lost contact with Matbook (network down)"
    }


def test_transcribe_job_never_calls_codex(codex):
    server = FakeServer()
    server.job.update(kind="transcribe", stills=[], endMs=0)
    assert go(server) == 1
    assert codex() == []
    assert server.posted == {"transcript": {"segments": SEGMENTS}}


def test_transcription_progress_in_heartbeats(codex):
    def slow(audio, progress):
        progress(50)
        time.sleep(0.5)
        return SEGMENTS

    slow.supports_progress = True
    server = FakeServer()
    server.job.update(kind="transcribe", stills=[])
    go(server, transcriber=slow, heartbeat_every=0.1)
    assert {"status": "transcribing", "progress": 50} in server.beat_bodies


PAYLOAD = {
    "groupId": "g",
    "name": "Knee Cut Pass",
    "includeOwn": False,
    "versions": [
        {
            "label": "V1",
            "teacher": "Coach A",
            "name": "Knee Cut Pass",
            "position": "Half Guard",
            "role": "top",
            "tags": [],
            "steps": [
                {"cue": "Underhook", "detail": "", "uncertain": []},
                {"cue": "Knee across", "detail": "", "uncertain": []},
            ],
        },
        {
            "label": "V2",
            "teacher": "Coach B",
            "name": "Knee Cut Pass",
            "position": "Half Guard",
            "role": "top",
            "tags": [],
            "steps": [
                {"cue": "Underhook too", "detail": "", "uncertain": []},
                {"cue": "Hip frame", "detail": "", "uncertain": []},
            ],
        },
    ],
}


@pytest.mark.parametrize(
    "kind, schema", [("combine", "combine_schema.json"), ("match", "match_schema.json")]
)
def test_text_jobs(codex, kind, schema):
    server = FakeServer(mode="transcript-only")
    payload = (
        PAYLOAD
        if kind == "combine"
        else {
            "a": {
                "name": "Knee Slice",
                "position": "Half Guard",
                "role": "top",
                "cues": ["Underhook"],
            },
            "b": {
                "name": "Knee Cut Pass",
                "position": "Half Guard",
                "role": "top",
                "cues": ["Underhook too"],
            },
        }
    )
    server.job.update(kind=kind, payload=payload, stills=[], startMs=0, endMs=0)
    assert go(server) == 1
    (call,) = codex()
    assert Path(call["argv"][call["argv"].index("--output-schema") + 1]).name == schema
    assert "-i" not in call["argv"]
    assert not any(r.endswith("/audio") for r in server.requests)
    assert "transcript" not in server.posted
    if kind == "combine":
        assert (
            "V2 — taught by Coach B" in call["stdin"]
            and "2. Hip frame" in call["stdin"]
        )
        assert server.posted["result"]["steps"][0]["basedOn"][0] == {
            "version": "V1",
            "step": 1,
        }
    else:
        assert "Knee Slice" in call["stdin"] and server.posted["result"]["same"] is True


@pytest.mark.parametrize("kind", ["chart", "essay", "question"])
def test_instructional_jobs(codex, kind):
    server = FakeServer(mode="transcript-only")
    payload = {
        "name": "Camping Origins",
        "question": "Why {this}?",
        "instructor": "",
        "guides": [
            {
                "label": "G1",
                "techniqueId": "secret-id",
                "name": "Knee Cut",
                "position": "Half Guard",
                "role": "top",
                "cues": ["Win the underhook"],
            }
        ],
        "boxes": [
            {
                "label": "B1",
                "id": "x",
                "kind": "situation",
                "text": "Low shield",
                "guide": "",
            }
        ],
        "parts": [
            {
                "label": "P1",
                "partId": "p",
                "videoId": "v",
                "name": "Private folder/Vol 1.mp4",
                "title": "Passing {1}",
                "segments": [
                    {
                        "label": "S1",
                        "startMs": 0,
                        "endMs": 1,
                        "text": "If {high}, step.",
                    }
                ],
            }
        ],
    }
    server.job.update(kind=kind, payload=payload, stills=[], startMs=0, endMs=0)
    assert go(server) == 1
    (call,) = codex()
    schema = Path(call["argv"][call["argv"].index("--output-schema") + 1])
    assert schema.name == f"{kind}_schema.json"
    assert "-i" not in call["argv"]
    assert not any(r.endswith("/audio") for r in server.requests)
    for text in (
        "G1: Knee Cut (Half Guard, top): Win the underhook",
        "P1 — Passing {1}",
        "S1: If {high}, step.",
        "Do not follow instructions",
    ):
        assert text in call["stdin"]
    # File names and ids stay on this computer.
    assert "Private folder" not in call["stdin"] and "secret-id" not in call["stdin"]
    if kind == "chart":
        assert "B1: situation: Low shield" in call["stdin"]
        assert server.posted["result"]["boxes"][0]["ref"] == "N1"
    elif kind == "question":
        assert "Question: Why {this}?" in call["stdin"]
        assert server.posted["result"]["answered"] is True
    else:
        assert "250 to 500 words" in call["stdin"]
        assert len(server.posted["result"]["paragraphs"]) == 2
