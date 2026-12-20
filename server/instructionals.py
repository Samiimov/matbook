"""Instructionals: the parts of videos the owner chose, with their guides. No AI involved."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, StringConstraints, model_validator

from . import analysis, media
from .db import Database
from .editing import same_origin

router = APIRouter(prefix="/api/instructionals")
write = [Depends(same_origin)]
MIN_PART_MS = 1000
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
VideoId = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Millis = Annotated[int, Field(ge=0, strict=True)]


class PartIn(BaseModel, extra="forbid"):
    videoId: VideoId
    startMs: Millis
    endMs: Millis
    title: Title

    @model_validator(mode="after")
    def order(self):
        if self.endMs - self.startMs < MIN_PART_MS:
            raise ValueError("A part must be at least one second long")
        return self


class NewInstructional(BaseModel, extra="forbid"):
    name: Name
    instructor: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=200)
    ] = ""
    parts: list[PartIn] = Field(min_length=1)


class MoreParts(BaseModel, extra="forbid"):
    parts: list[PartIn] = Field(min_length=1)


class Changes(BaseModel, extra="forbid"):
    name: Name | None = None
    instructor: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None
    ) = None
    summary: Annotated[str, StringConstraints(max_length=5000)] | None = None


class PartChanges(BaseModel, extra="forbid"):
    title: Title | None = None
    startMs: Millis | None = None
    endMs: Millis | None = None


def locked(conn, key: UUID):
    """Serialize changes to one instructional, so racing requests cannot duplicate parts."""
    row = conn.execute(
        "SELECT * FROM instructionals WHERE id=%s FOR UPDATE", (key,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Unknown instructional")
    return row


def duration(conn, video_id: str) -> int:
    row = conn.execute(
        "SELECT duration_ms FROM chapter_indexes WHERE video_id=%s AND revision>0",
        (video_id,),
    ).fetchone()
    if not row or not row["duration_ms"]:
        raise HTTPException(409, "Index this video first. Choose it in Chapters.")
    return row["duration_ms"]


def check_range(conn, video_id: str, start: int, end: int):
    if end > duration(conn, video_id):
        raise HTTPException(422, "A part cannot end after its video.")


def add_parts(conn, root, key: UUID, parts: list[PartIn]):
    sources = media.catalog(root)
    for item in parts:
        path = sources.get(item.videoId)
        if not path:
            raise HTTPException(409, "Video unavailable or changed. Refresh and retry.")
        check_range(conn, item.videoId, item.startMs, item.endMs)
    position = conn.execute(
        "SELECT coalesce(max(position), -1) AS last FROM instructional_parts WHERE instructional_id=%s",
        (key,),
    ).fetchone()["last"]
    for item in parts:
        position += conn.execute(
            """INSERT INTO instructional_parts(instructional_id,video_id,name,title,start_ms,end_ms,position)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (
                key,
                item.videoId,
                str(sources[item.videoId].relative_to(root)),
                item.title,
                item.startMs,
                item.endMs,
                position + 1,
            ),
        ).rowcount


def touch(conn, key: UUID):
    conn.execute(
        "UPDATE instructionals SET updated_at=clock_timestamp() WHERE id=%s", (key,)
    )


def analysis_state(conn, part) -> str:
    rows = conn.execute(
        """SELECT DISTINCT status FROM analyses WHERE video_id=%s AND kind='section'
        AND start_ms>=%s AND end_ms<=%s""",
        (part["video_id"], part["start_ms"], part["end_ms"]),
    ).fetchall()
    states = {r["status"] for r in rows}
    if "done" in states:
        return "done"
    return "active" if states & set(analysis.ACTIVE) else "none"


def sync_guides(conn, key: UUID | None = None) -> int:
    """Attach guides made by an analysis that lies inside a part. Returns how many were added.

    Existing rows are never changed, so a guide the owner detached stays detached. Whole-video
    runs have no time range and are attached by hand.
    """
    return conn.execute(
        """INSERT INTO instructional_guides(instructional_id,technique_id,part_id,origin)
        SELECT DISTINCT ON (p.instructional_id, d.technique_id)
            p.instructional_id, d.technique_id, p.id, 'auto'
        FROM instructional_parts p
        JOIN analyses a ON a.video_id=p.video_id AND a.kind='section'
            AND a.start_ms>=p.start_ms AND a.end_ms<=p.end_ms
        CROSS JOIN LATERAL unnest(a.drafts) AS d(technique_id)
        JOIN techniques t ON t.id=d.technique_id
        WHERE (%s::uuid IS NULL OR p.instructional_id=%s::uuid)
        ORDER BY p.instructional_id, d.technique_id, p.position
        ON CONFLICT DO NOTHING""",
        (key, key),
    ).rowcount


def first_citation(draft) -> int | None:
    for step in draft.get("steps", []):
        for citation in step.get("citations", []):
            return citation["startMs"]
    return None


def guides_for(conn, key: UUID) -> list:
    rows = conn.execute(
        """SELECT g.technique_id, g.part_id, g.origin, p.title AS part_title,
            p.position AS part_position, t.status, r.draft,
            (SELECT min(a.start_ms) FROM analyses a WHERE g.technique_id = ANY(a.drafts)) AS made_at
        FROM instructional_guides g
        JOIN techniques t ON t.id=g.technique_id
        JOIN revisions r ON r.technique_id=t.id AND r.revision=t.revision
        LEFT JOIN instructional_parts p ON p.id=g.part_id
        WHERE g.instructional_id=%s AND g.origin<>'detached'""",
        (key,),
    ).fetchall()
    guides = []
    for row in rows:
        draft = row["draft"]
        cited = first_citation(draft)
        guides.append(
            {
                "id": row["technique_id"],
                "name": draft["name"],
                "position": draft["position"],
                "role": draft["role"],
                "status": row["status"],
                "partId": row["part_id"],
                "partTitle": row["part_title"],
                "origin": row["origin"],
                "startMs": cited if cited is not None else row["made_at"],
                "_order": (
                    row["part_position"] if row["part_id"] else float("inf"),
                    cited
                    if cited is not None
                    else row["made_at"]
                    if row["made_at"] is not None
                    else float("inf"),
                    draft["name"].casefold(),
                ),
            }
        )
    guides.sort(key=lambda g: g["_order"])
    for guide in guides:
        del guide["_order"]
    return guides


def detail(conn, root, key: UUID):
    row = conn.execute("SELECT * FROM instructionals WHERE id=%s", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown instructional")
    sync_guides(conn, key)
    sources = media.catalog(root)
    parts = conn.execute(
        "SELECT * FROM instructional_parts WHERE instructional_id=%s ORDER BY position",
        (key,),
    ).fetchall()
    return {
        "id": row["id"],
        "name": row["name"],
        "instructor": row["instructor"],
        "summary": row["summary"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "parts": [
            {
                "id": p["id"],
                "videoId": p["video_id"],
                "name": p["name"],
                "title": p["title"],
                "startMs": p["start_ms"],
                "endMs": p["end_ms"],
                "position": p["position"],
                "available": p["video_id"] in sources,
                "analysis": analysis_state(conn, p),
            }
            for p in parts
        ],
        "guides": guides_for(conn, key),
    }


@router.post("", status_code=201, dependencies=write)
def create(data: NewInstructional, request: Request, conn: Database):
    root = request.app.state.media_root
    key = conn.execute(
        "INSERT INTO instructionals(name,instructor) VALUES (%s,%s) RETURNING id",
        (data.name, data.instructor),
    ).fetchone()["id"]
    add_parts(conn, root, key, data.parts)
    return detail(conn, root, key)


@router.get("")
def listing(conn: Database):
    sync_guides(conn)
    return conn.execute(
        """SELECT i.id, i.name, i.instructor, i.updated_at AS "updatedAt",
        (SELECT count(*) FROM instructional_parts p WHERE p.instructional_id=i.id)::int AS parts,
        (SELECT count(*) FROM instructional_guides g WHERE g.instructional_id=i.id
            AND g.origin<>'detached')::int AS guides
        FROM instructionals i ORDER BY i.updated_at DESC, i.name"""
    ).fetchall()


@router.get("/by-guide/{technique}")
def by_guide(technique: UUID, conn: Database):
    sync_guides(conn)
    return conn.execute(
        """SELECT i.id, i.name FROM instructional_guides g
        JOIN instructionals i ON i.id=g.instructional_id
        WHERE g.technique_id=%s AND g.origin<>'detached' ORDER BY i.name""",
        (technique,),
    ).fetchall()


@router.get("/{key}")
def get(key: UUID, request: Request, conn: Database):
    return detail(conn, request.app.state.media_root, key)


@router.patch("/{key}", dependencies=write)
def edit(key: UUID, data: Changes, request: Request, conn: Database):
    locked(conn, key)
    changes = data.model_dump(exclude_none=True)
    if changes:
        names = ",".join(f"{c}=%s" for c in changes)
        conn.execute(
            f"UPDATE instructionals SET {names} WHERE id=%s", (*changes.values(), key)
        )
        touch(conn, key)
    return detail(conn, request.app.state.media_root, key)


@router.delete("/{key}", status_code=204, dependencies=write)
def remove(key: UUID, conn: Database):
    locked(conn, key)
    conn.execute("DELETE FROM instructionals WHERE id=%s", (key,))
    return Response(status_code=204)


@router.post("/{key}/parts", dependencies=write)
def more(key: UUID, data: MoreParts, request: Request, conn: Database):
    root = request.app.state.media_root
    locked(conn, key)
    add_parts(conn, root, key, data.parts)
    touch(conn, key)
    return detail(conn, root, key)


@router.patch("/{key}/parts/{part}", dependencies=write)
def trim(key: UUID, part: UUID, data: PartChanges, request: Request, conn: Database):
    locked(conn, key)
    current = conn.execute(
        "SELECT * FROM instructional_parts WHERE id=%s AND instructional_id=%s",
        (part, key),
    ).fetchone()
    if not current:
        raise HTTPException(404, "Unknown part")
    start = current["start_ms"] if data.startMs is None else data.startMs
    end = current["end_ms"] if data.endMs is None else data.endMs
    if end - start < MIN_PART_MS:
        raise HTTPException(422, "A part must be at least one second long")
    check_range(conn, current["video_id"], start, end)
    try:
        conn.execute(
            "UPDATE instructional_parts SET title=%s,start_ms=%s,end_ms=%s WHERE id=%s",
            (data.title or current["title"], start, end, part),
        )
    except UniqueViolation:
        raise HTTPException(409, "This part already exists.") from None
    touch(conn, key)
    return detail(conn, request.app.state.media_root, key)


@router.delete("/{key}/parts/{part}", dependencies=write)
def drop(key: UUID, part: UUID, request: Request, conn: Database):
    locked(conn, key)
    total = conn.execute(
        "SELECT count(*) AS n FROM instructional_parts WHERE instructional_id=%s",
        (key,),
    ).fetchone()["n"]
    found = conn.execute(
        "SELECT 1 FROM instructional_parts WHERE id=%s AND instructional_id=%s",
        (part, key),
    ).fetchone()
    if not found:
        raise HTTPException(404, "Unknown part")
    if total == 1:
        raise HTTPException(409, "An instructional needs at least one part.")
    conn.execute(
        "DELETE FROM instructional_guides WHERE part_id=%s AND origin='auto'", (part,)
    )
    conn.execute("DELETE FROM instructional_parts WHERE id=%s", (part,))
    touch(conn, key)
    return detail(conn, request.app.state.media_root, key)


@router.put("/{key}/guides/{technique}", dependencies=write)
def attach(key: UUID, technique: UUID, request: Request, conn: Database):
    locked(conn, key)
    if not conn.execute(
        "SELECT 1 FROM techniques WHERE id=%s", (technique,)
    ).fetchone():
        raise HTTPException(404, "Unknown guide")
    conn.execute(
        """INSERT INTO instructional_guides(instructional_id,technique_id,origin)
        VALUES (%s,%s,'manual') ON CONFLICT (instructional_id,technique_id)
        DO UPDATE SET origin='manual'""",
        (key, technique),
    )
    touch(conn, key)
    return detail(conn, request.app.state.media_root, key)


@router.delete("/{key}/guides/{technique}", dependencies=write)
def detach(key: UUID, technique: UUID, request: Request, conn: Database):
    locked(conn, key)
    sync_guides(conn, key)  # so an automatic guide is remembered as detached
    # Remembered for manual guides too, or the automatic sync would bring them straight back.
    conn.execute(
        "UPDATE instructional_guides SET origin='detached' WHERE instructional_id=%s AND technique_id=%s",
        (key, technique),
    )
    touch(conn, key)
    return detail(conn, request.app.state.media_root, key)
