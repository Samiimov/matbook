"""On-demand, seekable browser copies for originals the browser cannot decode."""

import shutil
import subprocess
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import Field

from . import cards, media
from .db import Database
from .editing import same_origin

router = APIRouter(prefix="/api/previews")
VideoId = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
BUDGET = 20 * 1024**3
RESERVE = 1024**3


def location(output: Path, key: str) -> Path:
    return output.parent / "previews" / f"{key}.mp4"


@router.post("/{key}", dependencies=[Depends(same_origin)])
def prepare(key: VideoId, request: Request, conn: Database):
    root = request.app.state.media_root
    path = media.catalog(root).get(key)
    if not path:
        raise HTTPException(404, "Video unavailable")
    return conn.execute(
        """INSERT INTO video_previews(video_id,name) VALUES (%s,%s)
        ON CONFLICT(video_id) DO UPDATE SET touched=clock_timestamp(),status=CASE
        WHEN video_previews.status='failed' OR (video_previews.status='ready' AND NOT %s)
        THEN 'queued' ELSE video_previews.status END RETURNING status""",
        (
            key,
            str(path.relative_to(root)),
            location(request.app.state.output, key).is_file(),
        ),
    ).fetchone()


@router.get("/{key}")
def status(key: VideoId, conn: Database):
    row = conn.execute(
        "SELECT status FROM video_previews WHERE video_id=%s", (key,)
    ).fetchone()
    if not row:
        raise HTTPException(404)
    return row


@router.get("/{key}/video")
def video(key: VideoId, request: Request, conn: Database):
    path = location(request.app.state.output, key)
    if (
        not path.is_file()
        or not conn.execute(
            """UPDATE video_previews SET touched=clock_timestamp()
        WHERE video_id=%s AND status='ready' """,
            (key,),
        ).rowcount
    ):
        raise HTTPException(404)
    return FileResponse(path, media_type="video/mp4")


def make_room(conn, folder: Path, required: int):
    # Only disposable preview files are eligible. Keep recently used streams pinned.
    used = sum(p.stat().st_size for p in folder.glob("*.mp4"))
    for row in conn.execute("""SELECT video_id FROM video_previews WHERE status='ready'
                               AND touched < now()-interval '1 hour' ORDER BY touched""").fetchall():
        if (
            used + required <= BUDGET
            and shutil.disk_usage(folder).free >= required + RESERVE
        ):
            break
        if conn.execute(
            """DELETE FROM video_previews WHERE video_id=%s AND status='ready'
            AND touched < now()-interval '1 hour' """,
            (row["video_id"],),
        ).rowcount:
            old = folder / (row["video_id"] + ".mp4")
            if old.is_file():
                used -= old.stat().st_size
                old.unlink()
    if used + required > BUDGET or shutil.disk_usage(folder).free < required + RESERVE:
        raise OSError("Not enough preview cache space")


def preview_one(database, root, output):
    from .worker import duration, locked

    with locked(database) as conn:
        if conn is None:
            return False
        job = conn.execute("""UPDATE video_previews SET status='running' WHERE video_id=(
            SELECT video_id FROM video_previews WHERE status IN ('queued','running')
            ORDER BY touched LIMIT 1) RETURNING video_id,name""").fetchone()
        if not job:
            return False
        key = job["video_id"]
        target = location(output, key)
        temp = target.with_suffix(".partial.mp4")
        try:
            source = media.original(root, job["name"], key)
            if not source:
                raise FileNotFoundError()
            target.parent.mkdir(exist_ok=True)
            temp.unlink(missing_ok=True)
            length = duration(source)
            # 1.6 Mbps peak video plus audio and container overhead.
            required = int(length * 240_000) + 4 * 1024**2
            if length <= 0 or required > BUDGET:
                raise ValueError("Invalid preview length")
            make_room(conn, target.parent, required)
            subprocess.run(
                [
                    *cards.FFMPEG,
                    *cards.local_input(source),
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a:0?",
                    "-vf",
                    "scale=-2:'min(480,trunc(ih/2)*2)'",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-preset",
                    "veryfast",
                    "-threads",
                    "4",
                    "-crf",
                    "24",
                    "-maxrate",
                    "1600k",
                    "-bufsize",
                    "3200k",
                    "-force_key_frames",
                    "expr:gte(t,n_forced*2)",
                    "-c:a",
                    "aac",
                    "-ac",
                    "2",
                    "-b:a",
                    "96k",
                    "-movflags",
                    "+faststart",
                    "-fs",
                    str(required),
                    "-f",
                    "mp4",
                    temp,
                ],
                check=True,
                timeout=max(120, length * 2),
                stderr=subprocess.DEVNULL,
            )
            if (
                not media.original(root, job["name"], key)
                or abs(duration(temp) - length) > 0.5
            ):
                raise ValueError("Incomplete preview")
            temp.replace(target)
            state = "ready"
        except (OSError, ValueError, OverflowError, subprocess.SubprocessError):
            state = "failed"
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
        conn.execute(
            "UPDATE video_previews SET status=%s,touched=clock_timestamp() WHERE video_id=%s",
            (state, key),
        )
        return True
