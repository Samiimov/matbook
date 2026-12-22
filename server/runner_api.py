"""Endpoints for the analysis runner on the owner's computer.

They never read or change guides: the runner only fetches prepared inputs
and submits a transcript, a result or a failure for the job it holds.
"""

import hmac
import re
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import chart_suggest, essay, find, question, titles
from .ai import NAMES, Ai, limit_reached, pause, ready
from .combine import TEXT_KINDS
from .db import Database
from .events import base, log, plural
from .media import original
from .privacy import effective_mode, stricter

LEASE = "interval '15 minutes'"
WORKING = ("transcribing", "analyzing")
STILL = re.compile(r"^still-\d+\.jpg$")


def authorized(request: Request, authorization: Annotated[str, Header()] = ""):
    token = request.app.state.runner_token
    scheme, _, supplied = authorization.partition(" ")
    if (
        not token
        or scheme != "Bearer"
        or not hmac.compare_digest(supplied.encode(), token.encode())
    ):
        raise HTTPException(403, "Runner token required")


router = APIRouter(prefix="/api/runner", dependencies=[Depends(authorized)])
status_router = APIRouter(prefix="/api")


def seen(conn, ais: list[str] | None = None):
    conn.execute(
        """INSERT INTO runner_seen(singleton,seen_at,ais) VALUES (true, now(), coalesce(%s::text[], '{codex}'))
           ON CONFLICT (singleton) DO UPDATE
           SET seen_at = now(), ais = coalesce(%s::text[], runner_seen.ais)""",
        (ais, ais),
    )


MOVED = "The video was moved or changed. Analyze it again from its new location."


def current_mode(conn, row, request):
    """The stricter of the confirmed and current settings; None if the video moved.

    A moved or replaced video must take its new location's setting, which this job
    was never confirmed against, so it is treated as blocked.
    """
    if original(request.app.state.media_root, row["name"], row["video_id"]) is None:
        return None
    mode, _ = effective_mode(conn, row["name"])
    return stricter(row["mode"], mode)


def block(conn, key, reason):
    row = conn.execute(
        """UPDATE analyses SET status='blocked', runner=NULL, lease_until=NULL, error=%s
           WHERE id=%s RETURNING run_id, name""",
        (reason, key),
    ).fetchone()
    if row and row["run_id"] is not None:
        log(
            conn,
            "blocked",
            f"{base(row['name'])}: {reason}",
            run_id=row["run_id"],
            analysis_id=key,
        )


def folder(request, key):
    return request.app.state.output / "analysis" / str(key)


def holder(conn, key: UUID, lease: str):
    """Return the job if the caller holds a live lease, extending it."""
    seen(conn)
    row = conn.execute(
        f"""UPDATE analyses SET lease_until = now() + {LEASE}
            WHERE id=%s AND runner=%s AND status = ANY(%s) AND lease_until > now()
            RETURNING *""",
        (key, lease, list(WORKING)),
    ).fetchone()
    if not row:
        raise HTTPException(409, "This runner no longer holds the job")
    return row


Lease = Annotated[str, Header(alias="X-Lease")]
NO_LEASE = ""


class Claim(BaseModel):
    runner: str = Field(max_length=100)
    # The AIs this runner is signed in to; runners from before Claude do not say.
    ais: list[Ai] = ["codex"]


# Jobs of paused or canceled requests wait; manual analyses (no run) are always eligible.
# Jobs wait while their AI is paused (usage limit) or not signed in. Transcription needs neither.
CLAIMABLE = """(run_id IS NULL OR EXISTS (
    SELECT 1 FROM video_runs r JOIN requests q ON q.id = r.request_id
    WHERE r.id = analyses.run_id AND q.status = 'active'))
  AND (kind = 'transcribe' OR (ai = ANY(%s) AND NOT EXISTS (
    SELECT 1 FROM settings WHERE key = analyses.ai || '_paused_until'
    AND value::timestamptz > now())))"""
SECTION_ATTEMPTS = 2
# Text jobs about an instructional; each rechecks what may be sent when it is claimed.
WRITERS = {
    "chart": chart_suggest,
    "essay": essay,
    "question": question,
    "titles": titles,
    "pick": find,
    "search": find,
}


@router.post("/claim")
def claim(data: Claim, request: Request, conn: Database):
    seen(conn, data.ais)
    while True:
        row = conn.execute(
            f"""SELECT * FROM analyses
               WHERE (status='waiting' OR (status = ANY(%s) AND lease_until < now()))
                 AND {CLAIMABLE}
               ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED""",
            (list(WORKING), data.ais),
        ).fetchone()
        if not row:
            return Response(status_code=204)
        if row["kind"] in TEXT_KINDS:
            from .combine_guides import claim_payload

            # Text-only jobs need no video file; combine rechecks privacy per version.
            if row["kind"] in WRITERS:
                writer = WRITERS[row["kind"]]
                payload = writer.claim_payload(conn, request.app.state.media_root, row)
            else:
                payload = claim_payload(conn, row)
            if payload is None:
                block(conn, row["id"], "None of this text may be sent any more.")
                continue
            mode = "transcript-only"
        else:
            payload = None
            mode = current_mode(conn, row, request)
        if mode is None:
            block(conn, row["id"], MOVED)
            continue
        if mode == "local-only":
            block(conn, row["id"], "This video is now set to local only.")
            continue
        lease = str(uuid4())
        conn.execute(
            f"""UPDATE analyses SET status='transcribing', runner=%s, claimed_at = now(),
                lease_until = now() + {LEASE} WHERE id=%s""",
            (lease, row["id"]),
        )
        stills = []
        if mode == "transcript-stills" and row["kind"] == "section":
            names = sorted(
                (p.name for p in folder(request, row["id"]).glob("still-*.jpg")),
                key=lambda n: int(n[6:-4]),
            )
            stills = [{"name": n, "ms": int(n[6:-4])} for n in names]
        if row["run_id"] is not None:
            if row["kind"] == "transcribe":
                log(
                    conn,
                    "transcribing",
                    f"Transcribing {base(row['name'])} with Whisper",
                    run_id=row["run_id"],
                    analysis_id=row["id"],
                )
            else:
                words = sum(len(s["text"].split()) for s in row["transcript"] or [])
                sent = (
                    f"transcript ({plural(words, 'word')}) + {plural(len(stills), 'still')}"
                    if stills
                    else f"transcript only ({plural(words, 'word')})"
                )
                log(
                    conn,
                    "sent",
                    f"Section {row['section_index'] + 1} sent to {NAMES[row['ai']]}: {sent}",
                    run_id=row["run_id"],
                    analysis_id=row["id"],
                    data={"words": words, "stills": len(stills)},
                )
        tags = set()
        for tag_row in conn.execute(
            """SELECT DISTINCT jsonb_array_elements_text(r.draft->'tags') AS tag
               FROM revisions r JOIN techniques t
               ON t.id=r.technique_id AND t.revision=r.revision"""
        ):
            tags.add(tag_row["tag"])
        return {
            "id": row["id"],
            "kind": row["kind"],
            "ai": row["ai"],
            "payload": payload,
            "lease": lease,
            "startMs": row["start_ms"],
            "endMs": row["end_ms"],
            "instructor": row["instructor"],
            "focus": row["focus"],
            "mode": mode,
            "stills": stills,
            "transcript": row["transcript"],
            "tags": sorted(tags),
        }


@router.get("/jobs/{key}/audio")
def audio(key: UUID, request: Request, conn: Database, lease: Lease = NO_LEASE):
    holder(conn, key, lease)
    path = folder(request, key) / "audio.flac"
    if not path.is_file():
        raise HTTPException(404, "Audio missing")
    return FileResponse(path)


@router.get("/jobs/{key}/stills/{name}")
def still(
    key: UUID, name: str, request: Request, conn: Database, lease: Lease = NO_LEASE
):
    row = holder(conn, key, lease)
    if current_mode(conn, row, request) != "transcript-stills":
        raise HTTPException(403, "Stills are not allowed for this video")
    path = folder(request, key) / name
    if not STILL.match(name) or not path.is_file():
        raise HTTPException(404, "Still missing")
    return FileResponse(path)


class Beat(BaseModel):
    status: Literal["transcribing", "analyzing"]
    progress: int | None = Field(default=None, ge=0, le=100)


@router.post("/jobs/{key}/heartbeat")
def heartbeat(
    key: UUID, beat: Beat, request: Request, conn: Database, lease: Lease = NO_LEASE
):
    row = conn.execute("SELECT * FROM analyses WHERE id=%s", (key,)).fetchone()
    if row and row["runner"] == lease and row["status"] == "canceled":
        return {"mode": row["mode"], "canceled": True}
    row = holder(conn, key, lease)
    if row["kind"] in TEXT_KINDS:
        # Text-only jobs have no video; their privacy was checked when claimed.
        conn.execute("UPDATE analyses SET status=%s WHERE id=%s", (beat.status, key))
        return {"mode": "transcript-only", "canceled": False}
    mode = current_mode(conn, row, request)
    if mode is None:
        block(conn, key, MOVED)
        return {"mode": "local-only", "canceled": True}
    if mode == "local-only":
        block(conn, key, "This video is now set to local only.")
        return {"mode": mode, "canceled": True}
    conn.execute(
        "UPDATE analyses SET status=%s, progress=coalesce(%s, progress) WHERE id=%s",
        (beat.status, beat.progress, key),
    )
    return {"mode": mode, "canceled": False}


class Segment(BaseModel):
    startMs: int = Field(ge=0)
    endMs: int = Field(ge=0)
    text: str = Field(max_length=2000)


class Transcript(BaseModel):
    segments: list[Segment] = Field(max_length=50_000)  # enough for a 6-hour video


@router.post("/jobs/{key}/transcript")
def transcript(key: UUID, data: Transcript, conn: Database, lease: Lease = NO_LEASE):
    row = holder(conn, key, lease)
    from psycopg.types.json import Jsonb

    segments = [s.model_dump() for s in data.segments]
    if row["kind"] == "transcribe":
        from .requests import store_transcript

        store_transcript(conn, row, segments)
        return {"ok": True}
    conn.execute(
        "UPDATE analyses SET transcript=%s WHERE id=%s", (Jsonb(segments), key)
    )
    return {"ok": True}


class Failure(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


@router.post("/jobs/{key}/failure")
def failure(key: UUID, data: Failure, conn: Database, lease: Lease = NO_LEASE):
    row = holder(conn, key, lease)
    if row["kind"] == "section" and row["run_id"] is not None:
        # Sections of whole-video runs wait out the usage limit and get a second try.
        if limit_reached(row["ai"], data.reason):
            until = pause(conn, row["ai"])
            status, attempts = "waiting", row["attempts"]
            log(
                conn,
                "limit",
                f"{NAMES[row['ai']]} limit reached: waiting until {until}",
                run_id=row["run_id"],
                analysis_id=key,
                data={"until": until},
            )
        else:
            attempts = row["attempts"] + 1
            status = "waiting" if attempts < SECTION_ATTEMPTS else "failed"
            log_failure(conn, row, data.reason, status)
        conn.execute(
            """UPDATE analyses SET status=%s, attempts=%s, error=%s, runner=NULL,
               lease_until=NULL, finished_at=CASE WHEN %s='failed' THEN now() END WHERE id=%s""",
            (status, attempts, data.reason, status, key),
        )
        return {"ok": True}
    if row["chapter_start_ms"] is not None and limit_reached(row["ai"], data.reason):
        # Many chapters may be queued at once: they wait for the limit instead of all failing.
        pause(conn, row["ai"])
        conn.execute(
            """UPDATE analyses SET status='waiting', error=%s, runner=NULL, lease_until=NULL
               WHERE id=%s""",
            (data.reason, key),
        )
        return {"ok": True}
    if row["run_id"] is not None:
        log(
            conn,
            "failed",
            f"{base(row['name'])}: {data.reason}",
            run_id=row["run_id"],
            analysis_id=key,
        )
    conn.execute(
        """UPDATE analyses SET status='failed', error=%s, runner=NULL, lease_until=NULL
           WHERE id=%s""",
        (data.reason, key),
    )
    return {"ok": True}


def log_failure(conn, row, reason: str, status: str):
    """A section failure: retried once, then given up."""
    retry = status == "waiting"
    log(
        conn,
        "retrying" if retry else "failed",
        f"Section {row['section_index'] + 1} failed: {reason.rstrip('.')}. "
        + ("Trying once more." if retry else "Giving up on this section."),
        run_id=row["run_id"],
        analysis_id=row["id"],
    )


@router.post("/jobs/{key}/result")
def result(
    key: UUID, data: Annotated[Any, Body()], conn: Database, lease: Lease = NO_LEASE
):
    row = holder(conn, key, lease)
    if row["kind"] in TEXT_KINDS:
        from .combine import accept

        return accept(conn, row, data)
    from .analysis import accept_result

    return accept_result(conn, row, data)


@status_router.get("/runner-status")
def runner_status(conn: Database):
    row = conn.execute("SELECT seen_at FROM runner_seen").fetchone()
    return {"lastSeen": row["seen_at"] if row else None, "ais": ready(conn)}
