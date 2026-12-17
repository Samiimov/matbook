import hashlib
import os
from pathlib import Path
from stat import S_ISREG
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from .db import Database
from .editing import same_origin

ROOT = Path("/mnt/videos")
OUTPUT = Path("/app/excerpts")
router = APIRouter(prefix="/api")


def fingerprint(root: Path, path: Path) -> str | None:
    try:
        info = path.lstat()
    except OSError:
        return None
    if not S_ISREG(info.st_mode):
        return None
    identity = f"{path.relative_to(root)}:{info.st_size}:{info.st_mtime_ns}"
    return hashlib.sha256(identity.encode()).hexdigest()


def original(root: Path, name: str, video_id: str) -> Path | None:
    # Stored names came from the catalog, but a directory could have become a link.
    relative = Path(name)
    if relative.is_absolute() or any(part.startswith(".") for part in relative.parts):
        return None
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            return None
    return path if fingerprint(root, path) == video_id else None


def catalog(root: Path) -> dict[str, Path]:
    found = {}
    for directory, folders, files in os.walk(root, followlinks=False):
        folders[:] = [name for name in folders if not name.startswith(".")]
        for name in files:
            if name.startswith(".") or Path(name).suffix.lower() not in {
                ".mp4",
                ".mov",
                ".mkv",
                ".webm",
            }:
                continue
            path = Path(directory) / name
            if video_id := fingerprint(root, path):
                found[video_id] = path
    return found


@router.get("/media")
def list_media(request: Request):
    root = request.app.state.media_root
    return [
        {"id": key, "name": str(path.relative_to(root))}
        for key, path in sorted(catalog(root).items(), key=lambda item: item[1])
    ]


@router.get("/media/{video_id}")
def preview(video_id: str, request: Request):
    path = catalog(request.app.state.media_root).get(video_id)
    if not path:
        raise HTTPException(404, "Source missing or changed")
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})


class Selection(BaseModel):
    videoId: str = Field(pattern=r"^[0-9a-f]{64}$")
    startMs: int = Field(ge=0)
    endMs: int = Field(le=2**53 - 1)
    frameMs: int

    @model_validator(mode="after")
    def bounds(self):
        if not (
            3000 <= self.endMs - self.startMs <= 8000
            and self.startMs <= self.frameMs < self.endMs
        ):
            raise ValueError("Select 3–8 seconds and a frame within the loop")
        return self


FIELDS = '''id, status, error, name, video_id AS "videoId", start_ms AS "startMs",
            end_ms AS "endMs", frame_ms AS "frameMs"'''


@router.post("/excerpts", status_code=202, dependencies=[Depends(same_origin)])
def enqueue(selection: Selection, request: Request, conn: Database):
    root = request.app.state.media_root
    path = catalog(root).get(selection.videoId)
    if not path:
        raise HTTPException(404, "Source missing or changed")
    return conn.execute(
        f"""INSERT INTO excerpts(video_id,name,start_ms,end_ms,frame_ms)
        VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT(video_id,start_ms,end_ms,frame_ms) WHERE status IN ('queued','running','completed')
        DO UPDATE SET name=excluded.name RETURNING {FIELDS}""",
        (
            selection.videoId,
            str(path.relative_to(root)),
            selection.startMs,
            selection.endMs,
            selection.frameMs,
        ),
    ).fetchone()


@router.get("/excerpts/{key}")
def status(key: UUID, request: Request, conn: Database):
    row = job(key, conn)
    if row["status"] == "completed":
        row["originalAvailable"] = (
            original(request.app.state.media_root, row["name"], row["videoId"])
            is not None
        )
    return row


def job(key: UUID, conn: Database):
    row = conn.execute(f"SELECT {FIELDS} FROM excerpts WHERE id=%s", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown excerpt")
    return row


@router.delete("/excerpts/{key}", dependencies=[Depends(same_origin)])
def cancel(key: UUID, conn: Database):
    conn.execute(
        "UPDATE excerpts SET status='canceled' WHERE id=%s AND status IN ('queued','running')",
        (key,),
    )
    return job(key, conn)


@router.get("/excerpts/{key}/{asset}")
def serve(
    key: UUID,
    asset: Literal["original", "still", "clip"],
    request: Request,
    conn: Database,
):
    row = job(key, conn)
    if row["status"] != "completed":
        raise HTTPException(404, "Excerpt not ready")
    if asset == "original":
        path = original(request.app.state.media_root, row["name"], row["videoId"])
    else:
        path = request.app.state.output / (
            str(key) + (".jpg" if asset == "still" else ".mp4")
        )
    if not path or not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Media unavailable")
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})
