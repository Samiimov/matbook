"""A concise essay about an instructional, written by Codex from its transcripts, text only."""

import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from .ai import Ai
from .chart_suggest import (
    cancel_jobs,
    digest,
    gather,
    job_state,
    label_guides,
    label_parts,
    latest_run,
    preview_of,
    recheck,
    sources_of,
)
from .combine import finish
from .db import Database
from .instructionals import locked, touch, write

router = APIRouter(prefix="/api/instructionals")
MAX_CHARS = 240_000  # one call, so the text can be written as a whole


def size(parts) -> int:
    return sum(len(s["text"]) for p in parts for s in p["segments"])


@router.post("/{key}/essay/preview", dependencies=write)
def preview(key: UUID, request: Request, conn: Database):
    found = gather(conn, request.app.state.media_root, key, include_own=False)
    # Too much text shows as more calls than allowed.
    calls = -(-size(found[1]) // MAX_CHARS)
    shown = preview_of(found, calls, 1, [found[1]])
    for guide in shown["guides"]:
        if (guide["reason"] or "").startswith("you wrote it"):
            guide["reason"] = "you wrote it"  # there is no option to send it here
    return shown


class Confirmed(BaseModel, extra="forbid"):
    digest: str
    ai: Ai = "codex"


@router.post("/{key}/essay", status_code=202, dependencies=write)
def start(key: UUID, options: Confirmed, request: Request, conn: Database):
    locked(conn, key)
    if job_state(latest_run(conn, "essay", key))["active"]:
        raise HTTPException(409, "The essay is already being written.")
    payload = confirmed_payload(conn, request.app.state.media_root, key, options.digest)
    queue(conn, "essay", key, f"Essay: {payload['name']}", payload, options.ai)
    return {"calls": 1}


def confirmed_payload(conn, root, key: UUID, seen: str) -> dict:
    """The text to send, only if it is still exactly what the owner was shown."""
    instructional, parts, guides = gather(conn, root, key, include_own=False)
    if not size(parts):
        raise HTTPException(409, "No part has a transcript that may be sent.")
    if size(parts) > MAX_CHARS:
        raise HTTPException(409, "This is too much text. Remove some parts first.")
    if digest(instructional, [parts], guides) != seen:
        raise HTTPException(
            409, "What would be sent has changed. Close this and open it again."
        )
    return {
        "run": str(uuid4()),
        "includeOwn": False,
        "name": instructional["name"],
        "instructor": instructional["instructor"],
        "parts": label_parts([p for p in parts if p["segments"]])[0],
        "guides": label_guides(guides),
    }


def queue(conn, kind: str, key: UUID, name: str, payload: dict, ai: Ai) -> UUID:
    return conn.execute(
        """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,kind,status,payload,target_id,ai)
        VALUES ('',%s,0,0,'transcript-only',%s,'waiting',%s,%s,%s) RETURNING id""",
        (name, kind, Jsonb(payload), key, ai),
    ).fetchone()["id"]


@router.get("/{key}/essay")
def show(key: UUID, conn: Database):
    if not conn.execute("SELECT 1 FROM instructionals WHERE id=%s", (key,)).fetchone():
        raise HTTPException(404, "Unknown instructional")
    row = conn.execute(
        "SELECT * FROM instructional_essays WHERE instructional_id=%s", (key,)
    ).fetchone()
    return {
        "essay": {**row["current"], "canRestore": row["previous"] is not None}
        if row
        else None,
        "job": job_state(latest_run(conn, "essay", key)),
    }


@router.post("/{key}/essay/cancel", status_code=204, dependencies=write)
def cancel(key: UUID, conn: Database):
    cancel_jobs(conn, "essay", key)
    return Response(status_code=204)


class Edited(BaseModel, extra="forbid"):
    text: str = Field(max_length=20_000)


@router.put("/{key}/essay", dependencies=write)
def edit(key: UUID, data: Edited, conn: Database):
    locked(conn, key)
    row = conn.execute(
        "SELECT current FROM instructional_essays WHERE instructional_id=%s", (key,)
    ).fetchone()
    if not row:
        raise HTTPException(409, "There is no essay to edit yet.")
    texts = [t.strip() for t in re.split(r"\n\s*\n", data.text) if t.strip()]
    if not texts:
        raise HTTPException(422, "Write something first.")
    # A paragraph the owner left alone keeps its sources.
    known = {p["text"]: p["evidence"] for p in row["current"]["paragraphs"]}
    current = {
        **row["current"],
        "paragraphs": [{"text": t, "evidence": known.get(t, [])} for t in texts],
        "edited": True,
    }
    conn.execute(
        "UPDATE instructional_essays SET current=%s WHERE instructional_id=%s",
        (Jsonb(current), key),
    )
    touch(conn, key)
    return show(key, conn)


@router.post("/{key}/essay/restore", dependencies=write)
def restore(key: UUID, conn: Database):
    locked(conn, key)
    if not conn.execute(
        """UPDATE instructional_essays SET current=previous, previous=current
        WHERE instructional_id=%s AND previous IS NOT NULL""",
        (key,),
    ).rowcount:
        raise HTTPException(409, "There is no earlier version.")
    touch(conn, key)
    return show(key, conn)


def claim_payload(conn, root, row) -> dict | None:
    checked = recheck(conn, root, row)
    if not checked:
        return None
    payload = {**row["payload"], "parts": checked[0], "guides": checked[1]}
    conn.execute(
        "UPDATE analyses SET payload=%s WHERE id=%s", (Jsonb(payload), row["id"])
    )
    return payload


class AIParagraph(BaseModel, extra="forbid"):
    text: str = Field(max_length=4000)
    evidence: list[str]


class AIEssay(BaseModel, extra="forbid"):
    paragraphs: list[AIParagraph] = Field(max_length=20)


def rejection(error: ValidationError) -> str:
    first = error.errors()[0]
    where = ".".join(str(p) for p in first["loc"]) or "result"
    return f"AI output rejected: {where}: {first['msg']}"[:300]


def traced(paragraphs, payload) -> tuple[list[dict], int]:
    """The paragraphs that name a real source, and how many did not."""
    sources = sources_of(payload)
    kept, dropped = [], 0
    for paragraph in paragraphs:
        text = " ".join(paragraph.text.replace("\0", "").split())
        evidence = [
            sources[e] for e in dict.fromkeys(paragraph.evidence) if e in sources
        ]
        if text and evidence:
            kept.append({"text": text, "evidence": evidence[:8]})
        elif text:
            dropped += 1
    return kept, dropped


def dropped_note(dropped: int) -> str | None:
    if not dropped:
        return None
    return f"Left out: {dropped} paragraph(s) that could not be traced."


def accept_essay(conn, row, data):
    def refuse(reason, status="failed"):
        finish(conn, row["id"], status, reason[:300])
        return {"ok": False}

    try:
        answer = AIEssay.model_validate(data)
    except ValidationError as error:
        return refuse(rejection(error))
    key = row["target_id"]
    if not conn.execute(
        "SELECT 1 FROM instructionals WHERE id=%s FOR UPDATE", (key,)
    ).fetchone():
        return refuse("The instructional was deleted.", "canceled")
    kept, dropped = traced(answer.paragraphs, row["payload"])
    if not kept:
        return refuse("AI output rejected: nothing could be traced to the transcript")
    essay = {
        "paragraphs": kept,
        "edited": False,
        "ai": row["ai"],
        "parts": len({p["partId"] for p in row["payload"]["parts"]}),
        "writtenAt": datetime.now(UTC).isoformat(),
    }
    conn.execute(
        """INSERT INTO instructional_essays(instructional_id,current) VALUES (%s,%s)
        ON CONFLICT (instructional_id) DO UPDATE
        SET previous=instructional_essays.current, current=excluded.current""",
        (key, Jsonb(essay)),
    )
    touch(conn, key)
    finish(conn, row["id"], "done", dropped_note(dropped))
    return {"ok": True}
