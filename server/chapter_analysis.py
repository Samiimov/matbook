"""Plan and enqueue independent manual sections from accepted chapter boundaries."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import analysis, media
from .ai import Ai
from .db import Database
from .editing import same_origin
from .indexing import VideoId
from .privacy import Mode, effective_mode, stricter

router = APIRouter(prefix="/api/chapter-analyses")
write = [Depends(same_origin)]


class Selection(BaseModel, extra="forbid"):
    videoId: VideoId
    revision: int = Field(ge=1)
    starts: list[Annotated[int, Field(ge=0, strict=True)]] = Field(min_length=1)
    mode: Mode
    again: bool = False
    instructor: str = Field(default="", max_length=200)
    focus: str = Field(default="", max_length=1000)
    ai: Ai = "codex"


class Confirmation(Selection):
    approved: list[tuple[int, int]] = Field(min_length=1)


def plan(data, root, conn):
    # Serialize confirmation with chapter edits, rescans and other submissions.
    index = conn.execute(
        """SELECT name, chapters, duration_ms FROM chapter_indexes
        WHERE video_id=%s AND revision=%s FOR UPDATE""",
        (data.videoId, data.revision),
    ).fetchone()
    if not index or not media.original(root, index["name"], data.videoId):
        raise HTTPException(409, "Source or chapter list changed. Refresh Chapters.")
    current, _ = effective_mode(conn, index["name"])
    mode = stricter(data.mode, current)
    if mode == "local-only":
        raise HTTPException(409, "This video is set to local only.")
    chapters = index["chapters"]
    selected = set(data.starts)
    titles = {}
    parts = []
    for i, chapter in enumerate(chapters):
        start = chapter["startMs"]
        if start not in selected:
            continue
        end = (
            chapters[i + 1]["startMs"]
            if i + 1 < len(chapters)
            else index["duration_ms"]
        )
        length = end - start
        if length < analysis.MIN_MS:
            raise HTTPException(422, "Choose chapters of at least 10 seconds.")
        # Equal slices avoid a sub-10-second tail; never borrow from the next chapter.
        count = -(-length // analysis.MAX_MS)
        titles[start] = chapter["title"]
        for n in range(count):
            parts.append(
                (
                    start,
                    end,
                    start + length * n // count,
                    start + length * (n + 1) // count,
                )
            )
    if len(titles) != len(selected):
        raise HTTPException(409, "Chapter not found. Refresh Chapters.")
    existing = conn.execute(
        """SELECT chapter_start_ms, chapter_end_ms, start_ms, end_ms, status
        FROM analyses WHERE video_id=%s AND chapter_start_ms=ANY(%s) ORDER BY created_at""",
        (data.videoId, sorted(selected)),
    ).fetchall()
    latest = {}
    for row in existing:
        part = (
            row["chapter_start_ms"],
            row["chapter_end_ms"],
            row["start_ms"],
            row["end_ms"],
        )
        latest[part] = row["status"]
    for part in parts:
        if latest.get(part) in analysis.ACTIVE:
            raise HTTPException(
                409, "Analysis is already in progress. Refresh Chapters."
            )
    if not data.again:
        parts = [p for p in parts if latest.get(p) != "done"]
        if not parts:
            raise HTTPException(
                409, "Already analyzed. Refresh Chapters to analyze again."
            )
    summary = {
        "mode": mode,
        "ranges": [
            {
                "title": titles[start],
                "startMs": a,
                "endMs": b,
                "split": (a, b) != (start, end),
            }
            for start, end, a, b in parts
        ],
        "calls": len(parts),
        "durationMs": sum(b - a for _, _, a, b in parts),
        "stills": sum(len(analysis.still_times(a, b)) for _, _, a, b in parts)
        if mode == "transcript-stills"
        else 0,
    }
    return index["name"], summary, parts


@router.post("/preview", dependencies=write)
def preview(data: Selection, request: Request, conn: Database):
    return plan(data, request.app.state.media_root, conn)[1]


def queue_sections(conn, data: Selection, name: str, mode: Mode, parts):
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO analyses(video_id,name,instructor,focus,mode,ai,
            chapter_start_ms,chapter_end_ms,start_ms,end_ms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            [
                (
                    data.videoId,
                    name,
                    data.instructor.strip(),
                    data.focus.strip(),
                    mode,
                    data.ai,
                    *part,
                )
                for part in parts
            ],
        )


@router.post("", dependencies=write, status_code=202)
def enqueue(data: Confirmation, request: Request, conn: Database):
    name, summary, parts = plan(data, request.app.state.media_root, conn)
    if data.approved != [(a, b) for _, _, a, b in parts]:
        raise HTTPException(
            409, "Analysis status changed. Review the selected sections again."
        )
    queue_sections(conn, data, name, summary["mode"], parts)
    return summary


@router.get("")
def history(conn: Database):
    rows = conn.execute("""SELECT video_id,chapter_start_ms,chapter_end_ms,start_ms,end_ms,status,drafts
        FROM analyses WHERE chapter_start_ms IS NOT NULL ORDER BY created_at""").fetchall()
    ids = [draft for row in rows for draft in row["drafts"]]
    names = (
        {
            r["id"]: r["name"]
            for r in conn.execute(
                """SELECT t.id,r.draft->>'name' AS name
        FROM techniques t JOIN revisions r ON r.technique_id=t.id AND r.revision=t.revision
        WHERE t.id=ANY(%s::uuid[])""",
                (ids,),
            )
        }
        if ids
        else {}
    )
    groups = {}
    for row in rows:
        key = (row["video_id"], row["chapter_start_ms"], row["chapter_end_ms"])
        states, drafts = groups.setdefault(key, ({}, []))
        states[row["start_ms"], row["end_ms"]] = row["status"]
        drafts.extend({"id": d, "name": names[d]} for d in row["drafts"] if d in names)
    result = []
    for (video, start, end), (states, drafts) in groups.items():
        status = next((s for s in states.values() if s in analysis.ACTIVE), None)
        if not status:
            status = next((s for s in states.values() if s != "done"), "done")
        result.append(
            {
                "videoId": video,
                "startMs": start,
                "endMs": end,
                "status": status,
                "drafts": drafts,
            }
        )
    return result
