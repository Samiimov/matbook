"""Readable chapter titles, proposed by an AI for titles that text recognition got wrong."""

import base64

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from .ai import Ai
from .analysis import ACTIVE
from .chart_suggest import clean, transcript_of, video_reason
from .combine import finish
from .db import Database
from .indexing import VideoId
from .instructionals import Millis, write
from .privacy import Mode, effective_mode, stricter

router = APIRouter(prefix="/api/chapter-titles")
MAX_SPOKEN = 1500  # characters of transcript per chapter
MAX_PICTURES = 40
MAX_VIDEOS = 50


def recognized(index) -> list[dict]:
    """Chapters whose title still is what text recognition read, with their end."""
    read = {
        c["startMs"]: c["title"] for c in index["candidates"] if c["origin"] == "Card"
    }
    chapters = index["chapters"]
    ends = [c["startMs"] for c in chapters[1:]] + [index["duration_ms"]]
    return [
        {**c, "endMs": end}
        for c, end in zip(chapters, ends, strict=True)
        if c["origin"] == "Card" or read.get(c["startMs"]) == c["title"]
    ]


def index_of(conn, key: str):
    return conn.execute(
        "SELECT * FROM chapter_indexes WHERE video_id=%s AND revision>0 FOR UPDATE",
        (key,),
    ).fetchone()


def busy(conn, key: str) -> bool:
    return bool(
        conn.execute(
            """SELECT 1 FROM analyses WHERE kind='titles' AND payload->>'videoId'=%s
            AND status = ANY(%s)""",
            (key, list(ACTIVE)),
        ).fetchone()
    )


class Videos(BaseModel, extra="forbid"):
    ids: list[VideoId] = Field(min_length=1, max_length=MAX_VIDEOS)


@router.post("/preview", dependencies=write)
def preview(data: Videos, request: Request, conn: Database):
    root, found = request.app.state.media_root, []
    for key in dict.fromkeys(data.ids):
        index = index_of(conn, key)
        if not index:
            continue
        reason = video_reason(conn, root, key, index["name"])
        chapters = recognized(index)
        if not reason and not chapters:
            reason = "no titles from text recognition"
        elif not reason and busy(conn, key):
            reason = "already in progress"
        found.append(
            {
                "id": key,
                "name": index["name"],
                "chapters": len(chapters),
                "mode": effective_mode(conn, index["name"])[0],
                "reason": reason,
            }
        )
    return found


class Chosen(BaseModel, extra="forbid"):
    id: VideoId
    mode: Mode  # what the dialog showed; never loosened


class Start(BaseModel, extra="forbid"):
    videos: list[Chosen] = Field(min_length=1, max_length=MAX_VIDEOS)
    ai: Ai = "codex"


@router.post("", status_code=202, dependencies=write)
def start(data: Start, request: Request, conn: Database):
    root, queued = request.app.state.media_root, 0
    for video in data.videos:
        index = index_of(conn, video.id)
        if (
            not index
            or video_reason(conn, root, video.id, index["name"])
            or not recognized(index)
            or busy(conn, video.id)
        ):
            continue
        payload = {"videoId": video.id, "name": index["name"], "mode": video.mode}
        conn.execute(
            """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,kind,status,payload,ai)
            VALUES ('',%s,0,0,%s,'titles','waiting',%s,%s)""",
            (f"Titles: {index['name']}", video.mode, Jsonb(payload), data.ai),
        )
        queued += 1
    if not queued:
        raise HTTPException(409, "Nothing to clean. Open this again to see why.")
    return {"queued": queued}


def material(conn, index, pictures: bool) -> list[dict]:
    chapters = []
    for number, chapter in enumerate(recognized(index), 1):
        place = {
            "video_id": index["video_id"],
            "start_ms": chapter["startMs"],
            "end_ms": chapter["endMs"],
        }
        spoken = " ".join(s["text"] for s in transcript_of(conn, place))
        techniques = conn.execute(
            """SELECT DISTINCT r.draft->>'name' AS name FROM analyses a
            JOIN techniques t ON t.id = ANY(a.drafts)
            JOIN revisions r ON r.technique_id=t.id AND r.revision=t.revision
            WHERE a.video_id=%s AND a.kind='section' AND a.start_ms>=%s AND a.end_ms<=%s
            ORDER BY 1 LIMIT 10""",
            (place["video_id"], place["start_ms"], place["end_ms"]),
        ).fetchall()
        picture = None
        if pictures and number <= MAX_PICTURES:
            row = conn.execute(
                "SELECT jpeg FROM chapter_images WHERE video_id=%s AND start_ms=%s",
                (place["video_id"], place["start_ms"]),
            ).fetchone()
            picture = row and base64.b64encode(row["jpeg"]).decode()
        chapters.append(
            {
                "label": f"C{number}",
                "startMs": chapter["startMs"],
                "read": chapter["title"],
                "spoken": spoken[:MAX_SPOKEN],
                "techniques": [t["name"] for t in techniques],
                "picture": picture,
            }
        )
    return chapters


def claim_payload(conn, root, row) -> dict | None:
    """The material is collected only now, so it always follows the current settings."""
    payload = row["payload"]
    index = index_of(conn, payload["videoId"])
    if not index or video_reason(conn, root, payload["videoId"], index["name"]):
        return None
    mode = stricter(payload["mode"], effective_mode(conn, index["name"])[0])
    chapters = material(conn, index, mode == "transcript-stills")
    if not chapters:
        return None
    payload = {**payload, "chapters": chapters}
    # Pictures go to the runner but are not stored a second time.
    kept = [{k: c[k] for k in ("label", "startMs", "read")} for c in chapters]
    conn.execute(
        "UPDATE analyses SET payload=%s WHERE id=%s",
        (Jsonb({**payload, "chapters": kept}), row["id"]),
    )
    return payload


class AITitle(BaseModel, extra="forbid"):
    chapter: str
    title: str


class AITitles(BaseModel, extra="forbid"):
    titles: list[AITitle] = Field(max_length=500)


def accept_titles(conn, row, data):
    try:
        answer = AITitles.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "result"
        finish(
            conn,
            row["id"],
            "failed",
            f"AI output rejected: {where}: {first['msg']}"[:300],
        )
        return {"ok": False}
    chapters = {c["label"]: c for c in row["payload"]["chapters"]}
    found = {}
    for item in answer.titles:
        chapter, title = chapters.get(item.chapter), clean(item.title)
        if chapter and title and title != chapter["read"]:
            found[chapter["startMs"]] = {
                "startMs": chapter["startMs"],
                "old": chapter["read"],
                "new": title,
            }
    if index_of(conn, row["payload"]["videoId"]) and found:
        conn.execute(
            """INSERT INTO title_proposals VALUES (%s,%s,%s) ON CONFLICT (video_id)
            DO UPDATE SET proposals=excluded.proposals, ai=excluded.ai""",
            (
                row["payload"]["videoId"],
                Jsonb([found[at] for at in sorted(found)]),
                row["ai"],
            ),
        )
    finish(conn, row["id"], "done", None if found else "No better titles found.")
    return {"ok": True}


@router.get("")
def show(conn: Database):
    jobs = conn.execute(
        """SELECT DISTINCT ON (payload->>'videoId') payload->>'videoId' AS "videoId",
        status = ANY(%s) AS active, error, ai FROM analyses WHERE kind='titles'
        ORDER BY payload->>'videoId', created_at DESC""",
        (list(ACTIVE),),
    ).fetchall()
    proposals = []
    for row in conn.execute(
        """SELECT p.*, c.chapters FROM title_proposals p
        JOIN chapter_indexes c USING (video_id)"""
    ).fetchall():
        now = {c["startMs"]: c["title"] for c in row["chapters"]}
        open_ = [p for p in row["proposals"] if now.get(p["startMs"]) == p["old"]]
        if open_:
            proposals.append(
                {"videoId": row["video_id"], "ai": row["ai"], "titles": open_}
            )
    return {"jobs": jobs, "proposals": proposals}


class Picked(BaseModel, extra="forbid"):
    starts: list[Millis] = Field(min_length=1)


@router.post("/{key}/apply", dependencies=write)
def apply(key: VideoId, data: Picked, conn: Database):
    index = index_of(conn, key)
    row = conn.execute(
        "SELECT * FROM title_proposals WHERE video_id=%s", (key,)
    ).fetchone()
    if not index or not row:
        raise HTTPException(409, "These titles are gone. Refresh Chapters.")
    chosen = {p["startMs"]: p for p in row["proposals"] if p["startMs"] in data.starts}
    chapters, changed = [], 0
    for chapter in index["chapters"]:
        proposal = chosen.get(chapter["startMs"])
        # A title the owner changed in the meantime wins.
        if proposal and chapter["title"] == proposal["old"]:
            chapter = {**chapter, "title": proposal["new"], "origin": "Cleaned"}
            conn.execute(
                """UPDATE instructional_parts SET title=%s
                WHERE video_id=%s AND start_ms=%s AND title=%s""",
                (proposal["new"], key, proposal["startMs"], proposal["old"]),
            )
            changed += 1
        chapters.append(chapter)
    if changed:
        conn.execute(
            """UPDATE chapter_indexes SET chapters=%s, edited=true, revision=revision+1
            WHERE video_id=%s""",
            (Jsonb(chapters), key),
        )
    conn.execute("DELETE FROM title_proposals WHERE video_id=%s", (key,))
    return {"changed": changed}


@router.delete("/{key}", status_code=204, dependencies=write)
def dismiss(key: VideoId, conn: Database):
    conn.execute("DELETE FROM title_proposals WHERE video_id=%s", (key,))
    return Response(status_code=204)
