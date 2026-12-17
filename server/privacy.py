from pathlib import PurePosixPath
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator

from .db import Database
from .editing import same_origin
from .media import catalog

Mode = Literal["local-only", "transcript-only", "transcript-stills"]
DEFAULT: Mode = "transcript-stills"
STRICTNESS = {"local-only": 0, "transcript-only": 1, "transcript-stills": 2}
router = APIRouter(prefix="/api")


def stricter(a: Mode, b: Mode) -> Mode:
    return a if STRICTNESS[a] <= STRICTNESS[b] else b


def effective_mode(conn, relative: str) -> tuple[Mode, str | None]:
    path = PurePosixPath(relative)
    candidates = [str(path), *(str(p) for p in path.parents if str(p) != ".")]
    rows = {
        r["path"]: r["mode"]
        for r in conn.execute(
            "SELECT path, mode FROM privacy WHERE path = ANY(%s)", (candidates,)
        )
    }
    for candidate in candidates:
        if candidate in rows:
            return rows[candidate], candidate
    return DEFAULT, None


class Setting(BaseModel):
    path: str
    mode: Mode | None

    @field_validator("path")
    @classmethod
    def relative(cls, value):
        parts = value.split("/")
        if not value or any(not p or p == ".." or p.startswith(".") for p in parts):
            raise ValueError("Use a relative path inside the video folder")
        return value


def known_paths(root) -> set[str]:
    paths = set()
    for path in catalog(root).values():
        relative = PurePosixPath(path.relative_to(root).as_posix())
        paths.add(str(relative))
        paths.update(str(p) for p in relative.parents if str(p) != ".")
    return paths


@router.get("/videos")
def videos(request: Request, conn: Database):
    root = request.app.state.media_root
    analyzed = {
        r["video_id"]
        for r in conn.execute(
            "SELECT DISTINCT video_id FROM video_runs WHERE status='done'"
        )
    }
    active = {
        r["video_id"]
        for r in conn.execute(
            """SELECT video_id FROM video_runs
               WHERE status IN ('queued','transcribing','transcribed','analyzing')
               UNION SELECT video_id FROM analyses WHERE run_id IS NULL
               AND status IN ('preparing','waiting','transcribing','analyzing','creating-media')"""
        )
    }
    rows = []
    for key, path in catalog(root).items():
        name = path.relative_to(root).as_posix()
        mode, source = effective_mode(conn, name)
        folder = str(PurePosixPath(name).parent)
        rows.append(
            {
                "id": key,
                "name": name,
                "folder": "" if folder == "." else folder,
                "mode": mode,
                "modeFrom": source,
                "status": "active"
                if key in active
                else "analyzed"
                if key in analyzed
                else None,
            }
        )
    return sorted(rows, key=lambda row: row["name"])


@router.get("/privacy")
def settings(conn: Database):
    return conn.execute("SELECT path, mode FROM privacy ORDER BY path").fetchall()


@router.put("/privacy", dependencies=[Depends(same_origin)])
def update(setting: Setting, request: Request, conn: Database):
    if setting.path not in known_paths(request.app.state.media_root):
        raise HTTPException(404, "No such folder or video")
    if setting.mode is None:
        conn.execute("DELETE FROM privacy WHERE path=%s", (setting.path,))
    else:
        conn.execute(
            """INSERT INTO privacy VALUES (%s,%s)
               ON CONFLICT (path) DO UPDATE SET mode=excluded.mode""",
            (setting.path, setting.mode),
        )
    mode, source = effective_mode(conn, setting.path)
    return {"path": setting.path, "mode": mode, "modeFrom": source}
