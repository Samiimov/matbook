"""Analyze a whole video or folder: requests, per-video runs and their progress.

The worker calls `advance` to move the oldest active request forward one step at a
time. Transcription and sections are ordinary `analyses` jobs (kind `transcribe` or
`section`) so claims, leases, privacy checks and cancellation work as for manual ones.
"""

import re
import shutil
from math import ceil
from pathlib import Path, PurePosixPath
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .db import Database
from .editing import same_origin
from .media import catalog, original
from .privacy import effective_mode, known_paths
from .sections import split_sections

MAX_VIDEOS = 200
MAX_VIDEO_MS = 6 * 3600_000
FINISHED = ("done", "blocked", "failed", "canceled", "skipped")
JOB_ACTIVE = (
    "preparing",
    "waiting",
    "transcribing",
    "analyzing",
    "creating-media",
    "ready",
)
router = APIRouter(prefix="/api/requests")


def natural(name: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", name.casefold())]


def video_duration_ms(conn, video_id: str, path: Path) -> int | None:
    row = conn.execute(
        "SELECT duration_ms FROM video_meta WHERE video_id=%s", (video_id,)
    ).fetchone()
    if row:
        return row["duration_ms"]
    import subprocess

    from .worker import duration  # ffprobe with the same safety options as extraction

    try:
        ms = round(duration(path) * 1000)
    except (
        OSError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ):  # not a readable video
        return None
    conn.execute(
        "INSERT INTO video_meta VALUES (%s,%s) ON CONFLICT (video_id) DO UPDATE SET duration_ms=excluded.duration_ms",
        (video_id, ms),
    )
    return ms


def estimate_sections(duration_ms: int) -> int:
    return (
        1 if duration_ms < 15 * 60_000 else ceil((duration_ms - 60_000) / (11 * 60_000))
    )


def expand(conn, root: Path, path: str, again: bool):
    """The videos a request for `path` covers, in natural order, with skip reasons."""
    if path not in known_paths(root):
        raise HTTPException(404, "No such folder or video")
    found = [
        (key, file, file.relative_to(root).as_posix())
        for key, file in catalog(root).items()
        if (name := file.relative_to(root).as_posix()) == path
        or name.startswith(path + "/")
    ]
    if len(found) > MAX_VIDEOS:
        raise HTTPException(
            409, f"Choose a smaller folder: at most {MAX_VIDEOS} videos per analysis."
        )
    videos = []
    for key, file, name in sorted(found, key=lambda item: natural(item[2])):
        mode, _ = effective_mode(conn, name)
        duration_ms = video_duration_ms(conn, key, file)
        skip = None
        if mode == "local-only":
            skip = "local-only"
        elif duration_ms is None:
            skip = "unreadable"
        elif duration_ms > MAX_VIDEO_MS:
            skip = "too-long"
        elif conn.execute(
            """SELECT 1 FROM video_runs r JOIN requests q ON q.id=r.request_id
               WHERE r.video_id=%s AND r.status <> ALL(%s) AND q.status IN ('active','paused')""",
            (key, list(FINISHED)),
        ).fetchone():
            skip = "queued"
        elif (
            not again
            and conn.execute(
                "SELECT 1 FROM video_runs WHERE video_id=%s AND status='done'", (key,)
            ).fetchone()
        ):
            skip = "analyzed"
        videos.append(
            {
                "id": key,
                "name": name,
                "durationMs": duration_ms,
                "mode": mode,
                "skip": skip,
            }
        )
    return videos


class Target(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    again: bool = False


class NewRequest(Target):
    focus: str = Field(default="", max_length=1000)
    instructor: str = Field(default="", max_length=200)


@router.post("/preview", dependencies=[Depends(same_origin)])
def preview(target: Target, request: Request, conn: Database):
    videos = expand(conn, request.app.state.media_root, target.path, target.again)
    included = [v for v in videos if not v["skip"]]
    return {
        "videos": [{k: v[k] for k in ("name", "durationMs", "skip")} for v in videos],
        "totalMs": sum(v["durationMs"] for v in included),
        "sections": sum(estimate_sections(v["durationMs"]) for v in included),
        "sends": "transcript-stills"
        if any(v["mode"] == "transcript-stills" for v in included)
        else "transcript-only",
    }


def summary(conn, key):
    request = conn.execute("SELECT * FROM requests WHERE id=%s", (key,)).fetchone()
    if not request:
        raise HTTPException(404, "Unknown request")
    pause = conn.execute(
        "SELECT value FROM settings WHERE key='codex_paused_until'"
    ).fetchone()
    runs = conn.execute(
        """SELECT r.id, r.name, r.status, r.error, r.drafts,
              (SELECT progress FROM analyses a WHERE a.run_id=r.id AND a.kind='transcribe'
               ORDER BY created_at DESC LIMIT 1) AS progress,
              (SELECT count(*) FROM analyses a WHERE a.run_id=r.id AND a.kind='section') AS sections,
              (SELECT count(*) FROM analyses a WHERE a.run_id=r.id AND a.kind='section'
               AND a.status IN ('ready','done','failed','canceled')) AS settled
           FROM video_runs r WHERE r.request_id=%s ORDER BY r.position""",
        (key,),
    ).fetchall()
    return {
        "id": request["id"],
        "path": request["path"],
        "focus": request["focus"],
        "instructor": request["instructor"],
        "again": request["again"],
        "status": request["status"],
        "createdAt": request["created_at"],
        "codexPausedUntil": pause["value"] if pause else None,
        "runs": [{**r, "drafts": [str(d) for d in r["drafts"]]} for r in runs],
    }


@router.post("", status_code=201, dependencies=[Depends(same_origin)])
def create(data: NewRequest, request: Request, conn: Database):
    # Serialize request creation; the unique index on active runs is the final guard.
    conn.execute("SELECT pg_advisory_xact_lock(782042)")
    videos = expand(conn, request.app.state.media_root, data.path, data.again)
    if not any(not v["skip"] for v in videos):
        raise HTTPException(409, "Nothing to analyze: every video here is skipped.")
    key = conn.execute(
        "INSERT INTO requests(path,focus,instructor,again) VALUES (%s,%s,%s,%s) RETURNING id",
        (data.path, data.focus.strip(), data.instructor.strip(), data.again),
    ).fetchone()["id"]
    for position, video in enumerate(videos):
        insert_run(
            conn,
            (
                key,
                position,
                video["id"],
                video["name"],
                video["mode"],
                "skipped" if video["skip"] else "queued",
                video["skip"],
            ),
        )
    return summary(conn, key)


def insert_run(conn, values: tuple):
    try:
        with conn.transaction():
            conn.execute(
                """INSERT INTO video_runs(request_id,position,video_id,name,mode,status,error)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                values,
            )
    except UniqueViolation:
        raise HTTPException(409, f"{values[3]} is already being analyzed.") from None


@router.get("")
def listing(conn: Database):
    keys = conn.execute(
        "SELECT id FROM requests ORDER BY created_at DESC LIMIT 50"
    ).fetchall()
    return [summary(conn, row["id"]) for row in keys]


def cancel_jobs(conn, key):
    conn.execute(
        """UPDATE analyses SET status='canceled', lease_until=NULL
           WHERE run_id IN (SELECT id FROM video_runs WHERE request_id=%s)
             AND status = ANY(%s) AND published_at IS NULL""",
        (key, list(JOB_ACTIVE)),
    )


@router.post("/{key}/pause", dependencies=[Depends(same_origin)])
def pause(key: UUID, conn: Database):
    conn.execute(
        "UPDATE requests SET status='paused' WHERE id=%s AND status='active'", (key,)
    )
    return summary(conn, key)


@router.post("/{key}/resume", dependencies=[Depends(same_origin)])
def resume(key: UUID, conn: Database):
    conn.execute(
        "UPDATE requests SET status='active' WHERE id=%s AND status='paused'", (key,)
    )
    return summary(conn, key)


@router.post("/{key}/cancel", dependencies=[Depends(same_origin)])
def cancel(key: UUID, conn: Database):
    if conn.execute(
        "UPDATE requests SET status='canceled' WHERE id=%s AND status IN ('active','paused')",
        (key,),
    ).rowcount:
        conn.execute(
            "UPDATE video_runs SET status='canceled' WHERE request_id=%s AND status <> ALL(%s)",
            (key, list(FINISHED)),
        )
        cancel_jobs(conn, key)
    return summary(conn, key)


@router.post("/{key}/retry-failed", dependencies=[Depends(same_origin)])
def retry_failed(key: UUID, conn: Database):
    """Run a published video's failed sections again; their drafts are added, not merged."""
    request = conn.execute(
        "SELECT * FROM requests WHERE id=%s FOR UPDATE", (key,)
    ).fetchone()
    if not request:
        raise HTTPException(404, "Unknown request")
    retried = False
    for run in conn.execute(
        "SELECT * FROM video_runs WHERE request_id=%s AND published_at IS NOT NULL ORDER BY position",
        (key,),
    ).fetchall():
        failed = conn.execute(
            """SELECT * FROM analyses WHERE run_id=%s AND kind='section'
               AND status IN ('failed','blocked') ORDER BY section_index""",
            (run["id"],),
        ).fetchall()
        if not failed:
            continue
        position = conn.execute(
            "SELECT max(position) + 1 AS p FROM video_runs WHERE request_id=%s", (key,)
        ).fetchone()["p"]
        try:
            with conn.transaction():
                new = conn.execute(
                    """INSERT INTO video_runs(request_id,position,video_id,name,mode,status,retry_of)
                       VALUES (%s,%s,%s,%s,%s,'analyzing',%s) RETURNING id""",
                    (
                        key,
                        position,
                        run["video_id"],
                        run["name"],
                        run["mode"],
                        run["id"],
                    ),
                ).fetchone()["id"]
        except UniqueViolation:
            raise HTTPException(
                409, f"{run['name']} is already being analyzed."
            ) from None
        for section in failed:
            conn.execute(
                """INSERT INTO analyses(video_id,name,start_ms,end_ms,instructor,focus,mode,kind,
                                        run_id,section_index,transcript)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,'section',%s,%s,%s)""",
                (
                    section["video_id"],
                    section["name"],
                    section["start_ms"],
                    section["end_ms"],
                    section["instructor"],
                    section["focus"],
                    section["mode"],
                    new,
                    section["section_index"],
                    Jsonb(section["transcript"]),
                ),
            )
            conn.execute(
                "UPDATE analyses SET status='retried' WHERE id=%s", (section["id"],)
            )
        retried = True
    if retried:
        conn.execute("UPDATE requests SET status='active' WHERE id=%s", (key,))
    return summary(conn, key)


# --- Worker side -----------------------------------------------------------------


def set_run(conn, run, status, error=None):
    conn.execute(
        "UPDATE video_runs SET status=%s, error=%s WHERE id=%s",
        (status, error, run["id"]),
    )


def start_transcription(conn, request, run, root) -> bool:
    if original(root, run["name"], run["video_id"]) is None:
        set_run(
            conn,
            run,
            "blocked",
            "The video was moved or changed after you chose Analyze.",
        )
        return True
    if conn.execute(
        "SELECT 1 FROM transcripts WHERE video_id=%s", (run["video_id"],)
    ).fetchone():
        set_run(conn, run, "transcribed")
        return True
    conn.execute(
        """INSERT INTO analyses(video_id,name,start_ms,end_ms,instructor,focus,mode,kind,run_id)
           VALUES (%s,%s,0,0,%s,%s,%s,'transcribe',%s)""",
        (
            run["video_id"],
            run["name"],
            request["instructor"],
            request["focus"],
            run["mode"],
            run["id"],
        ),
    )
    set_run(conn, run, "transcribing")
    return True


def check_transcription(conn, run, output) -> bool:
    job = conn.execute(
        "SELECT * FROM analyses WHERE run_id=%s AND kind='transcribe' ORDER BY created_at DESC LIMIT 1",
        (run["id"],),
    ).fetchone()
    if job and job["status"] in ("failed", "blocked", "canceled"):
        set_run(
            conn,
            run,
            "blocked" if job["status"] == "blocked" else "failed",
            job["error"],
        )
        return True
    if job and job["status"] == "done":
        # The whole-video audio is no longer needed once the transcript is stored.
        shutil.rmtree(output / "analysis" / str(job["id"]), ignore_errors=True)
    return False


def create_sections(conn, request, run, root) -> bool:
    if original(root, run["name"], run["video_id"]) is None:
        set_run(
            conn,
            run,
            "blocked",
            "The video was moved or changed after you chose Analyze.",
        )
        return True
    transcript = conn.execute(
        "SELECT segments, duration_ms FROM transcripts WHERE video_id=%s",
        (run["video_id"],),
    ).fetchone()
    segments = transcript["segments"]
    sections = split_sections(segments, transcript["duration_ms"])
    if not sections:
        set_run(conn, run, "done", "No speech found.")
        conn.execute(
            "UPDATE video_runs SET published_at=now() WHERE id=%s", (run["id"],)
        )
        return True
    for index, (start, end) in enumerate(sections):
        part = [s for s in segments if s["endMs"] > start and s["startMs"] < end]
        conn.execute(
            """INSERT INTO analyses(video_id,name,start_ms,end_ms,instructor,focus,mode,kind,
                                    run_id,section_index,transcript)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'section',%s,%s,%s)""",
            (
                run["video_id"],
                run["name"],
                start,
                end,
                request["instructor"],
                request["focus"],
                run["mode"],
                run["id"],
                index,
                Jsonb(part),
            ),
        )
    set_run(conn, run, "analyzing")
    return True


def step(conn, request, run, root, output, current: bool) -> bool:
    status = run["status"]
    if status == "queued":
        return start_transcription(conn, request, run, root)
    if status == "transcribing":
        return check_transcription(conn, run, output)
    if current and status == "transcribed":
        return create_sections(conn, request, run, root)
    if current and status == "analyzing":
        from .analysis import publish_run

        return publish_run(conn, request, run)
    return False


def advance(conn, root: Path, output: Path) -> bool:
    """Move the oldest active request forward by one step. True if anything changed."""
    request = conn.execute(
        "SELECT * FROM requests WHERE status='active' ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED"
    ).fetchone()
    if not request:
        return False
    pending = conn.execute(
        "SELECT * FROM video_runs WHERE request_id=%s AND status <> ALL(%s) ORDER BY position FOR UPDATE",
        (request["id"], list(FINISHED)),
    ).fetchall()
    if not pending:
        conn.execute("UPDATE requests SET status='done' WHERE id=%s", (request["id"],))
        return True
    current, ahead = pending[0], pending[1] if len(pending) > 1 else None
    if step(conn, request, current, root, output, current=True):
        return True
    # Only the next video may be transcribed ahead (e.g. during a Codex pause).
    return bool(
        ahead
        and ahead["status"] in ("queued", "transcribing")
        and step(conn, request, ahead, root, output, current=False)
    )


def store_transcript(conn, job, segments: list[dict]):
    """A transcribe job's upload: keep the transcript per video fingerprint, finish the job."""
    duration_ms = job["end_ms"] or max((s["endMs"] for s in segments), default=0)
    conn.execute(
        """INSERT INTO transcripts(video_id,name,segments,duration_ms) VALUES (%s,%s,%s,%s)
           ON CONFLICT (video_id) DO UPDATE SET segments=excluded.segments, duration_ms=excluded.duration_ms""",
        (
            job["video_id"],
            PurePosixPath(job["name"]).as_posix(),
            Jsonb(segments),
            duration_ms,
        ),
    )
    conn.execute(
        "UPDATE analyses SET status='done', runner=NULL, lease_until=NULL, progress=100 WHERE id=%s",
        (job["id"],),
    )
    conn.execute(
        "UPDATE video_runs SET status='transcribed' WHERE id=%s AND status='transcribing'",
        (job["run_id"],),
    )
