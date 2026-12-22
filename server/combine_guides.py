"""Writing combined guides from a group's versions, with Codex, text only.

Versions are labeled V1, V2, ... for Codex. Its answer refers to version steps as
{version, step}; the server pins them to (techniqueId, revision, stepIndex), copies
the referenced step's still and loop, and derives teachers from the versions.
"""

from collections import Counter
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from .ai import Ai
from .db import Database, append_revision
from .editing import same_origin
from .grouping import CURRENT_VERSIONS, group_view
from .models import Citation, Draft, Ref, Source, Step, Variation
from .privacy import effective_mode

router = APIRouter(prefix="/api/groups")
MIN_VERSIONS = 2


def video_path(conn, technique_id) -> str | None:
    row = conn.execute(
        """SELECT name FROM video_runs WHERE %s = ANY(drafts)
           UNION ALL SELECT name FROM analyses WHERE %s = ANY(drafts) LIMIT 1""",
        (technique_id, technique_id),
    ).fetchone()
    return row["name"] if row else None


def teacher_labels(rows) -> dict:
    """Instructor (or video) per version; repeated instructors get their video added."""
    base = {}
    for row in rows:
        sources = row["draft"].get("sources") or []
        instructor = sources[0]["instructor"].strip() if sources else ""
        title = sources[0]["title"] if sources else ""
        base[row["id"]] = (instructor or title or "Your guide", title)
    counts = Counter(label for label, _ in base.values())
    return {
        tid: f"{label} · {title}" if counts[label] > 1 and title else label
        for tid, (label, title) in base.items()
    }


def exclusion(conn, row, include_own: bool) -> str | None:
    if row["origin"] == "owner" and not include_own:
        return "your own guide (tick “Include my own guides” to send it)"
    path = video_path(conn, row["id"])
    if path and effective_mode(conn, path)[0] == "local-only":
        return "its video is set to local only"
    return None


def candidates(conn, gid, include_own: bool):
    rows = conn.execute(CURRENT_VERSIONS + " AND t.group_id=%s", (gid,)).fetchall()
    labels = teacher_labels(rows)
    found = [
        {
            "row": r,
            "teacher": labels[r["id"]],
            "excluded": exclusion(conn, r, include_own),
        }
        for r in rows
    ]
    return sorted(found, key=lambda c: (c["teacher"].casefold(), str(c["row"]["id"])))


class Options(BaseModel):
    includeOwn: bool = False


@router.post("/{gid}/combine/preview", dependencies=[Depends(same_origin)])
def preview(gid: UUID, options: Options, conn: Database):
    found = candidates(conn, gid, options.includeOwn)
    return {
        "versions": [
            {
                "id": c["row"]["id"],
                "name": c["row"]["draft"]["name"],
                "teacher": c["teacher"],
                "origin": c["row"]["origin"],
                "included": c["excluded"] is None,
                "reason": c["excluded"],
            }
            for c in found
        ],
        "calls": 1,
    }


def version_payload(candidate) -> dict:
    row, draft = candidate["row"], candidate["row"]["draft"]
    return {
        "techniqueId": str(row["id"]),
        "revision": row["revision"],
        "teacher": candidate["teacher"],
        "origin": row["origin"],
        "name": draft["name"],
        "position": draft["position"],
        "role": draft["role"],
        "tags": draft["tags"],
        "steps": [
            {
                "cue": s["cue"],
                "detail": s.get("detail", ""),
                "uncertain": s.get("uncertain", []),
            }
            for s in draft["steps"]
        ],
    }


def label(versions):
    return [{**v, "label": f"V{i}"} for i, v in enumerate(versions, 1)]


class Confirmed(Options):
    ai: Ai = "codex"


@router.post("/{gid}/combine", status_code=202, dependencies=[Depends(same_origin)])
def combine(gid: UUID, options: Confirmed, conn: Database):
    # Lock the group so a double submit cannot queue two guides.
    conn.execute("SELECT 1 FROM groups WHERE id=%s FOR UPDATE", (gid,))
    group = group_view(conn, gid)
    if group["writing"]:
        raise HTTPException(409, "A combined guide is already being written.")
    found = candidates(conn, gid, options.includeOwn)
    included = [c for c in found if not c["excluded"]]
    if len(included) < MIN_VERSIONS:
        raise HTTPException(409, "At least two versions must be allowed to be sent.")
    from .combine import queue_job

    payload = {
        "groupId": str(gid),
        "name": group["name"],
        "includeOwn": options.includeOwn,
        "versions": label([version_payload(c) for c in included]),
        # Every version in the group now, sent or not: later additions make it stale.
        "seen": {str(c["row"]["id"]): c["row"]["revision"] for c in found},
    }
    return queue_job(conn, "combine", payload, gid, options.ai)


def claim_payload(conn, row):
    """The payload to send now; versions no longer allowed are dropped and relabeled."""
    payload = row["payload"]
    if row["kind"] == "match":
        # Ask Codex only while neither technique's video is set to local only.
        for technique_id in payload.get("ids", []):
            current = conn.execute(
                CURRENT_VERSIONS + " AND t.id=%s", (technique_id,)
            ).fetchone()
            if not current or exclusion(conn, current, include_own=True):
                return None
        return payload
    if row["kind"] != "combine":
        return payload
    allowed = []
    for version in payload["versions"]:
        current = conn.execute(
            CURRENT_VERSIONS + " AND t.id=%s", (version["techniqueId"],)
        ).fetchone()
        if current and exclusion(conn, current, payload["includeOwn"]) is None:
            allowed.append(version)
    if len(allowed) < MIN_VERSIONS:
        return None
    payload = {**payload, "versions": label(allowed)}
    conn.execute(
        "UPDATE analyses SET payload=%s WHERE id=%s", (Jsonb(payload), row["id"])
    )
    return payload


class AIRef(BaseModel, extra="forbid"):
    version: str
    step: int


class AIVariation(BaseModel, extra="forbid"):
    version: str
    text: str
    basedOn: list[AIRef]


class AIStep(BaseModel, extra="forbid"):
    cue: str
    detail: str
    basedOn: list[AIRef]
    uncertain: list[str]
    variations: list[AIVariation] = Field(max_length=10)


class AICombined(BaseModel, extra="forbid"):
    steps: list[AIStep] = Field(max_length=40)


def accept_combined(conn, row, data):
    from .combine import finish

    try:
        answer = AICombined.model_validate(data)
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
    payload = row["payload"]
    versions = {v["label"]: v for v in payload["versions"]}
    # The pinned revisions' steps, for stills, loops and citations.
    pinned = {}
    for label, v in versions.items():
        # A version deleted meanwhile (for example by Analyze again) is simply missing.
        found = conn.execute(
            "SELECT draft FROM revisions WHERE technique_id=%s AND revision=%s",
            (v["techniqueId"], v["revision"]),
        ).fetchone()
        if found:
            pinned[label] = found["draft"]
    source_ids = {label: f"v{i}" for i, label in enumerate(versions, 1)}
    notes = []

    def resolve(refs):
        valid = []
        for ref in refs:
            draft = pinned.get(ref.version)
            if draft is None or not 1 <= ref.step <= len(draft["steps"]):
                notes.append(f"unknown reference {ref.version} step {ref.step}")
                continue
            valid.append((ref.version, ref.step - 1))
        return valid

    def citations(found):
        cited = []
        for label, index in found:
            for c in pinned[label]["steps"][index].get("citations", []):
                cited.append(
                    Citation(
                        sourceId=source_ids[label],
                        startMs=c["startMs"],
                        endMs=c["endMs"],
                    )
                )
        return cited

    def ref_model(label, index):
        v = versions[label]
        return Ref(
            techniqueId=v["techniqueId"], revision=v["revision"], stepIndex=index
        )

    def excerpt(found):
        for label, index in found:
            if pinned[label]["steps"][index].get("excerptId"):
                return pinned[label]["steps"][index]["excerptId"]
        return None

    used = set()
    steps = []
    for number, step in enumerate(answer.steps, 1):
        found = resolve(step.basedOn)
        if not found or not step.cue.strip():
            notes.append(
                f"step {number} ({step.cue.strip() or 'blank'}) could not be traced to a version"
            )
            continue
        variations = []
        for variation in step.variations:
            refs = resolve(variation.basedOn)
            if (
                not refs
                or variation.version not in versions
                or not variation.text.strip()
            ):
                notes.append(
                    f"a variation of step {number} could not be traced to a version"
                )
                continue
            used.update(label for label, _ in refs)
            variations.append(
                Variation(
                    label=versions[variation.version]["teacher"],
                    text=variation.text.strip()[:2000],
                    basedOn=[ref_model(*r) for r in refs],
                    excerptId=excerpt(refs),
                )
            )
        used.update(label for label, _ in found)
        teachers = list(dict.fromkeys(versions[label]["teacher"] for label, _ in found))
        steps.append(
            Step(
                cue=step.cue.strip()[:300],
                detail=step.detail.strip()[:2000],
                excerptId=excerpt(found),
                citations=citations(found),
                uncertain=[q.strip()[:200] for q in step.uncertain if q.strip()][:10],
                basedOn=[ref_model(*r) for r in found],
                teachers=teachers,
                variations=variations,
            )
        )
    if not steps:
        finish(
            conn,
            row["id"],
            "failed",
            "AI output rejected: no step could be traced to a version",
        )
        return {"ok": False}
    sources = []
    for label in versions:
        if label not in used:
            continue
        original = (pinned[label].get("sources") or [{}])[0]
        sources.append(
            Source(
                id=source_ids[label],
                title=original.get("title") or versions[label]["name"],
                instructor=original.get("instructor", ""),
                notes=f"Version: {versions[label]['teacher']}",
            )
        )
    positions = Counter(v["position"] for v in versions.values())
    draft = Draft(
        name=payload["name"],
        position=positions.most_common(1)[0][0],
        role=next(iter(versions.values()))["role"],
        tags=list(dict.fromkeys(t for v in versions.values() for t in v["tags"])),
        steps=steps,
        sources=sources,
    )
    written = payload.get("seen") or {
        v["techniqueId"]: v["revision"] for v in versions.values()
    }
    gid = UUID(payload["groupId"])
    conn.execute("SELECT 1 FROM groups WHERE id=%s FOR UPDATE", (gid,))
    existing = conn.execute(
        "SELECT id, revision FROM techniques WHERE group_id=%s AND kind='combined' FOR UPDATE",
        (gid,),
    ).fetchone()
    if existing:
        key, revision = existing["id"], existing["revision"] + 1
        append_revision(conn, key, revision, draft)
        conn.execute(
            """UPDATE techniques SET revision=%s, status='ai-generated', written_from=%s
               WHERE id=%s""",
            (revision, Jsonb(written), key),
        )
    else:
        key = uuid4()
        conn.execute(
            """INSERT INTO techniques(id, status, origin, kind, group_id, written_from)
               VALUES (%s, 'ai-generated', 'analysis', 'combined', %s, %s)""",
            (key, gid, Jsonb(written)),
        )
        append_revision(conn, key, 1, draft)
    finish(conn, row["id"], "done", "; ".join(notes)[:300] or None)
    conn.execute("UPDATE analyses SET drafts=%s WHERE id=%s", ([key], row["id"]))
    return {"ok": True, "combinedId": str(key)}
