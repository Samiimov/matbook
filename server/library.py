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


def guide(row):
    if not row:
        raise HTTPException(404, "Technique not found")
    return Guide(**row.pop("draft"), **row)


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
                 WHERE strpos(lower(s->>'cue'), lower(%s)) > 0))""")
            values.extend([word, word])
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    sql = CURRENT + where + " ORDER BY draft->>'name', id"
    return [guide(r) for r in conn.execute(sql, values)]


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
