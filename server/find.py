"""Help with a problem, from the whole library: quick local matches, or an answer by an AI."""

import hashlib
import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from .ai import Ai
from .analysis import ACTIVE
from .chart_suggest import clean, transcript_of, video_reason
from .combine import finish
from .combine_guides import exclusion
from .db import Database
from .essay import AIParagraph, dropped_note, rejection, traced
from .grouping import CURRENT_VERSIONS
from .instructionals import write

router = APIRouter(prefix="/api/find")
MAX_CHARS = 240_000  # transcript in one call
MAX_WAITING = 5
MAX_PICKED = 8
WHOLE = 10**12  # later than any moment in a video


def videos(conn) -> list[dict]:
    """Every video with a transcript, under the newest name it was analyzed as."""
    return conn.execute(
        """SELECT video_id, name FROM (
            SELECT DISTINCT ON (video_id) video_id, name FROM (
                SELECT video_id, name, created_at FROM analyses
                WHERE kind='section' AND transcript IS NOT NULL
                UNION ALL SELECT video_id, name, created_at FROM transcripts) a
            ORDER BY video_id, created_at DESC) v ORDER BY name, video_id"""
    ).fetchall()


def spoken(conn, video_id: str) -> list[dict]:
    return transcript_of(conn, {"video_id": video_id, "start_ms": 0, "end_ms": WHOLE})


def chapters_of(conn, video_id: str) -> list[dict]:
    row = conn.execute(
        "SELECT chapters FROM chapter_indexes WHERE video_id=%s AND revision>0",
        (video_id,),
    ).fetchone()
    return (
        [{"startMs": c["startMs"], "title": c["title"]} for c in row["chapters"]]
        if row
        else []
    )


@router.get("/quick")
def quick(conn: Database, q: str = ""):
    """Moments whose chapter title or words contain everything typed. Stays on this computer."""
    words = [w for w in q.casefold().split() if not w.startswith("#")]
    if len("".join(words)) < 3:
        return []
    titles = conn.execute(
        """SELECT i.video_id, i.name, c->>'title' AS text, (c->>'startMs')::bigint AS at
        FROM chapter_indexes i, jsonb_array_elements(i.chapters) c
        WHERE NOT EXISTS (SELECT 1 FROM unnest(%s::text[]) w
            WHERE strpos(lower(c->>'title'), w) = 0) ORDER BY i.name, at LIMIT 8""",
        (words,),
    ).fetchall()
    said = conn.execute(
        """SELECT DISTINCT ON (video_id, at) video_id, name, text, at FROM (
            SELECT a.video_id, a.name, s->>'text' AS text, (s->>'startMs')::bigint AS at
            FROM analyses a, jsonb_array_elements(a.transcript) s
            WHERE a.kind='section' AND a.transcript IS NOT NULL
            UNION ALL SELECT t.video_id, t.name, s->>'text', (s->>'startMs')::bigint
            FROM transcripts t, jsonb_array_elements(t.segments) s) x
        WHERE NOT EXISTS (SELECT 1 FROM unnest(%s::text[]) w
            WHERE strpos(lower(x.text), w) = 0) ORDER BY video_id, at LIMIT 8""",
        (words,),
    ).fetchall()
    return [
        {
            "kind": kind,
            "text": " ".join(row["text"].split())[:200],
            "videoId": row["video_id"],
            "name": row["name"],
            "startMs": row["at"],
        }
        for kind, rows in (("chapter", titles), ("said", said))
        for row in rows
    ]


def library(conn, root):
    """What may be sent now: videos with their transcripts, and techniques."""
    found = []
    for video in videos(conn):
        reason = video_reason(conn, root, video["video_id"], video["name"])
        segments = [] if reason else spoken(conn, video["video_id"])
        if not reason and not segments:
            continue
        found.append({**video, "reason": reason, "segments": segments})
    techniques = [
        {**row, "reason": exclusion(conn, row, include_own=False)}
        for row in conn.execute(CURRENT_VERSIONS + " ORDER BY t.id").fetchall()
    ]
    return found, techniques


def size(found) -> int:
    return sum(len(s["text"]) for v in found for s in v["segments"])


def digest(found, techniques) -> str:
    content = [
        [[v["video_id"], v["segments"]] for v in found if not v["reason"]],
        [[str(t["id"]), t["revision"]] for t in techniques if not t["reason"]],
    ]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()


@router.post("/preview", dependencies=write)
def preview(request: Request, conn: Database):
    found, techniques = library(conn, request.app.state.media_root)
    total = size(found)
    return {
        "calls": 0 if not total else 1 if total <= MAX_CHARS else 2,
        "maxCalls": 2,
        "words": sum(len(s["text"].split()) for v in found for s in v["segments"]),
        "parts": [
            {
                "id": v["video_id"],
                "title": v["name"].split("/")[-1],
                "name": v["name"],
                "reason": v["reason"],
            }
            for v in found
        ],
        "guides": [
            {
                "id": t["id"],
                "name": t["draft"]["name"],
                "reason": "you wrote it"
                if t["reason"] and t["origin"] == "owner"
                else t["reason"],
            }
            for t in techniques
        ],
        "digest": digest(found, techniques),
    }


class Asked(BaseModel, extra="forbid"):
    problem: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    digest: str
    ai: Ai = "codex"


def queue(conn, kind: str, payload: dict, ai: Ai) -> UUID:
    problem = payload["problem"]
    short = problem if len(problem) <= 80 else problem[:79] + "…"
    return conn.execute(
        """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,kind,status,payload,ai)
        VALUES ('',%s,0,0,'transcript-only',%s,'waiting',%s,%s) RETURNING id""",
        (f"Find help: {short}", kind, Jsonb(payload), ai),
    ).fetchone()["id"]


@router.post("", status_code=202, dependencies=write)
def ask(data: Asked, request: Request, conn: Database):
    conn.execute("SELECT pg_advisory_xact_lock(782043)")  # so the limit below holds
    waiting = conn.execute(
        """SELECT count(*) AS n FROM library_searches s JOIN analyses a ON a.id=s.job_id
        WHERE a.status = ANY(%s)""",
        (list(ACTIVE),),
    ).fetchone()["n"]
    if waiting >= MAX_WAITING:
        raise HTTPException(409, "Wait for the earlier searches to finish first.")
    found, techniques = library(conn, request.app.state.media_root)
    if not size(found):
        raise HTTPException(409, "No video has a transcript that may be sent.")
    if digest(found, techniques) != data.digest:
        raise HTTPException(
            409, "What would be sent has changed. Close this and open it again."
        )
    search = uuid4()
    payload = {
        "searchId": str(search),
        "problem": data.problem,
        # Exactly what was confirmed; anything added later is not sent.
        "videoIds": [v["video_id"] for v in found if not v["reason"]],
        "techniqueIds": [str(t["id"]) for t in techniques if not t["reason"]],
    }
    kind = "search" if size(found) <= MAX_CHARS else "pick"
    conn.execute(
        "INSERT INTO library_searches(id,problem) VALUES (%s,%s)",
        (search, data.problem),
    )
    job = queue(conn, kind, payload, data.ai)
    conn.execute("UPDATE library_searches SET job_id=%s WHERE id=%s", (job, search))
    return {"id": search}


@router.get("")
def listing(conn: Database):
    names = {
        str(t["id"]): t["draft"] for t in conn.execute(CURRENT_VERSIONS).fetchall()
    }
    found = []
    for row in conn.execute(
        """SELECT s.*, a.status, a.error, a.ai FROM library_searches s
        LEFT JOIN analyses a ON a.id=s.job_id ORDER BY s.created_at DESC LIMIT 50"""
    ).fetchall():
        answer = row["answer"] or {}
        if row["answer"]:
            status = "done"
        elif row["status"] in ACTIVE:
            status = "active"
        else:
            status = "canceled" if row["status"] == "canceled" else "failed"
        found.append(
            {
                "id": row["id"],
                "problem": row["problem"],
                "askedAt": row["created_at"],
                "status": status,
                "error": row["error"],
                "ai": row["ai"],
                "answered": answer.get("answered"),
                "meaning": answer.get("meaning", ""),
                "other": answer.get("other", ""),
                "paragraphs": answer.get("paragraphs", []),
                "techniques": [
                    {
                        **t,
                        "name": names[t["id"]]["name"],
                        "position": names[t["id"]]["position"],
                    }
                    for t in answer.get("techniques", [])
                    if t["id"] in names  # deleted ones simply disappear
                ],
            }
        )
    return found


@router.delete("/{key}", status_code=204, dependencies=write)
def remove(key: UUID, conn: Database):
    row = conn.execute(
        "DELETE FROM library_searches WHERE id=%s RETURNING job_id", (key,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Unknown search")
    conn.execute(
        """UPDATE analyses SET status='canceled', lease_until=NULL
        WHERE id=%s AND status = ANY(%s)""",
        (row["job_id"], list(ACTIVE)),
    )
    return Response(status_code=204)


def techniques_in(conn, video_id: str) -> list[str]:
    return [
        r["name"]
        for r in conn.execute(
            """SELECT DISTINCT r.draft->>'name' AS name FROM techniques t
            JOIN revisions r ON r.technique_id=t.id AND r.revision=t.revision
            WHERE t.id IN (SELECT unnest(drafts) FROM analyses WHERE video_id=%s
                UNION SELECT unnest(drafts) FROM video_runs WHERE video_id=%s) ORDER BY 1""",
            (video_id, video_id),
        )
    ]


def claim_payload(conn, root, row) -> dict | None:
    """Collected now, limited to what was confirmed and is still allowed."""
    payload = row["payload"]
    if not conn.execute(
        "SELECT 1 FROM library_searches WHERE id=%s", (payload["searchId"],)
    ).fetchone():
        return None
    found, techniques = library(conn, root)
    picked = payload.get("picked", payload["videoIds"])
    allowed = {
        v["video_id"]: v
        for v in found
        if not v["reason"] and v["video_id"] in payload["videoIds"]
    }
    found = [allowed[key] for key in picked if key in allowed]
    if not found:
        return None
    if row["kind"] == "pick":
        catalog = [
            {
                "label": f"V{i}",
                "videoId": v["video_id"],
                "chapters": [c["title"] for c in chapters_of(conn, v["video_id"])],
                "techniques": techniques_in(conn, v["video_id"]),
            }
            for i, v in enumerate(found, 1)
        ]
        payload = {**payload, "videos": catalog}
        stored = payload
    else:
        parts, number, room = [], 0, MAX_CHARS
        for i, v in enumerate(found, 1):
            segments = []
            for s in v["segments"]:
                room -= len(s["text"])
                if room < 0:
                    break
                number += 1
                segments.append({"label": f"S{number}", **s})
            if segments:
                parts.append(
                    {
                        "label": f"V{i}",
                        "videoId": v["video_id"],
                        "name": v["name"],
                        "chapters": chapters_of(conn, v["video_id"]),
                        "segments": segments,
                    }
                )
        guides = [
            {
                "label": f"G{i}",
                "techniqueId": str(t["id"]),
                "name": t["draft"]["name"],
                "position": t["draft"]["position"],
                "role": t["draft"]["role"],
                "cues": [s["cue"] for s in t["draft"]["steps"]][:30],
            }
            for i, t in enumerate(
                (
                    t
                    for t in techniques
                    if not t["reason"] and str(t["id"]) in payload["techniqueIds"]
                ),
                1,
            )
        ]
        payload = {**payload, "parts": parts, "guides": guides}
        # Keep what the labels stand for, not another copy of every transcript.
        slim = [
            {
                **p,
                "segments": [
                    {k: s[k] for k in ("label", "startMs", "endMs")}
                    for s in p["segments"]
                ],
            }
            for p in parts
        ]
        stored = {**payload, "parts": slim}
    conn.execute(
        "UPDATE analyses SET payload=%s WHERE id=%s", (Jsonb(stored), row["id"])
    )
    return payload


class AIPick(BaseModel, extra="forbid"):
    videos: list[str] = Field(max_length=200)


class AITechnique(BaseModel, extra="forbid"):
    guide: str
    reason: str


class AIHelp(BaseModel, extra="forbid"):
    meaning: str
    other: str
    answered: bool
    paragraphs: list[AIParagraph] = Field(max_length=10)
    techniques: list[AITechnique] = Field(max_length=30)


NOTHING = {
    "answered": False,
    "meaning": "",
    "other": "",
    "paragraphs": [],
    "techniques": [],
}


def save(conn, row, answer: dict, note: str | None = None):
    if not conn.execute(
        "UPDATE library_searches SET answer=%s WHERE id=%s",
        (Jsonb(answer), row["payload"]["searchId"]),
    ).rowcount:
        finish(conn, row["id"], "canceled", "The search was deleted.")
        return {"ok": False}
    finish(conn, row["id"], "done", note)
    return {"ok": True}


def accept_pick(conn, row, data):
    try:
        answer = AIPick.model_validate(data)
    except ValidationError as error:
        finish(conn, row["id"], "failed", rejection(error))
        return {"ok": False}
    known = {v["label"]: v["videoId"] for v in row["payload"]["videos"]}
    picked = [known[v] for v in dict.fromkeys(answer.videos) if v in known]
    if not picked:
        return save(conn, row, NOTHING)
    base = {
        k: row["payload"][k]
        for k in ("searchId", "problem", "videoIds", "techniqueIds")
    }
    job = queue(conn, "search", {**base, "picked": picked[:MAX_PICKED]}, row["ai"])
    if not conn.execute(
        "UPDATE library_searches SET job_id=%s WHERE id=%s", (job, base["searchId"])
    ).rowcount:
        finish(conn, job, "canceled", "The search was deleted.")
    finish(conn, row["id"], "done")
    return {"ok": True}


def accept_search(conn, row, data):
    try:
        answer = AIHelp.model_validate(data)
    except ValidationError as error:
        finish(conn, row["id"], "failed", rejection(error))
        return {"ok": False}
    kept, dropped = traced(answer.paragraphs, row["payload"])
    guides = {g["label"]: g["techniqueId"] for g in row["payload"]["guides"]}
    techniques = {}
    for item in answer.techniques:
        if item.guide in guides:
            techniques.setdefault(
                guides[item.guide], " ".join(item.reason.split())[:300]
            )
    if answer.answered and not kept and not techniques:
        reason = "AI output rejected: the answer could not be traced to the library"
        finish(conn, row["id"], "failed", reason)
        return {"ok": False}
    return save(
        conn,
        row,
        {
            "answered": answer.answered,
            "meaning": clean(answer.meaning),
            "other": clean(answer.other),
            "paragraphs": kept,
            "techniques": [
                {"id": key, "reason": reason}
                for key, reason in list(techniques.items())[:6]
            ],
        },
        dropped_note(dropped),
    )


def accept(conn, row, data):
    return (accept_pick if row["kind"] == "pick" else accept_search)(conn, row, data)
