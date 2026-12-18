from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .db import Database, append_revision
from .library import detail
from .models import Draft, Guide, Status


def same_origin(request: Request):
    origin = request.headers.get("origin")
    allowed = {str(request.base_url).rstrip("/"), *request.app.state.public_origins}
    if origin not in allowed:
        raise HTTPException(403, "Same origin required")


router = APIRouter(prefix="/api/techniques", dependencies=[Depends(same_origin)])


class Change(Draft):
    revision: int


class Review(BaseModel):
    revision: int
    status: Status | None = None
    tested: bool | None = None


def check_revision(conn, key, revision):
    row = conn.execute(
        "SELECT revision FROM techniques WHERE id=%s FOR UPDATE", (key,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Technique not found")
    if row["revision"] != revision:
        raise HTTPException(409, "A newer revision exists")


@router.post("", status_code=201)
def create(draft: Draft, conn: Database) -> Guide:
    key = uuid4()
    conn.execute("INSERT INTO techniques(id) VALUES (%s)", (key,))
    append_revision(conn, key, 1, draft)
    group_exact_match(conn, key)
    return detail(key, conn)


@router.put("/{key}")
def replace(key: UUID, change: Change, conn: Database) -> Guide:
    check_revision(conn, key, change.revision)
    draft = Draft(**change.model_dump(exclude={"revision"}))
    append_revision(conn, key, change.revision + 1, draft)
    conn.execute(
        "UPDATE techniques SET revision=revision+1, status='needs-correction' WHERE id=%s",
        (key,),
    )
    group_exact_match(conn, key)
    return detail(key, conn)


def group_exact_match(conn, key):
    """A saved technique joins an exact name-and-role match, unless split out before."""
    from .grouping import auto_group

    auto_group(conn, key)


@router.patch("/{key}/review")
def review(key: UUID, change: Review, conn: Database) -> Guide:
    check_revision(conn, key, change.revision)
    conn.execute(
        "UPDATE techniques SET status=coalesce(%s,status), tested=coalesce(%s,tested) WHERE id=%s",
        (change.status, change.tested, key),
    )
    return detail(key, conn)
