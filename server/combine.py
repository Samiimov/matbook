"""Text-only Codex jobs: duplicate checks (match), combined guides (combine) and flow charts (chart)
essays (essay) answers (question) chapter titles (titles)
and help with a problem (pick, search)."""

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from .ai import Ai
from .grouping import CURRENT_VERSIONS

TEXT_KINDS = (
    "combine",
    "match",
    "chart",
    "essay",
    "question",
    "titles",
    "pick",
    "search",
)


def summary_of(draft) -> dict:
    return {
        "name": draft["name"],
        "position": draft["position"],
        "role": draft["role"],
        "cues": [s["cue"] for s in draft["steps"]][:30],
    }


def queue_job(conn, kind: str, payload: dict, target_id, ai: Ai) -> dict:
    row = conn.execute(
        """INSERT INTO analyses(video_id,name,start_ms,end_ms,mode,kind,status,payload,target_id,ai)
           VALUES ('', %s, 0, 0, 'transcript-only', %s, 'waiting', %s, %s, %s) RETURNING id""",
        (kind, kind, Jsonb(payload), target_id, ai),
    ).fetchone()
    return {"jobId": row["id"]}


def queue_match(conn, suggestion, ai: Ai) -> dict:
    a = conn.execute(
        CURRENT_VERSIONS + " AND t.id=%s", (suggestion["technique_a"],)
    ).fetchone()
    b = conn.execute(
        CURRENT_VERSIONS + " AND t.id=%s", (suggestion["technique_b"],)
    ).fetchone()
    from fastapi import HTTPException

    from .combine_guides import exclusion

    if any(exclusion(conn, row, include_own=True) for row in (a, b)):
        raise HTTPException(
            409, "One of these techniques comes from a video set to local only."
        )
    payload = {
        "a": summary_of(a["draft"]),
        "b": summary_of(b["draft"]),
        "ids": [str(a["id"]), str(b["id"])],
    }
    return queue_job(conn, "match", payload, suggestion["id"], ai)


class MatchAnswer(BaseModel, extra="forbid"):
    same: bool
    reason: str = Field(max_length=500)


def finish(conn, job_id, status="done", error=None):
    conn.execute(
        """UPDATE analyses SET status=%s, error=%s, runner=NULL, lease_until=NULL,
           finished_at=now() WHERE id=%s""",
        (status, error, job_id),
    )


def accept(conn, row, data):
    """The runner's answer for a text-only job."""
    if row["kind"] == "match":
        try:
            answer = MatchAnswer.model_validate(data)
        except ValidationError:
            finish(
                conn,
                row["id"],
                "failed",
                "AI output rejected: not a same/different answer",
            )
            return {"ok": False}
        conn.execute(
            "UPDATE suggestions SET verdict=%s, reason=%s WHERE id=%s",
            (
                "same" if answer.same else "different",
                answer.reason.strip(),
                row["target_id"],
            ),
        )
        finish(conn, row["id"])
        return {"ok": True}
    if row["kind"] == "chart":
        from .chart_suggest import accept_chart

        return accept_chart(conn, row, data)
    if row["kind"] == "essay":
        from .essay import accept_essay

        return accept_essay(conn, row, data)
    if row["kind"] == "question":
        from .question import accept_question

        return accept_question(conn, row, data)
    if row["kind"] == "titles":
        from .titles import accept_titles

        return accept_titles(conn, row, data)
    if row["kind"] in ("pick", "search"):
        from . import find

        return find.accept(conn, row, data)
    from .combine_guides import accept_combined

    return accept_combined(conn, row, data)
