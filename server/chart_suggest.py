"""Suggested flow chart boxes and arrows, written by Codex from an instructional's text.

Guides, existing boxes, parts and transcript segments are labeled G1, B1, P1 and S1 for Codex.
Its answer may only refer to those labels; anything else is dropped with a reason.
"""

import hashlib
import json
import unicodedata
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from . import media
from .ai import Ai
from .analysis import ACTIVE
from .combine import finish
from .combine_guides import exclusion
from .db import Database
from .grouping import CURRENT_VERSIONS
from .instructionals import (
    ROW_GAP,
    ArrowKind,
    BoxKind,
    box_keys,
    guides_for,
    locked,
    sync_guides,
    touch,
    write,
)
from .privacy import effective_mode

router = APIRouter(prefix="/api/instructionals")
MAX_CHARS = 60_000  # transcript per call
MAX_CALLS = 20
LAYER_GAP = 280
MAX_EVIDENCE = 5
LOCAL_ONLY = "its video is set to local only"


def video_reason(conn, root, video_id: str, name: str) -> str | None:
    """Why this video's text may not be sent, or None."""
    if effective_mode(conn, name)[0] == "local-only":
        return LOCAL_ONLY
    # A moved file takes its new folder's privacy setting, which we cannot look up.
    if media.original(root, name, video_id) is None:
        return "its video was moved or changed"
    return None


def transcript_of(conn, part) -> list[dict]:
    """Stored segments that start inside the part; a newer analysis wins where they overlap."""
    sources = conn.execute(
        """SELECT start_ms, end_ms, transcript AS segments FROM analyses
        WHERE video_id=%s AND kind='section' AND transcript IS NOT NULL
        AND start_ms<%s AND end_ms>%s ORDER BY created_at DESC""",
        (part["video_id"], part["end_ms"], part["start_ms"]),
    ).fetchall()
    sources += conn.execute(
        """SELECT 0 AS start_ms, duration_ms AS end_ms, segments FROM transcripts
        WHERE video_id=%s""",
        (part["video_id"],),
    ).fetchall()
    found, covered = [], []
    for source in sources:
        for s in source["segments"]:
            at = s["startMs"]
            if (
                part["start_ms"] <= at < part["end_ms"]
                and source["start_ms"] <= at < source["end_ms"]
                and not any(a <= at < b for a, b in covered)
                and s["text"].strip()
            ):
                found.append(
                    {
                        "startMs": at,
                        "endMs": min(max(s["endMs"], at), part["end_ms"]),
                        "text": " ".join(s["text"].split()),
                    }
                )
        covered.append((source["start_ms"], source["end_ms"]))
    return sorted(found, key=lambda s: s["startMs"])


def guide_choices(conn, key: UUID, include_own: bool) -> list[dict]:
    choices = []
    for guide in guides_for(conn, key):
        row = conn.execute(CURRENT_VERSIONS + " AND t.id=%s", (guide["id"],)).fetchone()
        # A combined guide may contain text from a local-only version, so it is not sent.
        reason = exclusion(conn, row, include_own) if row else "it is a combined guide"
        if row and row["origin"] == "owner" and not include_own:
            reason = (
                "you wrote it (tick “Include techniques I wrote myself” to send it)"
            )
        cues = [s["cue"] for s in row["draft"]["steps"]][:30] if row else []
        choices.append({**guide, "reason": reason, "cues": cues})
    return choices


def gather(conn, root, key: UUID, include_own: bool):
    """Everything that could be sent now, with the reason for each thing left out."""
    instructional = conn.execute(
        "SELECT name, instructor FROM instructionals WHERE id=%s", (key,)
    ).fetchone()
    if not instructional:
        raise HTTPException(404, "Unknown instructional")
    sync_guides(conn, key)
    parts, seen = [], set()
    for part in conn.execute(
        "SELECT * FROM instructional_parts WHERE instructional_id=%s ORDER BY position",
        (key,),
    ).fetchall():
        reason = video_reason(conn, root, part["video_id"], part["name"])
        segments = [] if reason else transcript_of(conn, part)
        if not reason and not segments:
            reason = "not analyzed yet"
        fresh = [s for s in segments if (part["video_id"], s["startMs"]) not in seen]
        seen.update((part["video_id"], s["startMs"]) for s in fresh)
        parts.append({"row": part, "reason": reason, "segments": fresh})
    return instructional, parts, guide_choices(conn, key, include_own)


def batches(parts) -> list[list[dict]]:
    """Split the transcript into calls, between parts where possible."""
    calls, current, size = [], [], 0
    for part in parts:
        length = sum(len(s["text"]) for s in part["segments"])
        if current and size + length > MAX_CHARS:
            calls.append(current)
            current, size = [], 0
        chunk = []
        for segment in part["segments"]:
            if (chunk or current) and size + len(segment["text"]) > MAX_CHARS:
                calls.append([*current, {**part, "segments": chunk}])
                current, chunk, size = [], [], 0
            chunk.append(segment)
            size += len(segment["text"])
        if chunk:
            current.append({**part, "segments": chunk})
    return [*calls, current] if current else calls


def digest(instructional, calls, guides) -> str:
    """Identifies exactly what was shown, so confirming can never send something else."""
    content = [
        instructional["name"],
        instructional["instructor"],
        [
            [[str(p["row"]["id"]), p["row"]["title"], p["segments"]] for p in call]
            for call in calls
        ],
        [
            [str(g["id"]), g["name"], g["position"], g["role"], g["cues"]]
            for g in guides
            if not g["reason"]
        ],
    ]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()


class Options(BaseModel, extra="forbid"):
    includeOwn: bool = False


class Confirmed(Options):
    digest: str
    ai: Ai = "codex"


@router.post("/{key}/suggest/preview", dependencies=write)
def preview(key: UUID, options: Options, request: Request, conn: Database):
    root = request.app.state.media_root
    instructional, parts, guides = gather(conn, root, key, options.includeOwn)
    calls = batches(parts)
    return preview_of((instructional, parts, guides), len(calls), MAX_CALLS, calls)


def preview_of(found, calls: int, most: int, content) -> dict:
    instructional, parts, guides = found
    return {
        "calls": calls,
        "maxCalls": most,
        "words": sum(len(s["text"].split()) for p in parts for s in p["segments"]),
        "parts": [
            {
                "id": p["row"]["id"],
                "title": p["row"]["title"],
                "name": p["row"]["name"],
                "reason": p["reason"],
            }
            for p in parts
        ],
        "guides": [
            {"id": g["id"], "name": g["name"], "reason": g["reason"]} for g in guides
        ],
        "digest": digest(instructional, content, guides),
    }


def latest_run(conn, kind: str, key: UUID) -> list:
    return conn.execute(
        """SELECT id, status, error, ai FROM analyses WHERE kind=%s AND target_id=%s
        AND payload->>'run' = (SELECT payload->>'run' FROM analyses
            WHERE kind=%s AND target_id=%s ORDER BY created_at DESC LIMIT 1)
        ORDER BY created_at""",
        (kind, key, kind, key),
    ).fetchall()


def label_parts(parts, number: int = 0):
    """Parts as sent, with segments numbered on from the given number."""
    labeled = []
    for i, part in enumerate(parts, 1):
        segments = []
        for s in part["segments"]:
            number += 1
            segments.append({"label": f"S{number}", **s})
        row = part["row"]
        labeled.append(
            {
                "label": f"P{i}",
                "partId": str(row["id"]),
                "videoId": row["video_id"],
                "name": row["name"],
                "title": row["title"],
                "segments": segments,
            }
        )
    return labeled, number


def label_guides(guides) -> list[dict]:
    return [
        {
            "label": f"G{i}",
            "techniqueId": str(g["id"]),
            **{k: g[k] for k in ("name", "position", "role", "cues")},
        }
        for i, g in enumerate((g for g in guides if not g["reason"]), 1)
    ]


@router.post("/{key}/suggest", status_code=202, dependencies=write)
def suggest(key: UUID, options: Confirmed, request: Request, conn: Database):
    locked(conn, key)  # so a double submit cannot queue two runs
    if job_state(latest_run(conn, "chart", key))["active"]:
        raise HTTPException(409, "Suggestions are already being written.")
    root = request.app.state.media_root
    instructional, parts, guides = gather(conn, root, key, options.includeOwn)
    calls = batches(parts)
    if not calls:
        raise HTTPException(409, "No part has a transcript that may be sent.")
    if len(calls) > MAX_CALLS:
        raise HTTPException(409, "This is too much text. Remove some parts first.")
    if digest(instructional, calls, guides) != options.digest:
        raise HTTPException(
            409, "What would be sent has changed. Open Suggest links again."
        )
    run, number = str(uuid4()), 0
    for call in calls:
        labeled, number = label_parts(call, number)
        payload = {
            "run": run,
            "includeOwn": options.includeOwn,
            "name": instructional["name"],
            "instructor": instructional["instructor"],
            "parts": labeled,
            "guides": label_guides(guides),
            "boxes": [],
        }
        conn.execute(
            """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,kind,status,payload,target_id,ai)
            VALUES ('',%s,0,0,'transcript-only','chart','waiting',%s,%s,%s)""",
            (f"Flow chart: {instructional['name']}", Jsonb(payload), key, options.ai),
        )
    return {"calls": len(calls)}


@router.get("/{key}/suggest")
def state(key: UUID, conn: Database):
    if not conn.execute("SELECT 1 FROM instructionals WHERE id=%s", (key,)).fetchone():
        raise HTTPException(404, "Unknown instructional")
    return job_state(latest_run(conn, "chart", key))


def job_state(jobs) -> dict:
    errors = list(dict.fromkeys(j["error"] for j in jobs if j["error"]))
    return {
        "active": any(j["status"] in ACTIVE for j in jobs),
        "done": sum(j["status"] == "done" for j in jobs),
        "total": len(jobs),
        "failed": sum(j["status"] in ("failed", "blocked") for j in jobs),
        "canceled": sum(j["status"] == "canceled" for j in jobs),
        "error": " ".join(errors) or None,
        "ai": jobs[0]["ai"] if jobs else None,
    }


@router.post("/{key}/suggest/cancel", status_code=204, dependencies=write)
def cancel(key: UUID, conn: Database):
    cancel_jobs(conn, "chart", key)
    return Response(status_code=204)


def cancel_jobs(conn, kind: str, key: UUID):
    conn.execute(
        """UPDATE analyses SET status='canceled', lease_until=NULL
        WHERE kind=%s AND target_id=%s AND status = ANY(%s)""",
        (kind, key, list(ACTIVE)),
    )


def recheck(conn, root, row):
    """The parts and guides that may still be sent, with the allowed guides' ids; or None."""
    key, payload = row["target_id"], row["payload"]
    parts = {
        str(p["id"]): p
        for p in conn.execute(
            "SELECT * FROM instructional_parts WHERE instructional_id=%s", (key,)
        )
    }
    kept = []
    for part in payload["parts"]:
        now = parts.get(part["partId"])
        if not now or video_reason(conn, root, now["video_id"], now["name"]):
            continue
        segments = [
            s
            for s in part["segments"]
            if now["start_ms"] <= s["startMs"] < now["end_ms"]
        ]
        if segments:
            kept.append({**part, "segments": segments})
    if not kept:
        return None
    allowed = {
        str(g["id"])
        for g in guide_choices(conn, key, payload["includeOwn"])
        if not g["reason"]
    }
    guides = [g for g in payload["guides"] if g["techniqueId"] in allowed]
    return kept, guides, allowed


def claim_payload(conn, root, row) -> dict | None:
    """What may be sent now: privacy, parts, guides and boxes are all looked up again."""
    checked = recheck(conn, root, row)
    if not checked:
        return None
    kept, guides, allowed = checked
    key, payload = row["target_id"], row["payload"]
    by_guide = {g["techniqueId"]: g["label"] for g in guides}
    boxes = []
    for box in conn.execute(
        "SELECT * FROM instructional_boxes WHERE instructional_id=%s ORDER BY created_at, id",
        (key,),
    ).fetchall():
        linked = str(box["technique_id"]) if box["technique_id"] else ""
        private = any(
            video_reason(conn, root, e["videoId"], e["name"])
            for e in box["evidence"]
            if "videoId" in e
        )
        if private or (linked and linked not in allowed):
            continue
        boxes.append(
            {
                "label": f"B{len(boxes) + 1}",
                "id": str(box["id"]),
                "kind": box["kind"],
                "text": box["label"],
                "guide": by_guide.get(linked, ""),
            }
        )
    payload = {**payload, "parts": kept, "guides": guides, "boxes": boxes}
    conn.execute(
        "UPDATE analyses SET payload=%s WHERE id=%s", (Jsonb(payload), row["id"])
    )
    return payload


class AIBox(BaseModel, extra="forbid"):
    ref: str
    kind: BoxKind
    label: str
    guide: str
    evidence: list[str]


class AIArrow(BaseModel, extra="forbid"):
    from_: str = Field(alias="from")
    to: str
    kind: ArrowKind
    label: str
    evidence: list[str]


class AIChart(BaseModel, extra="forbid"):
    boxes: list[AIBox] = Field(max_length=80)
    arrows: list[AIArrow] = Field(max_length=160)


def clean(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).replace("\0", "").split())[:200]


def sources_of(payload) -> dict:
    """What each label Codex may cite stands for."""
    segments = {
        s["label"]: {
            "videoId": p["videoId"],
            "name": p["name"],
            "startMs": s["startMs"],
            "endMs": s["endMs"],
        }
        for p in payload["parts"]
        for s in p["segments"]
    }
    guides = {
        g["label"]: {"techniqueId": g["techniqueId"], "name": g["name"]}
        for g in payload["guides"]
    }
    return segments | guides


def accept_chart(conn, row, data):
    try:
        answer = AIChart.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "result"
        reason = f"AI output rejected: {where}: {first['msg']}"[:300]
        finish(conn, row["id"], "failed", reason)
        return {"ok": False}
    key, payload = row["target_id"], row["payload"]
    if not conn.execute(
        "SELECT 1 FROM instructionals WHERE id=%s FOR UPDATE", (key,)
    ).fetchone():
        finish(conn, row["id"], "canceled", "The instructional was deleted.")
        return {"ok": False}
    guides = {}
    for g in payload["guides"]:
        # A guide deleted while Codex was writing is simply unknown.
        if conn.execute(
            "SELECT 1 FROM techniques WHERE id=%s", (g["techniqueId"],)
        ).fetchone():
            guides[g["label"]] = g
    sources = sources_of({**payload, "guides": list(guides.values())})
    rejected = {
        r["key"]
        for r in conn.execute(
            "SELECT key FROM instructional_rejections WHERE instructional_id=%s", (key,)
        )
    }
    existing = conn.execute(
        "SELECT * FROM instructional_boxes WHERE instructional_id=%s ORDER BY created_at, id",
        (key,),
    ).fetchall()
    known: dict[str, tuple] = {}  # key -> (box id, linked guide)
    for b in existing:
        for k in {*box_keys(b["label"], b["technique_id"]), *b["suggested_keys"]}:
            known.setdefault(k, (b["id"], b["technique_id"] and str(b["technique_id"])))
    alive = {str(b["id"]) for b in existing}
    refs = {b["label"]: UUID(b["id"]) for b in payload["boxes"] if b["id"] in alive}
    notes, added = [], []

    def cited(labels):
        found = [sources[e] for e in dict.fromkeys(labels) if e in sources]
        return found[:MAX_EVIDENCE]

    for item in answer.boxes:
        guide = guides.get(item.guide) if item.guide else None
        label = clean(guide["name"] if guide else item.label)
        evidence = cited(item.evidence)
        if not label or item.ref in refs or (item.guide and not guide) or not evidence:
            notes.append(f"box “{label or 'blank'}” could not be traced")
            continue
        technique = guide["techniqueId"] if guide else None
        keys = box_keys(label, technique)
        match = None
        for k in keys:
            hit = known.get(k)
            # Two different guides may share a name; they are still different boxes.
            if hit and not (
                k.startswith("label:") and technique and hit[1] not in (None, technique)
            ):
                match = hit[0]
                break
        if match:
            refs[item.ref] = match
            continue
        if keys[0] in rejected:
            continue  # the owner removed it before
        made = conn.execute(
            """INSERT INTO instructional_boxes(instructional_id,kind,label,technique_id,status,
            evidence,suggested_keys) VALUES (%s,%s,%s,%s,'suggested',%s,%s) RETURNING id""",
            (
                key,
                "technique" if guide else item.kind,
                label,
                technique,
                Jsonb(evidence),
                keys,
            ),
        ).fetchone()["id"]
        refs[item.ref] = made
        added.append(made)
        for k in keys:
            known.setdefault(k, (made, technique))
    joined = {
        (a["from_box"], a["to_box"])
        for a in conn.execute(
            "SELECT from_box, to_box FROM instructional_arrows WHERE instructional_id=%s",
            (key,),
        )
    }
    drawn = []
    for item in answer.arrows:
        source, target = refs.get(item.from_), refs.get(item.to)
        if not source or not target or source == target:
            continue  # an end was dropped, rejected or unknown
        evidence = cited(item.evidence)
        if not evidence:
            notes.append(f"an arrow ({item.kind}) could not be traced")
            continue
        if (source, target) in joined or f"arrow:{source}>{target}" in rejected:
            continue
        joined.add((source, target))
        conn.execute(
            """INSERT INTO instructional_arrows(instructional_id,from_box,to_box,kind,label,
            status,evidence) VALUES (%s,%s,%s,%s,%s,'suggested',%s)""",
            (key, source, target, item.kind, clean(item.label), Jsonb(evidence)),
        )
        drawn.append((source, target))
    place(conn, added, drawn, existing)
    if added or drawn:
        touch(conn, key)
    summary = f"Left out: {'; '.join(notes)}." if notes else ""
    if not added and not drawn:
        summary = f"No new suggestions. {summary}".strip()
    finish(conn, row["id"], "done", summary[:300] or None)
    return {"ok": True}


def place(conn, added, drawn, existing):
    """Lay new boxes out left to right below the chart; nothing already placed moves."""
    depth = dict.fromkeys(added, 0)
    for _ in added:  # enough rounds for the longest path, and it also ends on a cycle
        for source, target in drawn:
            if source in depth and target in depth:
                depth[target] = min(
                    max(depth[target], depth[source] + 1), len(added) - 1
                )
    top = max((b["y"] for b in existing), default=-ROW_GAP) + ROW_GAP
    rows: dict[int, int] = {}
    for box in added:
        layer = depth[box]
        row = rows.get(layer, 0)
        rows[layer] = row + 1
        conn.execute(
            "UPDATE instructional_boxes SET x=%s, y=%s WHERE id=%s",
            (layer * LAYER_GAP, top + row * ROW_GAP, box),
        )
