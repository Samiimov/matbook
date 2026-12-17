from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import Depends, HTTPException, Request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

DATABASE = "postgresql://postgres@db/matbook"


def initialize(database: str):
    with psycopg.connect(database) as conn:
        conn.execute(Path(__file__).with_name("schema.sql").read_text())


def connection(request: Request):
    with psycopg.connect(request.app.state.database, row_factory=dict_row) as conn:
        yield conn


Database = Annotated[psycopg.Connection, Depends(connection)]


def append_revision(conn, key, revision, draft):
    media = {step.excerptId for step in draft.steps if step.excerptId}
    if media:
        ready = conn.execute(
            "SELECT id FROM excerpts WHERE id=ANY(%s) AND status='completed'",
            (list(media),),
        )
        if ready.rowcount != len(media):
            raise HTTPException(422, "Only completed excerpts can be attached")
    conn.execute(
        "INSERT INTO revisions VALUES (%s, %s, %s)",
        (key, revision, Jsonb(draft.model_dump(mode="json"))),
    )
