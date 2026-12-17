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

from .db import Database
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


def seen(conn):
    conn.execute(
        """INSERT INTO runner_seen VALUES (true, now())
           ON CONFLICT (singleton) DO UPDATE SET seen_at = now()"""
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
    conn.execute(
        """UPDATE analyses SET status='blocked', runner=NULL, lease_until=NULL, error=%s
           WHERE id=%s""",
        (reason, key),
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


@router.post("/claim")
def claim(data: Claim, request: Request, conn: Database):
    seen(conn)
    while True:
        row = conn.execute(
            """SELECT * FROM analyses
               WHERE status='waiting' OR (status = ANY(%s) AND lease_until < now())
               ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED""",
            (list(WORKING),),
        ).fetchone()
        if not row:
            return Response(status_code=204)
        mode = current_mode(conn, row, request)
        if mode is None:
            block(conn, row["id"], MOVED)
            continue
        if mode == "local-only":
            block(conn, row["id"], "This video is now set to local only.")
            continue
        lease = str(uuid4())
        conn.execute(
            f"""UPDATE analyses SET status='transcribing', runner=%s,
                lease_until = now() + {LEASE} WHERE id=%s""",
            (lease, row["id"]),
        )
        stills = []
        if mode == "transcript-stills":
            names = sorted(
                (p.name for p in folder(request, row["id"]).glob("still-*.jpg")),
                key=lambda n: int(n[6:-4]),
            )
            stills = [{"name": n, "ms": int(n[6:-4])} for n in names]
        tags = set()
        for tag_row in conn.execute(
            """SELECT DISTINCT jsonb_array_elements_text(r.draft->'tags') AS tag
               FROM revisions r JOIN techniques t
               ON t.id=r.technique_id AND t.revision=r.revision"""
        ):
            tags.add(tag_row["tag"])
        return {
            "id": row["id"],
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


@router.post("/jobs/{key}/heartbeat")
def heartbeat(
    key: UUID, beat: Beat, request: Request, conn: Database, lease: Lease = NO_LEASE
):
    row = conn.execute("SELECT * FROM analyses WHERE id=%s", (key,)).fetchone()
    if row and row["runner"] == lease and row["status"] == "canceled":
        return {"mode": row["mode"], "canceled": True}
    row = holder(conn, key, lease)
    mode = current_mode(conn, row, request)
    if mode is None:
        block(conn, key, MOVED)
        return {"mode": "local-only", "canceled": True}
    if mode == "local-only":
        block(conn, key, "This video is now set to local only.")
        return {"mode": mode, "canceled": True}
    conn.execute("UPDATE analyses SET status=%s WHERE id=%s", (beat.status, key))
    return {"mode": mode, "canceled": False}


class Segment(BaseModel):
    startMs: int = Field(ge=0)
    endMs: int = Field(ge=0)
    text: str = Field(max_length=2000)


class Transcript(BaseModel):
    segments: list[Segment] = Field(max_length=5000)


@router.post("/jobs/{key}/transcript")
def transcript(key: UUID, data: Transcript, conn: Database, lease: Lease = NO_LEASE):
    holder(conn, key, lease)
    from psycopg.types.json import Jsonb

    conn.execute(
        "UPDATE analyses SET transcript=%s WHERE id=%s",
        (Jsonb([s.model_dump() for s in data.segments]), key),
    )
    return {"ok": True}


class Failure(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


@router.post("/jobs/{key}/failure")
def failure(key: UUID, data: Failure, conn: Database, lease: Lease = NO_LEASE):
    holder(conn, key, lease)
    conn.execute(
        """UPDATE analyses SET status='failed', error=%s, runner=NULL, lease_until=NULL
           WHERE id=%s""",
        (data.reason, key),
    )
    return {"ok": True}


@router.post("/jobs/{key}/result")
def result(
    key: UUID, data: Annotated[Any, Body()], conn: Database, lease: Lease = NO_LEASE
):
    row = holder(conn, key, lease)
    from .analysis import accept_result

    return accept_result(conn, row, data)


@status_router.get("/runner-status")
def runner_status(conn: Database):
    row = conn.execute("SELECT seen_at FROM runner_seen").fetchone()
    return {"lastSeen": row["seen_at"] if row else None}
