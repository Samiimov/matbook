"""Instructionals: the parts of videos the owner chose, their guides and flow chart. No AI here."""

import unicodedata
from typing import Annotated, Literal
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
    # Its text must not be sent any more.
    conn.execute(
        """UPDATE analyses SET status='canceled', lease_until=NULL
        WHERE kind IN ('chart', 'essay', 'question') AND target_id=%s AND status = ANY(%s)""",
        (key, list(analysis.ACTIVE)),
    )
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


@router.post("/{key}/analyses/cancel", dependencies=write)
def stop_analyses(key: UUID, request: Request, conn: Database):
    """Stop every chapter analysis of this instructional that has not finished."""
    locked(conn, key)
    conn.execute(
        """UPDATE analyses a SET status='canceled', lease_until=NULL
        FROM instructional_parts p WHERE p.instructional_id=%s AND a.video_id=p.video_id
        AND a.kind='section' AND a.run_id IS NULL AND a.published_at IS NULL
        AND a.start_ms>=p.start_ms AND a.end_ms<=p.end_ms AND a.status = ANY(%s)""",
        (key, list(analysis.ACTIVE)),
    )
    return detail(conn, request.app.state.media_root, key)


@router.put("/{key}/guides/{technique}", dependencies=write)
def attach(key: UUID, technique: UUID, request: Request, conn: Database):
    locked(conn, key)
    if not conn.execute(
        "SELECT 1 FROM techniques WHERE id=%s", (technique,)
    ).fetchone():
        raise HTTPException(404, "Unknown technique")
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


# --- Flow chart -------------------------------------------------------------------------

BoxKind = Literal["position", "situation", "technique"]
ArrowKind = Literal["leads-to", "alternative", "counter", "prerequisite"]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Coordinate = Annotated[float, Field(ge=-100000, le=100000, allow_inf_nan=False)]
ROW_GAP = 140
BOX_FIELDS = """b.id, b.kind, b.label, b.technique_id AS "techniqueId", b.x, b.y, b.status,
    b.evidence, CASE WHEN b.technique_id IS NULL THEN 'none'
    WHEN t.id IS NULL THEN 'removed' ELSE 'linked' END AS guide"""
BOX_FROM = "instructional_boxes b LEFT JOIN techniques t ON t.id=b.technique_id"
ARROW_FIELDS = 'id, from_box AS "from", to_box AS "to", kind, label, status, evidence'


class NewBox(BaseModel, extra="forbid"):
    kind: BoxKind
    label: Label
    techniqueId: UUID | None = None
    x: Coordinate | None = None
    y: Coordinate | None = None


class BoxChanges(BaseModel, extra="forbid"):
    kind: BoxKind | None = None
    label: Label | None = None
    techniqueId: UUID | None = None
    x: Coordinate | None = None
    y: Coordinate | None = None
    status: Literal["accepted"] | None = None


class NewArrow(BaseModel, extra="forbid"):
    from_: UUID = Field(alias="from")
    to: UUID
    kind: ArrowKind
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class ArrowChanges(BaseModel, extra="forbid"):
    kind: ArrowKind | None = None
    label: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None
    ) = None
    status: Literal["accepted"] | None = None


class Position(BaseModel, extra="forbid"):
    id: UUID
    x: Coordinate
    y: Coordinate


class Layout(BaseModel, extra="forbid"):
    positions: list[Position] = Field(min_length=1, max_length=500)


class Bulk(BaseModel, extra="forbid"):
    action: Literal["accept", "reject"]


def box_keys(label: str, technique) -> list[str]:
    """The names a box is recognised by when Codex suggests it again, strongest first."""
    text = " ".join(unicodedata.normalize("NFKC", label).casefold().split())
    return [*([f"guide:{technique}"] if technique else []), f"label:{text}"]


def reject(conn, key: UUID, keys):
    """Remember deleted items, so they are never suggested again."""
    conn.cursor().executemany(
        "INSERT INTO instructional_rejections VALUES (%s,%s) ON CONFLICT DO NOTHING",
        [(key, k) for k in keys],
    )


def drop_box(conn, key: UUID, box: UUID):
    row = conn.execute(
        "DELETE FROM instructional_boxes WHERE id=%s RETURNING *", (box,)
    ).fetchone()
    reject(
        conn,
        key,
        {*box_keys(row["label"], row["technique_id"]), *row["suggested_keys"]},
    )


def drop_arrow(conn, key: UUID, arrow: UUID):
    row = conn.execute(
        "DELETE FROM instructional_arrows WHERE id=%s RETURNING *", (arrow,)
    ).fetchone()
    reject(conn, key, [f"arrow:{row['from_box']}>{row['to_box']}"])


def next_status(current: str, data, content: set[str]) -> str:
    """Changing a suggestion makes it the owner's; accepting it needs no change."""
    if data.status:
        return data.status
    if current == "suggested" and data.model_fields_set & content:
        return "edited"
    return current


def chart_box(conn, key: UUID, box: UUID):
    row = conn.execute(
        f"SELECT {BOX_FIELDS} FROM {BOX_FROM} WHERE b.id=%s AND b.instructional_id=%s",
        (box, key),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Unknown box")
    return row


def require_guide(conn, technique: UUID):
    if not conn.execute(
        "SELECT 1 FROM techniques WHERE id=%s", (technique,)
    ).fetchone():
        raise HTTPException(404, "Unknown technique")


def chart_arrow(conn, key: UUID, arrow: UUID):
    row = conn.execute(
        f"SELECT {ARROW_FIELDS} FROM instructional_arrows WHERE id=%s AND instructional_id=%s",
        (arrow, key),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Unknown arrow")
    return row


@router.get("/{key}/chart")
def chart(key: UUID, conn: Database):
    if not conn.execute("SELECT 1 FROM instructionals WHERE id=%s", (key,)).fetchone():
        raise HTTPException(404, "Unknown instructional")
    return {
        "boxes": conn.execute(
            f"SELECT {BOX_FIELDS} FROM {BOX_FROM} WHERE b.instructional_id=%s ORDER BY b.created_at, b.id",
            (key,),
        ).fetchall(),
        "arrows": conn.execute(
            f"SELECT {ARROW_FIELDS} FROM instructional_arrows WHERE instructional_id=%s ORDER BY created_at, id",
            (key,),
        ).fetchall(),
    }


@router.post("/{key}/chart/boxes", status_code=201, dependencies=write)
def add_box(key: UUID, data: NewBox, conn: Database):
    locked(conn, key)
    if data.techniqueId:
        if data.kind != "technique":
            raise HTTPException(422, "Only a technique box can link a technique.")
        require_guide(conn, data.techniqueId)
    y = data.y
    if y is None:
        last = conn.execute(
            "SELECT max(y) AS y FROM instructional_boxes WHERE instructional_id=%s",
            (key,),
        ).fetchone()["y"]
        y = 0 if last is None else last + ROW_GAP
    created = conn.execute(
        """INSERT INTO instructional_boxes(instructional_id,kind,label,technique_id,x,y)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
        (key, data.kind, data.label, data.techniqueId, data.x or 0, y),
    ).fetchone()["id"]
    touch(conn, key)
    return chart_box(conn, key, created)


@router.patch("/{key}/chart/boxes/{box}", dependencies=write)
def edit_box(key: UUID, box: UUID, data: BoxChanges, conn: Database):
    locked(conn, key)
    current = chart_box(conn, key, box)
    given = data.model_fields_set
    kind = data.kind or current["kind"]
    technique = data.techniqueId if "techniqueId" in given else current["techniqueId"]
    if kind != "technique":
        technique = None  # a link belongs only to technique boxes
    elif technique and technique != current["techniqueId"]:
        require_guide(conn, technique)
    conn.execute(
        """UPDATE instructional_boxes SET kind=%s, label=%s, technique_id=%s, x=%s, y=%s,
        status=%s WHERE id=%s""",
        (
            kind,
            data.label or current["label"],
            technique,
            current["x"] if data.x is None else data.x,
            current["y"] if data.y is None else data.y,
            next_status(current["status"], data, {"kind", "label", "techniqueId"}),
            box,
        ),
    )
    touch(conn, key)
    return chart_box(conn, key, box)


@router.delete("/{key}/chart/boxes/{box}", status_code=204, dependencies=write)
def remove_box(key: UUID, box: UUID, conn: Database):
    locked(conn, key)
    chart_box(conn, key, box)
    drop_box(conn, key, box)
    touch(conn, key)
    return Response(status_code=204)


@router.put("/{key}/chart/layout", status_code=204, dependencies=write)
def save_layout(key: UUID, data: Layout, conn: Database):
    locked(conn, key)
    conn.cursor().executemany(
        "UPDATE instructional_boxes SET x=%s, y=%s WHERE id=%s AND instructional_id=%s",
        [(p.x, p.y, p.id, key) for p in data.positions],
    )
    return Response(status_code=204)


def duplicate_arrow():
    return HTTPException(
        409, "These boxes are already joined by an arrow of that kind."
    )


@router.post("/{key}/chart/arrows", status_code=201, dependencies=write)
def add_arrow(key: UUID, data: NewArrow, conn: Database):
    locked(conn, key)
    if data.from_ == data.to:
        raise HTTPException(422, "An arrow needs two different boxes.")
    chart_box(conn, key, data.from_)
    chart_box(conn, key, data.to)
    try:
        created = conn.execute(
            """INSERT INTO instructional_arrows(instructional_id,from_box,to_box,kind,label)
            VALUES (%s,%s,%s,%s,%s) RETURNING id""",
            (key, data.from_, data.to, data.kind, data.label),
        ).fetchone()["id"]
    except UniqueViolation:
        raise duplicate_arrow() from None
    touch(conn, key)
    return chart_arrow(conn, key, created)


@router.patch("/{key}/chart/arrows/{arrow}", dependencies=write)
def edit_arrow(key: UUID, arrow: UUID, data: ArrowChanges, conn: Database):
    locked(conn, key)
    current = chart_arrow(conn, key, arrow)
    try:
        conn.execute(
            "UPDATE instructional_arrows SET kind=%s, label=%s, status=%s WHERE id=%s",
            (
                data.kind or current["kind"],
                current["label"] if data.label is None else data.label,
                next_status(current["status"], data, {"kind", "label"}),
                arrow,
            ),
        )
    except UniqueViolation:
        raise duplicate_arrow() from None
    touch(conn, key)
    return chart_arrow(conn, key, arrow)


@router.delete("/{key}/chart/arrows/{arrow}", status_code=204, dependencies=write)
def remove_arrow(key: UUID, arrow: UUID, conn: Database):
    locked(conn, key)
    chart_arrow(conn, key, arrow)
    drop_arrow(conn, key, arrow)
    touch(conn, key)
    return Response(status_code=204)


@router.post("/{key}/chart/suggested", status_code=204, dependencies=write)
def review_suggested(key: UUID, data: Bulk, conn: Database):
    """Accept or reject everything still suggested."""
    locked(conn, key)
    if data.action == "accept":
        for table in ("instructional_boxes", "instructional_arrows"):
            conn.execute(
                f"UPDATE {table} SET status='accepted' WHERE instructional_id=%s AND status='suggested'",
                (key,),
            )
    else:
        for row in conn.execute(
            "SELECT id FROM instructional_arrows WHERE instructional_id=%s AND status='suggested'",
            (key,),
        ).fetchall():
            drop_arrow(conn, key, row["id"])
        # A suggested box the owner has connected stays, or their arrow would vanish with it.
        for row in conn.execute(
            """SELECT id FROM instructional_boxes b WHERE instructional_id=%s AND status='suggested'
            AND NOT EXISTS (SELECT 1 FROM instructional_arrows WHERE b.id IN (from_box, to_box))""",
            (key,),
        ).fetchall():
            drop_box(conn, key, row["id"])
    touch(conn, key)
    return Response(status_code=204)
