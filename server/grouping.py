"""Which techniques are the same: exact keys group automatically, similar names are suggested."""

import re

FILLER = {
    "a",
    "an",
    "the",
    "from",
    "to",
    "in",
    "on",
    "with",
    "vs",
    "and",
    "of",
    "half",
    "full",
    "guard",
    "position",
    "technique",
    "variation",
    "basic",
}
SYNONYMS = {
    "slice": "cut",
    "slicing": "cut",
    "cutting": "cut",
    "passing": "pass",
    "passes": "pass",
    "sweeps": "sweep",
    "sweeping": "sweep",
    "escapes": "escape",
    "escaping": "escape",
    "submissions": "submission",
}


def name_key(name: str) -> str:
    return " ".join(re.sub(r"[^0-9a-z]+", " ", name.casefold()).split())


def key(name: str, role: str) -> str:
    """Exact grouping key: normalized name plus top/bottom role."""
    return f"{name_key(name)}|{role}"


def tokens(name: str) -> set[str]:
    return {SYNONYMS.get(w, w) for w in name_key(name).split() if w not in FILLER}


def similar(a: str, b: str) -> float:
    """Word overlap after removing filler words and mapping synonyms (0 to 1)."""
    left, right = tokens(a), tokens(b)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


# --- Groups in the database ------------------------------------------------------

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .ai import Ai
from .db import Database
from .editing import same_origin

CURRENT_VERSIONS = """SELECT t.id, t.group_id, t.origin, t.revision, r.draft FROM techniques t
    JOIN revisions r ON r.technique_id = t.id AND r.revision = t.revision
    WHERE t.kind = 'version'"""


def source_of(technique_id, draft) -> str:
    """Where a version comes from: its video and instructor, or itself for own guides."""
    sources = draft.get("sources") or []
    if not sources:
        return f"technique:{technique_id}"
    return f"{sources[0]['title']}|{sources[0]['instructor']}"


def split_out(conn, technique_id, draft) -> bool:
    """The owner split this version out of a group once: never group it automatically."""
    return bool(
        conn.execute(
            "SELECT 1 FROM splits WHERE source=%s AND name_key=%s",
            (source_of(technique_id, draft), name_key(draft["name"])),
        ).fetchone()
    )


def create_group(conn, name: str, role: str):
    return conn.execute(
        "INSERT INTO groups(name, role) VALUES (%s,%s) RETURNING id", (name, role)
    ).fetchone()["id"]


def auto_group(conn, technique_id, only_analysis: bool = False) -> None:
    """Join a version to the group (or ungrouped version) with the same exact key.

    Versions the owner split out of a group, on either side, are never grouped
    automatically again, whichever group they were split from.
    """
    row = conn.execute(CURRENT_VERSIONS + " AND t.id=%s", (technique_id,)).fetchone()
    if not row or row["group_id"] or split_out(conn, technique_id, row["draft"]):
        return
    draft = row["draft"]
    wanted = key(draft["name"], draft["role"])
    candidates = [
        c
        for c in conn.execute(
            CURRENT_VERSIONS
            + " AND t.id <> %s"
            + (" AND t.origin = 'analysis'" if only_analysis else "")
            + " ORDER BY t.id",
            (technique_id,),
        ).fetchall()
        if key(c["draft"]["name"], c["draft"]["role"]) == wanted
        and not split_out(conn, c["id"], c["draft"])
    ]
    grouped = [c for c in candidates if c["group_id"]]
    if grouped:
        conn.execute(
            "UPDATE techniques SET group_id=%s WHERE id=%s",
            (grouped[0]["group_id"], technique_id),
        )
    elif candidates:
        first = candidates[0]
        gid = create_group(conn, first["draft"]["name"], draft["role"])
        conn.execute(
            "UPDATE techniques SET group_id=%s WHERE id = ANY(%s)",
            (gid, [first["id"], technique_id]),
        )


def backfill(conn) -> None:
    """Once: mark analysis drafts as such and group their exact matches."""
    if conn.execute("SELECT 1 FROM settings WHERE key='groups_v1'").fetchone():
        return
    conn.execute(
        """UPDATE techniques SET origin='analysis' WHERE id IN (
               SELECT unnest(drafts) FROM analyses UNION SELECT unnest(drafts) FROM video_runs)"""
    )
    for row in conn.execute(
        "SELECT id FROM techniques WHERE origin='analysis' AND kind='version' ORDER BY id"
    ).fetchall():
        auto_group(conn, row["id"], only_analysis=True)
    conn.execute(
        "INSERT INTO settings VALUES ('groups_v1', 'done') ON CONFLICT DO NOTHING"
    )


def version_counts(conn) -> dict:
    return {
        r["group_id"]: r["n"]
        for r in conn.execute(
            """SELECT group_id, count(*) AS n FROM techniques
               WHERE kind='version' AND group_id IS NOT NULL GROUP BY group_id"""
        )
    }


router = APIRouter(prefix="/api/groups")


def group_view(conn, gid):
    from .library import CURRENT, guide

    group = conn.execute("SELECT * FROM groups WHERE id=%s", (gid,)).fetchone()
    if not group:
        raise HTTPException(404, "Unknown group")
    rows = conn.execute(
        CURRENT + " WHERE t.group_id=%s ORDER BY draft->>'name', id", (gid,)
    ).fetchall()
    versions = [guide(dict(r)) for r in rows if r["kind"] == "version"]
    combined = next((dict(r) for r in rows if r["kind"] == "combined"), None)
    written = (combined or {}).get("written_from") or {}
    current = {str(v.id): v.revision for v in versions}
    new = [vid for vid in current if vid not in written]
    stale = bool(combined) and (
        bool(new)
        or any(
            written.get(vid) != rev for vid, rev in current.items() if vid in written
        )
        or any(vid not in current for vid in written)
    )
    job = conn.execute(
        """SELECT status, error FROM analyses WHERE kind='combine' AND target_id=%s
           ORDER BY created_at DESC LIMIT 1""",
        (gid,),
    ).fetchone()
    return {
        "id": group["id"],
        "name": group["name"],
        "role": group["role"],
        "writing": bool(
            job and job["status"] in ("waiting", "transcribing", "analyzing")
        ),
        "lastError": job["error"]
        if job and job["status"] in ("failed", "blocked")
        else None,
        "notes": job["error"] if job and job["status"] == "done" else None,
        "versions": versions,
        "combined": guide(combined) if combined else None,
        "stale": stale,
        "newVersions": len(new) if combined else 0,
    }


@router.get("/{gid}")
def get_group(gid: UUID, conn: Database):
    return group_view(conn, gid)


class Rename(BaseModel):
    name: str = Field(pattern=r"\S", max_length=200)


@router.patch("/{gid}", dependencies=[Depends(same_origin)])
def rename(gid: UUID, data: Rename, conn: Database):
    conn.execute("UPDATE groups SET name=%s WHERE id=%s", (data.name.strip(), gid))
    return group_view(conn, gid)


class Member(BaseModel):
    techniqueId: UUID


@router.post("/{gid}/split", dependencies=[Depends(same_origin)])
def split(gid: UUID, data: Member, conn: Database):
    row = conn.execute(
        CURRENT_VERSIONS + " AND t.id=%s AND t.group_id=%s", (data.techniqueId, gid)
    ).fetchone()
    if not row:
        raise HTTPException(404, "That version is not in this group")
    conn.execute("UPDATE techniques SET group_id=NULL WHERE id=%s", (data.techniqueId,))
    conn.execute(
        "INSERT INTO splits VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
        (gid, source_of(row["id"], row["draft"]), name_key(row["draft"]["name"])),
    )
    return group_view(conn, gid)


class Join(Member):
    targetId: UUID


@router.post("/join", dependencies=[Depends(same_origin)])
def join(data: Join, conn: Database):
    """Add a version to the target's group, creating it if the target has none.

    The target may be a group's combined guide (as shown on its library card).
    """
    combined = conn.execute(
        "SELECT group_id FROM techniques WHERE id=%s AND kind='combined'",
        (data.targetId,),
    ).fetchone()
    if combined and combined["group_id"]:
        member = conn.execute(
            "SELECT id FROM techniques WHERE group_id=%s AND kind='version' ORDER BY id LIMIT 1",
            (combined["group_id"],),
        ).fetchone()
        if member:
            data = Join(techniqueId=data.techniqueId, targetId=member["id"])
    rows = {
        r["id"]: r
        for r in conn.execute(
            CURRENT_VERSIONS + " AND t.id = ANY(%s)",
            ([data.techniqueId, data.targetId],),
        ).fetchall()
    }
    if len(rows) != 2:
        raise HTTPException(404, "Choose two different versions")
    target = rows[data.targetId]
    technique = rows[data.techniqueId]
    if technique["draft"]["role"] != target["draft"]["role"]:
        raise HTTPException(
            409, "Only techniques with the same top or bottom role can be grouped."
        )
    gid = target["group_id"] or create_group(
        conn, target["draft"]["name"], target["draft"]["role"]
    )
    conn.execute(
        "UPDATE techniques SET group_id=%s WHERE id = ANY(%s)",
        (gid, [data.techniqueId, data.targetId]),
    )
    # Joining by hand overrides any earlier split, for both versions.
    for chosen in (technique, target):
        conn.execute(
            "DELETE FROM splits WHERE source=%s AND name_key=%s",
            (
                source_of(chosen["id"], chosen["draft"]),
                name_key(chosen["draft"]["name"]),
            ),
        )
    return group_view(conn, gid)


# --- Suggestions -------------------------------------------------------------------

SUGGEST_AT = 0.5


def units(conn):
    """Each group (by its versions) and each ungrouped version, with all its names."""
    rows = conn.execute(
        CURRENT_VERSIONS + " ORDER BY r.draft->>'name', t.id"
    ).fetchall()
    groups = {g["id"]: g for g in conn.execute("SELECT * FROM groups")}
    found: dict = {}
    for row in rows:
        unit = found.setdefault(
            row["group_id"] or row["id"],
            {
                "rep": row["id"],
                "group": row["group_id"],
                "role": row["draft"]["role"],
                "name": groups[row["group_id"]]["name"]
                if row["group_id"]
                else row["draft"]["name"],
                "names": [],
                "ids": [],
            },
        )
        unit["names"].append(row["draft"]["name"])
        unit["ids"].append(row["id"])
    return list(found.values())


def answered(conn, left: list[str], right: list[str]) -> bool:
    """Was this question answered before, under any of either side's names?"""
    combos = {tuple(sorted([name_key(x), name_key(y)])) for x in left for y in right}
    return any(
        conn.execute("SELECT 1 FROM pairs WHERE a=%s AND b=%s", combo).fetchone()
        for combo in combos
    )


def suggest(conn, new_ids=None) -> int:
    """Store suggestions for similar techniques (new ones only, or all). No Codex involved."""
    all_units = units(conn)
    new = {str(i) for i in new_ids} if new_ids is not None else None
    made = 0
    for i, left in enumerate(all_units):
        for right in all_units[i + 1 :]:
            if left["role"] != right["role"]:
                continue
            if new is not None:
                if any(str(x) in new for x in left["ids"]):
                    a, b = left, right
                elif any(str(x) in new for x in right["ids"]):
                    a, b = right, left
                else:
                    continue
            else:
                a, b = (
                    (left, right)
                    if len(left["ids"]) <= len(right["ids"])
                    else (right, left)
                )
            keys = {name_key(n) for n in a["names"]} & {name_key(n) for n in b["names"]}
            if keys:
                # The same name in two places: either split on purpose (never suggest),
                # or made before automatic grouping (suggest as a sure match).
                if conn.execute(
                    "SELECT 1 FROM splits WHERE name_key = ANY(%s)", (list(keys),)
                ).fetchone():
                    continue
                score = 1.0
            else:
                score = max(similar(x, y) for x in a["names"] for y in b["names"])
            if score < SUGGEST_AT or answered(
                conn, a["names"] + [a["name"]], b["names"] + [b["name"]]
            ):
                continue
            if conn.execute(
                """SELECT 1 FROM suggestions WHERE (technique_a=%s AND technique_b=%s)
                   OR (technique_a=%s AND technique_b=%s)""",
                (a["rep"], b["rep"], b["rep"], a["rep"]),
            ).fetchone():
                continue
            conn.execute(
                "INSERT INTO suggestions(technique_a, technique_b, score) VALUES (%s,%s,%s)",
                (a["rep"], b["rep"], score),
            )
            made += 1
    return made


suggestions = APIRouter(prefix="/api/suggestions")


def side(conn, technique_id, counts):
    row = conn.execute(CURRENT_VERSIONS + " AND t.id=%s", (technique_id,)).fetchone()
    gid = row["group_id"]
    name = row["draft"]["name"]
    if gid and counts.get(gid, 0) >= 2:
        name = conn.execute("SELECT name FROM groups WHERE id=%s", (gid,)).fetchone()[
            "name"
        ]
    return {
        "id": row["id"],
        "name": name,
        "groupId": gid,
        "versionCount": counts.get(gid, 1) if gid else 1,
        "instructor": source_of(row["id"], row["draft"]).split("|")[-1]
        if row["draft"].get("sources")
        else "",
    }


def suggestion_view(conn, row, counts):
    job = conn.execute(
        "SELECT status, ai FROM analyses WHERE kind='match' AND target_id=%s ORDER BY created_at DESC LIMIT 1",
        (row["id"],),
    ).fetchone()
    return {
        "id": row["id"],
        "a": side(conn, row["technique_a"], counts),
        "b": side(conn, row["technique_b"], counts),
        "score": round(row["score"], 2),
        "verdict": row["verdict"],
        "reason": row["reason"],
        "ai": job["ai"] if job else None,
        "asking": bool(
            job and job["status"] in ("waiting", "transcribing", "analyzing")
        ),
    }


@suggestions.get("")
def list_suggestions(conn: Database):
    counts = version_counts(conn)
    rows = conn.execute(
        "SELECT * FROM suggestions WHERE status='open' ORDER BY score DESC, created_at"
    ).fetchall()
    shown, seen = [], set()
    for view in (suggestion_view(conn, r, counts) for r in rows):
        pair = unit_pair(view)
        # Grouping can make a suggestion moot, or turn two into the same question.
        if pair[0] == pair[1] or pair in seen:
            continue
        seen.add(pair)
        shown.append(view)
    return shown


def unit_key(side_view):
    return str(side_view["groupId"] or side_view["id"])


def unit_pair(view):
    return tuple(sorted([unit_key(view["a"]), unit_key(view["b"])]))


def close_same_question(conn, row, status):
    """Answer every open suggestion that now asks about the same two groups or techniques."""
    counts = version_counts(conn)
    target = unit_pair(suggestion_view(conn, row, counts))
    for other in conn.execute(
        "SELECT * FROM suggestions WHERE status='open'"
    ).fetchall():
        if unit_pair(suggestion_view(conn, other, counts)) == target:
            conn.execute(
                "UPDATE suggestions SET status=%s WHERE id=%s", (status, other["id"])
            )


def open_suggestion(conn, sid):
    row = conn.execute(
        "SELECT * FROM suggestions WHERE id=%s AND status='open'", (sid,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Unknown or answered suggestion")
    return row


def names_of_unit(conn, technique_id) -> list[str]:
    """A technique's name, plus its group's name and its group mates' names."""
    row = conn.execute(CURRENT_VERSIONS + " AND t.id=%s", (technique_id,)).fetchone()
    if not row:
        return []
    if not row["group_id"]:
        return [row["draft"]["name"]]
    mates = conn.execute(
        CURRENT_VERSIONS + " AND t.group_id=%s", (row["group_id"],)
    ).fetchall()
    group = conn.execute(
        "SELECT name FROM groups WHERE id=%s", (row["group_id"],)
    ).fetchone()
    return [group["name"], *(m["draft"]["name"] for m in mates)]


def remember(conn, row, answer):
    for x in names_of_unit(conn, row["technique_a"]):
        for y in names_of_unit(conn, row["technique_b"]):
            low, high = sorted([name_key(x), name_key(y)])
            conn.execute(
                """INSERT INTO pairs VALUES (%s,%s,%s)
                   ON CONFLICT (a,b) DO UPDATE SET answer=excluded.answer""",
                (low, high, answer),
            )


@suggestions.post("/{sid}/same", dependencies=[Depends(same_origin)])
def same(sid: UUID, conn: Database):
    row = open_suggestion(conn, sid)
    close_same_question(conn, row, "accepted")
    view = join(Join(techniqueId=row["technique_a"], targetId=row["technique_b"]), conn)
    remember(conn, row, "same")
    return view


@suggestions.post("/{sid}/different", dependencies=[Depends(same_origin)])
def different(sid: UUID, conn: Database):
    row = open_suggestion(conn, sid)
    close_same_question(conn, row, "dismissed")
    remember(conn, row, "different")
    return {"ok": True}


@suggestions.post("/find", dependencies=[Depends(same_origin)])
def find(conn: Database):
    return {"found": suggest(conn)}


class Ask(BaseModel, extra="forbid"):
    ai: Ai = "codex"


NO_CHOICE = Ask()


@suggestions.post("/{sid}/ask", status_code=202, dependencies=[Depends(same_origin)])
def ask(sid: UUID, conn: Database, data: Ask = NO_CHOICE):
    """Ask the chosen AI whether the two are the same technique (text only)."""
    from .combine import queue_match

    return queue_match(conn, open_suggestion(conn, sid), data.ai)
