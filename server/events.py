"""Plain-language activity for whole-video and folder analyses.

Events are written in the same transaction as the change they describe, so a
rolled-back change leaves no event behind.
"""

from pathlib import PurePosixPath

from psycopg.types.json import Jsonb


def span(ms: int | None) -> str:
    """12 s, 45 min, 1 h 5 min."""
    seconds = round((ms or 0) / 1000)
    if seconds < 60:
        return f"{seconds} s"
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def base(name: str) -> str:
    return PurePosixPath(name).name


def log(
    conn, kind, message, *, request_id=None, run_id=None, analysis_id=None, data=None
):
    if request_id is None and run_id is not None:
        row = conn.execute(
            "SELECT request_id FROM video_runs WHERE id=%s", (run_id,)
        ).fetchone()
        request_id = row and (row["request_id"] if isinstance(row, dict) else row[0])
    if request_id is None:
        return  # manual analyses have no activity log
    conn.execute(
        """INSERT INTO events(request_id,run_id,analysis_id,kind,message,data)
           VALUES (%s,%s,%s,%s,%s,%s)""",
        (
            request_id,
            run_id,
            analysis_id,
            kind,
            message,
            Jsonb(data) if data is not None else None,
        ),
    )
