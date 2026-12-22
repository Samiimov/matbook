"""Turn videos into an instructional: index them, create it, then analyze the chapters.

The owner confirms once, with a limit on Codex calls, because the chapters (and so the number
of calls) are only known after indexing. The worker carries the build forward.
"""

from math import ceil
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints

from . import analysis, chapter_analysis, indexing, instructionals, media
from .ai import NAMES, Ai
from .db import Database
from .events import plural
from .instructionals import Name, VideoId, write
from .privacy import Mode, effective_mode, stricter
from .requests import MAX_VIDEO_MS, MAX_VIDEOS, natural, video_duration_ms

router = APIRouter(prefix="/api/instructional-builds")
MS_PER_CALL = 4 * 60_000  # a guess until the chapters are known
MOST_CALLS = 300


class Videos(BaseModel, extra="forbid"):
    ids: list[VideoId] = Field(min_length=1, max_length=MAX_VIDEOS)


def chapter_ranges(index) -> list[tuple[int, int, str]]:
    chapters = index["chapters"]
    ends = [c["startMs"] for c in chapters[1:]] + [index["duration_ms"]]
    return [
        (c["startMs"], end, " ".join(c["title"].split())[:500] or "Untitled")
        for c, end in zip(chapters, ends, strict=True)
    ]


def left_to_analyze(conn, root, index, mode: Mode, **details):
    """(selection, name, mode, sections) per chapter that still needs an analysis."""
    for start, end, _ in chapter_ranges(index):
        if end - start < analysis.MIN_MS:
            continue
        selection = chapter_analysis.Selection(
            videoId=index["video_id"],
            revision=index["revision"],
            starts=[start],
            mode=mode,
            **details,
        )
        try:
            name, summary, sections = chapter_analysis.plan(selection, root, conn)
        except HTTPException:
            continue  # analyzed already, in progress, local only or moved
        yield selection, name, summary["mode"], sections


def indexes(conn, ids) -> dict:
    return {
        row["video_id"]: row
        for row in conn.execute(
            "SELECT * FROM chapter_indexes WHERE video_id = ANY(%s)", (list(ids),)
        )
    }


@router.post("/preview", dependencies=write)
def preview(data: Videos, request: Request, conn: Database):
    root = request.app.state.media_root
    sources = media.catalog(root)
    known = indexes(conn, data.ids)
    videos = []
    for key in dict.fromkeys(data.ids):
        if key not in sources:
            raise HTTPException(409, "Video missing or changed. Refresh and retry.")
        name = sources[key].relative_to(root).as_posix()
        mode, _ = effective_mode(conn, name)
        index = known.get(key)
        indexed = bool(index and index["revision"])
        length = (
            index["duration_ms"]
            if indexed
            else video_duration_ms(conn, key, sources[key])
        )
        skip = None
        if length is None:
            skip = "cannot be read"
        elif length > MAX_VIDEO_MS:
            skip = "longer than 6 hours"
        calls = 0
        if not skip and mode != "local-only":
            calls = (
                sum(len(s) for *_, s in left_to_analyze(conn, root, index, mode))
                if indexed
                else ceil(length / MS_PER_CALL)
            )
        videos.append(
            {
                "id": key,
                "name": name,
                "durationMs": length,
                "mode": mode,
                "chapters": len(index["chapters"]) if indexed else None,
                "calls": calls,
                "skip": skip,
            }
        )
    return sorted(videos, key=lambda v: natural(v["name"]))


class Chosen(BaseModel, extra="forbid"):
    id: VideoId
    mode: Mode  # what the dialog showed; never loosened


class Start(BaseModel, extra="forbid"):
    videos: list[Chosen] = Field(min_length=1, max_length=MAX_VIDEOS)
    name: Name
    instructor: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=200)
    ] = ""
    focus: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = (
        ""
    )
    maxCalls: int = Field(ge=0, le=MOST_CALLS)
    ai: Ai = "codex"


@router.post("", status_code=202, dependencies=write)
def start(data: Start, request: Request, conn: Database):
    modes = {v.id: v.mode for v in data.videos}
    # Leaves finished indexes alone, and refuses videos that are gone.
    indexing.enqueue(indexing.Selection(ids=list(modes)), request, conn)
    return conn.execute(
        """INSERT INTO instructional_builds(name,instructor,focus,videos,max_calls,ai)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            data.name,
            data.instructor,
            data.focus,
            Jsonb([{"id": k, "mode": m} for k, m in modes.items()]),
            data.maxCalls,
            data.ai,
        ),
    ).fetchone()


def waiting(index) -> bool:
    return (
        bool(index)
        and not index["revision"]
        and index["status"] in ("queued", "running", "paused")
    )


@router.get("")
def listing(conn: Database):
    """Builds in progress, and finished ones with something to tell."""
    found = []
    for row in conn.execute(
        """SELECT * FROM instructional_builds WHERE status <> 'done' OR note IS NOT NULL
        ORDER BY created_at DESC"""
    ).fetchall():
        known = indexes(conn, [v["id"] for v in row["videos"]])
        found.append(
            {
                "id": row["id"],
                "name": row["name"],
                "status": row["status"],
                "note": row["note"],
                "instructionalId": row["instructional_id"],
                "videos": len(row["videos"]),
                "settled": sum(not waiting(known.get(v["id"])) for v in row["videos"]),
                "paused": any(
                    waiting(i) and i["status"] == "paused" for i in known.values()
                ),
            }
        )
    return found


@router.delete("/{key}", status_code=204, dependencies=write)
def remove(key: UUID, conn: Database):
    """Cancel a build that is still indexing, or dismiss a finished one's note."""
    if not conn.execute(
        "DELETE FROM instructional_builds WHERE id=%s", (key,)
    ).rowcount:
        raise HTTPException(404, "Unknown build")
    return Response(status_code=204)


def create(conn, root, build) -> tuple[UUID | None, str | None]:
    known = indexes(conn, [v["id"] for v in build["videos"]])
    usable = [
        (known[v["id"]], v["mode"])
        for v in build["videos"]
        if v["id"] in known
        and known[v["id"]]["revision"]
        and media.original(root, known[v["id"]]["name"], v["id"])
    ]
    usable.sort(key=lambda item: natural(item[0]["name"]))
    parts = [
        instructionals.PartIn(
            videoId=index["video_id"], startMs=begin, endMs=end, title=title
        )
        for index, _ in usable
        for begin, end, title in chapter_ranges(index)
        if end - begin >= instructionals.MIN_PART_MS
    ]
    if not parts:
        return None, "None of the videos could be indexed. See Chapters for the reason."
    key = conn.execute(
        "INSERT INTO instructionals(name,instructor) VALUES (%s,%s) RETURNING id",
        (build["name"], build["instructor"]),
    ).fetchone()["id"]
    instructionals.add_parts(conn, root, key, parts)
    notes = []
    if missing := len(build["videos"]) - len(usable):
        notes.append(f"{plural(missing, 'video')} could not be indexed and left out.")
    budget, over, private = build["max_calls"], 0, 0
    for index, confirmed in usable:
        mode = stricter(confirmed, effective_mode(conn, index["name"])[0])
        if mode == "local-only":
            private += 1
            continue
        for selection, name, allowed, sections in left_to_analyze(
            conn,
            root,
            index,
            mode,
            instructor=build["instructor"],
            focus=build["focus"],
            ai=build["ai"],
        ):
            if len(sections) > budget:
                over += 1
                budget = 0  # keep the order: nothing later jumps ahead
                continue
            budget -= len(sections)
            chapter_analysis.queue_sections(conn, selection, name, allowed, sections)
    if over:
        notes.append(
            f"{plural(over, 'chapter')} not analyzed: the limit of "
            f"{plural(build['max_calls'], NAMES[build['ai']] + ' call')} was reached."
        )
    if private:
        notes.append(f"{plural(private, 'video')} not analyzed: set to local only.")
    return key, " ".join(notes) or None


def build_one(database, root) -> bool:
    """Finish one build whose videos have all been indexed, or have failed to be."""
    with psycopg.connect(database, row_factory=dict_row) as conn:
        for build in conn.execute(
            """SELECT * FROM instructional_builds WHERE status='indexing'
            ORDER BY created_at FOR UPDATE SKIP LOCKED"""
        ).fetchall():
            known = indexes(conn, [v["id"] for v in build["videos"]])
            if any(waiting(i) for i in known.values()):
                continue
            try:
                with conn.transaction():
                    key, note = create(conn, root, build)
            except HTTPException as error:  # a video changed at this very moment
                key, note = None, str(error.detail)
            conn.execute(
                "UPDATE instructional_builds SET status=%s,note=%s,instructional_id=%s WHERE id=%s",
                ("done" if key else "failed", note, key, build["id"]),
            )
            return True
    return False
