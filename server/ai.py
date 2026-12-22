"""Which AI does a job: Codex or Claude. The owner chooses; a job never switches by itself."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .db import Database
from .editing import same_origin

Ai = Literal["codex", "claude"]
NAMES = {"codex": "Codex", "claude": "Claude"}
PAUSE = "interval '30 minutes'"
router = APIRouter(prefix="/api/ai")


def limit_reached(ai: str, reason: str) -> bool:
    return reason.startswith(f"{NAMES[ai]} usage limit")


def paused_until(conn, ai: str) -> str | None:
    row = conn.execute(
        "SELECT value FROM settings WHERE key=%s", (f"{ai}_paused_until",)
    ).fetchone()
    return row["value"] if row else None


def pause(conn, ai: str) -> str:
    """Hold this AI's jobs for a while; the other one keeps working."""
    return conn.execute(
        f"""INSERT INTO settings VALUES (%s, (now() + {PAUSE})::text)
        ON CONFLICT (key) DO UPDATE SET value = excluded.value RETURNING value""",
        (f"{ai}_paused_until",),
    ).fetchone()["value"]


def ready(conn) -> list[str]:
    """The AIs the runner was signed in to when it last asked for work."""
    row = conn.execute("SELECT ais FROM runner_seen").fetchone()
    return row["ais"] if row else []


class Choice(BaseModel, extra="forbid"):
    default: Ai


@router.get("")
def show(conn: Database):
    row = conn.execute("SELECT value FROM settings WHERE key='default_ai'").fetchone()
    return {"default": row["value"] if row else "codex", "ready": ready(conn)}


@router.put("", dependencies=[Depends(same_origin)])
def choose(data: Choice, conn: Database):
    conn.execute(
        """INSERT INTO settings VALUES ('default_ai', %s)
        ON CONFLICT (key) DO UPDATE SET value = excluded.value""",
        (data.default,),
    )
    return show(conn)
