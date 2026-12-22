"""Questions about an instructional, answered by Codex from its transcripts, text only."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from . import essay
from .analysis import ACTIVE
from .combine import finish
from .db import Database
from .instructionals import locked, write

router = APIRouter(prefix="/api/instructionals")
MAX_WAITING = 5


@router.post("/{key}/questions/preview", dependencies=write)
def preview(key: UUID, request: Request, conn: Database):
    return essay.preview(key, request, conn)


class Asked(essay.Confirmed):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


@router.post("/{key}/questions", status_code=202, dependencies=write)
def ask(key: UUID, data: Asked, request: Request, conn: Database):
    locked(conn, key)
    waiting = conn.execute(
        """SELECT count(*) AS n FROM instructional_questions q JOIN analyses a ON a.id=q.job_id
        WHERE q.instructional_id=%s AND a.status = ANY(%s)""",
        (key, list(ACTIVE)),
    ).fetchone()["n"]
    if waiting >= MAX_WAITING:
        raise HTTPException(409, "Wait for the earlier questions to be answered first.")
    question = conn.execute(
        """INSERT INTO instructional_questions(instructional_id,question)
        VALUES (%s,%s) RETURNING id""",
        (key, data.question),
    ).fetchone()["id"]
    payload = essay.confirmed_payload(
        conn, request.app.state.media_root, key, data.digest
    )
    payload |= {"question": data.question, "questionId": str(question)}
    short = data.question if len(data.question) <= 80 else data.question[:79] + "…"
    job = essay.queue(conn, "question", key, f"Question: {short}", payload, data.ai)
    conn.execute(
        "UPDATE instructional_questions SET job_id=%s WHERE id=%s", (job, question)
    )
    return {"id": question}


@router.get("/{key}/questions")
def listing(key: UUID, conn: Database):
    if not conn.execute("SELECT 1 FROM instructionals WHERE id=%s", (key,)).fetchone():
        raise HTTPException(404, "Unknown instructional")
    found = []
    for row in conn.execute(
        """SELECT q.*, a.status, a.error, a.ai FROM instructional_questions q
        LEFT JOIN analyses a ON a.id=q.job_id
        WHERE q.instructional_id=%s ORDER BY q.created_at DESC""",
        (key,),
    ).fetchall():
        answer = row["answer"] or {"answered": None, "paragraphs": []}
        if row["answer"]:
            status = "done"
        elif row["status"] in ACTIVE:
            status = "active"
        else:
            status = "canceled" if row["status"] == "canceled" else "failed"
        found.append(
            {
                "id": row["id"],
                "question": row["question"],
                "askedAt": row["created_at"],
                "status": status,
                "error": row["error"],
                "ai": row["ai"],
                **answer,
            }
        )
    return found


@router.delete("/{key}/questions/{question}", status_code=204, dependencies=write)
def remove(key: UUID, question: UUID, conn: Database):
    row = conn.execute(
        """DELETE FROM instructional_questions WHERE id=%s AND instructional_id=%s
        RETURNING job_id""",
        (question, key),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Unknown question")
    conn.execute(
        """UPDATE analyses SET status='canceled', lease_until=NULL
        WHERE id=%s AND status = ANY(%s)""",
        (row["job_id"], list(ACTIVE)),
    )
    return Response(status_code=204)


def claim_payload(conn, root, row) -> dict | None:
    if not conn.execute(
        "SELECT 1 FROM instructional_questions WHERE id=%s",
        (row["payload"]["questionId"],),
    ).fetchone():
        return None
    return essay.claim_payload(conn, root, row)


class AIAnswer(BaseModel, extra="forbid"):
    answered: bool
    paragraphs: list[essay.AIParagraph] = Field(max_length=10)


def accept_question(conn, row, data):
    try:
        answer = AIAnswer.model_validate(data)
    except ValidationError as error:
        finish(conn, row["id"], "failed", essay.rejection(error))
        return {"ok": False}
    kept, dropped = essay.traced(answer.paragraphs, row["payload"])
    if answer.answered and not kept:
        reason = "AI output rejected: the answer could not be traced to the transcript"
        finish(conn, row["id"], "failed", reason)
        return {"ok": False}
    saved = conn.execute(
        "UPDATE instructional_questions SET answer=%s WHERE id=%s",
        (
            Jsonb({"answered": answer.answered, "paragraphs": kept}),
            row["payload"]["questionId"],
        ),
    ).rowcount
    if not saved:
        finish(conn, row["id"], "canceled", "The question was deleted.")
        return {"ok": False}
    finish(conn, row["id"], "done", essay.dropped_note(dropped))
    return {"ok": True}
