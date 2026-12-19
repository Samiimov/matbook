"""Local-only chapter queue and catalog. No analysis or runner dependencies."""

import json
import subprocess
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints

from . import cards, media
from .db import Database
from .editing import same_origin

router = APIRouter(prefix="/api/indexing")
write = [Depends(same_origin)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
VideoId = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Targets(BaseModel):
    ids: list[VideoId] = Field(min_length=1)


class Selection(Targets):
    again: bool = False
    profile: Name | None = None
    version: int | None = None


@router.post("", dependencies=write, status_code=202)
def enqueue(data: Selection, request: Request, conn: Database):
    root = request.app.state.media_root
    sources = media.catalog(root)
    ids = list(dict.fromkeys(data.ids))
    if not sources.keys() >= set(ids):
        raise HTTPException(409, "Source missing or changed. Refresh the selection.")
    examples = []
    if data.profile:
        profile = conn.execute(
            "SELECT examples FROM chapter_profiles WHERE name=%s AND version=%s",
            (data.profile, data.version),
        ).fetchone()
        if not profile:
            raise HTTPException(409, "Profile changed. Refresh the selection.")
        examples = profile["examples"]
    queued = 0
    for key in sorted(ids, key=lambda x: sources[x]):
        queued += conn.execute(
            """INSERT INTO chapter_indexes(video_id,name,profile,examples)
            VALUES (%s,%s,%s,%s) ON CONFLICT(video_id) DO UPDATE SET
            status='queued', stage='', error=NULL, attempt=gen_random_uuid(), queued_at=clock_timestamp(),
            profile=excluded.profile, examples=excluded.examples
            WHERE chapter_indexes.status NOT IN ('running','queued','paused')
            AND (chapter_indexes.revision=0 OR %s)""",
            (
                key,
                str(sources[key].relative_to(root)),
                data.profile,
                Jsonb(examples),
                data.again,
            ),
        ).rowcount
    return {"queued": queued}


@router.get("")
def listing(conn: Database, q: str = ""):
    return conn.execute(
        """SELECT video_id AS id, name, status, stage, error, duration_ms AS "durationMs",
        revision, chapters, edited, review, profile, candidates FROM chapter_indexes
        WHERE POSITION(lower(%s) IN lower(name)) > 0 OR EXISTS (
            SELECT FROM jsonb_array_elements(chapters) c WHERE POSITION(lower(%s) IN lower(c->>'title')) > 0)
        ORDER BY queued_at, name""",
        (q.strip(), q.strip()),
    ).fetchall()


@router.get("/{key}/image/{start}")
def thumbnail(key: str, start: int, conn: Database):
    row = conn.execute(
        "SELECT jpeg FROM chapter_images WHERE video_id=%s AND start_ms=%s",
        (key, start),
    ).fetchone()
    if not row:
        raise HTTPException(404, "No thumbnail")
    return Response(
        row["jpeg"],
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


class Marker(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    startMs: int = Field(ge=0, strict=True)


class Edit(BaseModel):
    revision: int
    chapters: list[Marker] = Field(min_length=1)


@router.put("/{key}", dependencies=write)
def save(key: str, data: Edit, conn: Database):
    row = conn.execute(
        "SELECT * FROM chapter_indexes WHERE video_id=%s FOR UPDATE", (key,)
    ).fetchone()
    if not row or not row["duration_ms"] or row["revision"] != data.revision:
        raise HTTPException(409, "Chapter list changed. Reload before saving.")
    original = {c["startMs"]: c for c in row["candidates"]}
    chapters = []
    for marker in data.chapters:
        at = marker.startMs
        if (
            not marker.title.strip()
            or at >= row["duration_ms"]
            or (not chapters and at != 0)
            or (chapters and at <= chapters[-1]["startMs"])
        ):
            raise HTTPException(
                422,
                "Start at zero, use increasing times within the video and name each chapter.",
            )
        item = original.get(at, {})
        chapters.append(
            {**item, "startMs": at, "title": marker.title.strip(), "origin": "Owner"}
        )
    conn.execute(
        """UPDATE chapter_indexes SET chapters=%s, edited=true, review=false,
                    revision=revision+1 WHERE video_id=%s""",
        (Jsonb(chapters), key),
    )
    return {"revision": data.revision + 1}


@router.get("/profiles")
def profiles(conn: Database):
    return conn.execute("""SELECT name, version, jsonb_array_length(examples) AS count
                           FROM chapter_profiles ORDER BY name""").fetchall()


class Example(BaseModel):
    name: Name
    startMs: int = Field(ge=0)
    positive: bool
    revision: int


# Each half-second sample retains a compact subset of the detector's margin values.
SIGNATURE_SIZE = len(cards.signature(bytes(cards.WIDTH * cards.CROP_HEIGHT))[::8])


@router.post("/profiles/{key}", dependencies=write)
def train(key: str, data: Example, conn: Database):
    row = conn.execute(
        """SELECT duration_ms, signatures FROM chapter_indexes
                           WHERE video_id=%s AND revision=%s""",
        (key, data.revision),
    ).fetchone()
    if not row or not row["signatures"] or data.startMs >= row["duration_ms"]:
        raise HTTPException(
            409, "Refresh the index and choose a time inside the video."
        )
    offset = min(
        data.startMs // cards.SAMPLE_MS * SIGNATURE_SIZE,
        len(row["signatures"]) - SIGNATURE_SIZE,
    )
    sample = row["signatures"][offset : offset + SIGNATURE_SIZE].hex()
    example = {"sample": sample, "positive": data.positive}
    return conn.execute(
        """INSERT INTO chapter_profiles(name, examples) VALUES (%s,%s)
        ON CONFLICT(name) DO UPDATE SET version=chapter_profiles.version+1,
        examples=(SELECT COALESCE(jsonb_agg(e),'[]') FROM jsonb_array_elements(chapter_profiles.examples) e
                  WHERE e->>'sample'<>%s) || excluded.examples RETURNING version""",
        (data.name, Jsonb([example]), sample),
    ).fetchone()


TRANSITIONS = {
    "pause": (["queued", "running"], "paused"),
    "resume": (["paused"], "queued"),
    "cancel": (["queued", "running", "paused"], "canceled"),
    "retry": (["blocked", "failed", "canceled"], "queued"),
}


@router.post("/queue/{action}", dependencies=write)
def control_many(action: str, data: Targets, conn: Database):
    if action not in TRANSITIONS:
        raise HTTPException(404)
    allowed, status = TRANSITIONS[action]
    result = conn.execute(
        """UPDATE chapter_indexes SET status=%s, error=NULL, stage='',
        attempt=gen_random_uuid() WHERE video_id=ANY(%s) AND status=ANY(%s)""",
        (status, data.ids, allowed),
    )
    return {"updated": result.rowcount}


@router.post("/{key}/{action}", dependencies=write)
def control(key: VideoId, action: str, conn: Database):
    if not control_many(action, Targets(ids=[key]), conn)["updated"]:
        raise HTTPException(409, "The job state has changed.")
    return {"status": TRANSITIONS[action][1]}


def reconcile(duration, embedded, detected):
    """Use chapter starts as the only editable boundary. The last chapter ends at EOF."""
    markers = {
        at: {"startMs": at, "title": title or "Untitled", "origin": "Embedded"}
        for at, title in embedded
        if 0 <= at < duration
    }
    metadata = list(markers)
    for at, title, end in detected:
        if not 0 <= at < duration:
            continue
        nearest = min(metadata, key=lambda x: abs(x - at), default=at)
        start = nearest if abs(nearest - at) <= 2000 else at
        item = markers.setdefault(
            start, {"startMs": start, "title": title or "Check title", "origin": "Card"}
        )
        item.update(raw=title, cardMs=at, contentMs=min(end, duration))
    markers.setdefault(
        0,
        {
            "startMs": 0,
            "title": "Opening" if markers else "Full video",
            "origin": "Automatic",
        },
    )
    return [markers[key] for key in sorted(markers)]


def metadata(path):
    result = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                cards.FORMATS[path.suffix.lower()],
                "-show_entries",
                "format=duration:chapter=start_time,end_time:chapter_tags=title",
                "-of",
                "json",
                path,
            ],
            timeout=30,
            stderr=subprocess.PIPE,
        )
    )
    duration = round(float(result["format"]["duration"]) * 1000)
    if duration <= 0:
        raise ValueError("Invalid duration")
    embedded = []
    for part in result.get("chapters", []):
        try:
            start = round(float(part["start_time"]) * 1000)
            if start < round(float(part["end_time"]) * 1000) <= duration + 500:
                embedded.append(
                    (start, part.get("tags", {}).get("title", "").strip()[:500])
                )
        except (KeyError, ValueError, OverflowError):
            continue
    return duration, embedded


class Interrupted(Exception):
    pass


def build(path, examples, progress):
    duration, embedded = metadata(path)
    runs, signatures = cards.scan(
        path, None, lambda at: progress(f"Scanning · {min(99, at * 100 // duration)}%")
    )
    if abs(len(signatures) * cards.SAMPLE_MS - duration) > 2000:
        raise ValueError("Incomplete decode")
    selected = cards.chapter_runs(runs, signatures, examples)
    ocr = cards.ocr_available()
    found, ends = [], {}
    for i, (start, end) in enumerate(selected):
        progress(f"Reading titles · {i + 1}/{len(selected)}")
        at = start * cards.SAMPLE_MS
        title = cards.title_for_run(path, start, end) if ocr else None
        if title != "":
            found.append((at, title))
            ends[at] = end * cards.SAMPLE_MS
    unique = cards.deduplicate(found) if ocr else found
    chapters = reconcile(
        duration, embedded, [(at, title, ends[at]) for at, title in unique]
    )
    images = {}
    for i, chapter in enumerate(chapters):
        progress(f"Creating thumbnails · {i + 1}/{len(chapters)}")
        at = chapter["startMs"]
        frame = (
            (chapter["cardMs"] + chapter["contentMs"]) // 2
            if "cardMs" in chapter
            else at
        )
        jpeg = subprocess.check_output(
            [
                *cards.FFMPEG,
                "-ss",
                str(frame / 1000),
                *cards.local_input(path),
                "-frames:v",
                "1",
                "-vf",
                "scale=320:-2",
                "-f",
                "image2pipe",
                "-c:v",
                "mjpeg",
                "pipe:1",
            ],
            timeout=45,
            stderr=subprocess.PIPE,
        )
        if jpeg:
            images[at] = jpeg
            chapter["image"] = True
    compact = b"".join(signature[::8] for signature in signatures)
    return duration, chapters, images, compact, ocr


def index_one(database, root):
    from .worker import locked

    with locked(database) as conn:
        if conn is None:
            return False
        job = conn.execute("""UPDATE chapter_indexes SET status='running', stage='Reading metadata',
            attempt=gen_random_uuid() WHERE video_id=(SELECT video_id FROM chapter_indexes
            WHERE status IN ('queued','running') ORDER BY queued_at LIMIT 1 FOR UPDATE SKIP LOCKED)
            RETURNING video_id,name,attempt,examples""").fetchone()
        if not job:
            return False
        key, attempt = job["video_id"], job["attempt"]

        def progress(stage):
            if not conn.execute(
                "UPDATE chapter_indexes SET stage=%s WHERE video_id=%s AND attempt=%s",
                (stage, key, attempt),
            ).rowcount:
                raise Interrupted()

        try:
            path = media.original(root, job["name"], key)
            if path is None:
                raise FileNotFoundError()
            examples = [
                (bytes.fromhex(e["sample"]), e["positive"]) for e in job["examples"]
            ]
            duration, chapters, images, compact, ocr = build(path, examples, progress)
            if not media.original(root, job["name"], key):
                raise FileNotFoundError()
            with conn.transaction():
                updated = conn.execute(
                    """UPDATE chapter_indexes SET status='completed',
                    duration_ms=%s, revision=revision+1, stage=%s, candidates=%s, signatures=%s,
                    review=(revision>0), chapters=CASE WHEN revision>0 THEN chapters ELSE %s END
                    WHERE video_id=%s AND attempt=%s""",
                    (
                        duration,
                        "" if ocr else "OCR unavailable",
                        Jsonb(chapters),
                        compact,
                        Jsonb(chapters),
                        key,
                        attempt,
                    ),
                )
                if updated.rowcount:
                    conn.execute(
                        """DELETE FROM chapter_images WHERE video_id=%s AND start_ms NOT IN
                        (SELECT (c->>'startMs')::bigint FROM chapter_indexes,
                        jsonb_array_elements(chapters) c WHERE video_id=%s)""",
                        (key, key),
                    )
                    with conn.cursor() as cur:
                        cur.executemany(
                            """INSERT INTO chapter_images VALUES (%s,%s,%s)
                            ON CONFLICT(video_id,start_ms) DO UPDATE SET jpeg=excluded.jpeg""",
                            [(key, at, jpeg) for at, jpeg in images.items()],
                        )
            return True
        except Interrupted:
            return True
        except (FileNotFoundError, PermissionError):
            status, message = (
                "blocked",
                "Source or local tool unavailable. Check the mount and retry.",
            )
        except (
            OSError,
            ValueError,
            OverflowError,
            KeyError,
            subprocess.SubprocessError,
            psycopg.errors.DiskFull,
        ):
            status, message = (
                "failed",
                "Indexing failed. Check video, local tools and disk space.",
            )
        conn.execute(
            "UPDATE chapter_indexes SET status=%s,error=%s WHERE video_id=%s AND attempt=%s",
            (status, message, key, attempt),
        )
        return True
