import json
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .db import Database
from .models import Card, Guide, Role, normalize_tag

router = APIRouter(prefix="/api")
SAMPLES = Path(__file__).with_name("sample")
ASSETS = json.loads((SAMPLES / "manifest.json").read_text())


@router.get("/sample/{asset_id}")
def sample(asset_id: str):
    if asset_id not in ASSETS or not (SAMPLES / ASSETS[asset_id]).is_file():
        raise HTTPException(404, "Sample unavailable")
    return FileResponse(SAMPLES / ASSETS[asset_id])


CURRENT = """SELECT t.*, r.draft FROM techniques t JOIN revisions r
             ON r.technique_id=t.id AND r.revision=t.revision"""


def guide(row, version_count: int = 1):
    if not row:
        raise HTTPException(404, "Technique not found")
    row = dict(row)
    draft = row.pop("draft")
    row["groupId"] = row.pop("group_id", None)
    return Guide(**draft, **row, versionCount=version_count)


@router.get("/techniques", response_model=list[Card])
def techniques(
    conn: Database, q: str = "", position: str = "", role: Role | None = None
):
    clauses, values = [], []
    for field, value in [("position", position), ("role", role)]:
        if value:
            clauses.append("draft->>%s = %s")
            values.extend([field, value])
    for word in q.split():
        if word.startswith("#"):
            clauses.append("(draft->'tags') ? %s")
            values.append(normalize_tag(word))
        else:
            clauses.append("""(strpos(lower(draft->>'name'), lower(%s)) > 0 OR EXISTS
                (SELECT FROM jsonb_array_elements(draft->'steps') s
                 WHERE strpos(lower(s->>'cue'), lower(%s)) > 0) OR EXISTS
                (SELECT FROM groups g WHERE g.id = t.group_id
                 AND strpos(lower(g.name), lower(%s)) > 0))""")
            values.extend([word, word, word])
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    sql = CURRENT + where + " ORDER BY draft->>'name', id"
    return collapse(conn, conn.execute(sql, values).fetchall())


def collapse(conn, rows):
    """One card per group of two or more versions; other techniques as they are.

    A group's card is its combined guide when it has one, else its first version,
    and appears when any member matches the search.
    """
    from .grouping import version_counts

    counts = version_counts(conn)
    cards, shown = [], set()
    for row in rows:
        gid = row["group_id"]
        if not gid or counts.get(gid, 0) < 2:
            if row["kind"] == "version":
                cards.append(guide(row))
            continue
        if gid in shown:
            continue
        shown.add(gid)
        members = conn.execute(
            CURRENT
            + " WHERE t.group_id=%s ORDER BY (t.kind='combined') DESC, draft->>'name', id",
            (gid,),
        ).fetchall()
        name = conn.execute("SELECT name FROM groups WHERE id=%s", (gid,)).fetchone()[
            "name"
        ]
        card = guide(members[0], version_count=counts[gid])
        cards.append(card.model_copy(update={"name": name}))
    return sorted(cards, key=lambda c: (c.name.casefold(), str(c.id)))


@router.get("/filters")
def filters(conn: Database):
    tags, positions = set(), set()
    for row in conn.execute(CURRENT):
        tags.update(row["draft"]["tags"])
        positions.add(row["draft"]["position"])
    return {"positions": sorted(positions), "tags": sorted(tags)}


@router.get("/techniques/{key}")
def detail(key: UUID, conn: Database) -> Guide:
    return guide(conn.execute(CURRENT + " WHERE id=%s", (key,)).fetchone())
