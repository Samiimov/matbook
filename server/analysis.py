from pathlib import PurePosixPath
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError, model_validator

from .db import Database, append_revision
from .editing import same_origin
from .media import catalog
from .models import Citation, Draft, Source, Step, normalize_tag
from .privacy import Mode, effective_mode, stricter

MIN_MS, MAX_MS = 10_000, 20 * 60_000
MAX_STILLS, STILL_EVERY_MS = 24, 10_000
ACTIVE = ("preparing", "waiting", "transcribing", "analyzing", "creating-media")
RETRYABLE = ("failed", "blocked", "canceled")
router = APIRouter(prefix="/api/analyses")


def still_times(start_ms: int, end_ms: int) -> list[int]:
    length = end_ms - start_ms
    step = max(STILL_EVERY_MS, -(-length // MAX_STILLS))
    return [start_ms + i * step for i in range(MAX_STILLS) if i * step < length]


class Request_(BaseModel):
    videoId: str = Field(pattern=r"^[0-9a-f]{64}$")
    startMs: int = Field(ge=0)
    endMs: int
    instructor: str = Field(default="", max_length=200)
    focus: str = Field(default="", max_length=1000)
    mode: Mode  # what the confirmation dialog showed; never loosened by the server

    @model_validator(mode="after")
    def section(self):
        if not MIN_MS <= self.endMs - self.startMs <= MAX_MS:
            raise ValueError("Choose a section of 10 seconds to 20 minutes")
        return self


FIELDS = """id, name, video_id AS "videoId", start_ms AS "startMs", end_ms AS "endMs",
    instructor, focus, mode, status, error, drafts, created_at AS "createdAt\""""


def get(conn, key):
    row = conn.execute(f"SELECT {FIELDS} FROM analyses WHERE id=%s", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown analysis")
    return row


Seconds = Annotated[float, Field(ge=0, le=86_400, allow_inf_nan=False)]


class AIStep(BaseModel, extra="forbid"):
    cue: str
    detail: str
    startSec: Seconds
    endSec: Seconds
    stillSec: Seconds
    uncertain: list[str]


class AITechnique(BaseModel, extra="forbid"):
    name: str
    position: str
    role: Literal["top", "bottom"]
    tags: list[str]
    steps: list[AIStep]


class AIResult(BaseModel, extra="forbid"):
    techniques: list[AITechnique]


MAX_TECHNIQUES, MAX_STEPS, MAX_QUESTIONS = 5, 30, 10


def loop_for(start_ms, end_ms, still_ms, section_start, section_end):
    """A 3-8 second loop from the step start, inside the section, and its still."""
    length = min(max(end_ms - start_ms, 3000), 8000)
    begin = min(start_ms, section_end - length)
    begin = max(begin, section_start)
    frame = still_ms if begin <= still_ms < begin + length else begin + length // 2
    return begin, begin + length, frame


def validate_result(data, start_ms: int, end_ms: int):
    """Return (techniques with valid steps in milliseconds, reasons for dropped items).

    Raises ValueError when the result as a whole is unusable.
    """
    try:
        parsed = AIResult.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "result"
        raise ValueError(f"AI output rejected: {where}: {first['msg']}") from None
    if len(parsed.techniques) > MAX_TECHNIQUES:
        raise ValueError("AI output rejected: at most 5 techniques are allowed")
    techniques, reasons = [], []
    for technique in parsed.techniques:
        label = technique.name.strip() or "Unnamed technique"
        if not technique.name.strip() or not technique.position.strip():
            reasons.append(f"{label}: missing name or position")
            continue
        steps = []
        for index, step in enumerate(technique.steps[:MAX_STEPS], 1):
            start, end = round(step.startSec * 1000), round(step.endSec * 1000)
            still = round(step.stillSec * 1000)
            problem = None
            if not step.cue.strip():
                problem = "blank cue"
            elif not start < end:
                problem = "start is not before end"
            elif start < start_ms or end > end_ms:
                problem = "outside the analyzed section"
            elif not start <= still <= end:
                problem = "still outside the step"
            if problem:
                reasons.append(
                    f"{label} step {index} ({step.cue.strip() or 'blank'}): {problem}"
                )
                continue
            steps.append(
                {
                    "cue": step.cue.strip()[:300],
                    "detail": step.detail.strip()[:2000],
                    "startMs": start,
                    "endMs": end,
                    "stillMs": still,
                    "uncertain": [q.strip()[:200] for q in step.uncertain if q.strip()][
                        :MAX_QUESTIONS
                    ],
                }
            )
        if len(technique.steps) > MAX_STEPS:
            reasons.append(f"{label}: only the first {MAX_STEPS} steps were kept")
        if not steps:
            reasons.append(f"{label}: no valid steps")
            continue
        tags = []
        for tag in map(normalize_tag, technique.tags):
            if (
                tag
                and not any(c.isspace() or c == "#" for c in tag)
                and tag not in tags
            ):
                tags.append(tag)
        techniques.append(
            {
                "name": technique.name.strip()[:200],
                "position": technique.position.strip()[:200],
                "role": technique.role,
                "tags": tags,
                "steps": steps,
            }
        )
    return techniques, reasons


def accept_result(conn, row, data):
    """Validate the runner's result and queue a still and loop for each step."""
    try:
        techniques, reasons = validate_result(data, row["start_ms"], row["end_ms"])
    except ValueError as error:
        conn.execute(
            """UPDATE analyses SET status='failed', error=%s, runner=NULL,
               lease_until=NULL WHERE id=%s""",
            (str(error)[:300], row["id"]),
        )
        return get(conn, row["id"])
    for technique in techniques:
        for step in technique["steps"]:
            begin, end, frame = loop_for(
                step["startMs"],
                step["endMs"],
                step["stillMs"],
                row["start_ms"],
                row["end_ms"],
            )
            step["excerptId"] = str(
                conn.execute(
                    """INSERT INTO excerpts(video_id,name,start_ms,end_ms,frame_ms)
                       VALUES (%s,%s,%s,%s,%s)
                       ON CONFLICT(video_id,start_ms,end_ms,frame_ms)
                       WHERE status IN ('queued','running','completed')
                       DO UPDATE SET name=excluded.name RETURNING id""",
                    (row["video_id"], row["name"], begin, end, frame),
                ).fetchone()["id"]
            )
    error = "; ".join(reasons)[:300] or None
    conn.execute(
        """UPDATE analyses SET result=%s, error=%s, status='creating-media', runner=NULL,
           lease_until=NULL WHERE id=%s""",
        (Jsonb(techniques), error, row["id"]),
    )
    return get(conn, row["id"])


def time_label(ms):
    return f"{ms // 60000}:{ms // 1000 % 60:02d}"


def publish(conn, row):
    """Create the drafts for a job whose media has settled. Returns False to wait."""
    techniques = row["result"] or []
    ids = [s["excerptId"] for t in techniques for s in t["steps"]]
    states = {
        str(r["id"]): r["status"]
        for r in conn.execute(
            "SELECT id, status FROM excerpts WHERE id = ANY(%s::uuid[])", (ids,)
        )
    }
    if any(states.get(i) in ("queued", "running") for i in ids):
        return False
    drafts = []
    source = Source(
        id="video",
        title=PurePosixPath(row["name"]).name,
        instructor=row["instructor"],
        notes=f"AI draft from {time_label(row['start_ms'])}–{time_label(row['end_ms'])}"
        + (f". Focus: {row['focus']}" if row["focus"] else ""),
    )
    for technique in techniques:
        steps = [
            Step(
                cue=s["cue"],
                detail=s["detail"],
                excerptId=s["excerptId"]
                if states.get(s["excerptId"]) == "completed"
                else None,
                citations=[
                    Citation(sourceId="video", startMs=s["startMs"], endMs=s["endMs"])
                ],
                uncertain=s["uncertain"],
            )
            for s in technique["steps"]
        ]
        draft = Draft(
            name=technique["name"],
            position=technique["position"],
            role=technique["role"],
            tags=technique["tags"],
            steps=steps,
            sources=[source],
        )
        key = uuid4()
        conn.execute(
            "INSERT INTO techniques(id, status) VALUES (%s, 'ai-generated')", (key,)
        )
        append_revision(conn, key, 1, draft)
        drafts.append(key)
    error = row["error"]
    if not techniques and not error:
        error = "No techniques were found in this section."
    conn.execute(
        """UPDATE analyses SET drafts=%s, published_at=now(), status='done', error=%s
           WHERE id=%s""",
        (drafts, error, row["id"]),
    )
    return True


@router.post("", status_code=202, dependencies=[Depends(same_origin)])
def create(data: Request_, request: Request, conn: Database):
    root = request.app.state.media_root
    path = catalog(root).get(data.videoId)
    if not path:
        raise HTTPException(404, "Source missing or changed")
    name = path.relative_to(root).as_posix()
    current, _ = effective_mode(conn, name)
    mode = stricter(data.mode, current)
    if mode == "local-only":
        raise HTTPException(409, "This video is set to local only.")
    return conn.execute(
        f"""INSERT INTO analyses(video_id,name,start_ms,end_ms,instructor,focus,mode)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING {FIELDS}""",
        (
            data.videoId,
            name,
            data.startMs,
            data.endMs,
            data.instructor.strip(),
            data.focus.strip(),
            mode,
        ),
    ).fetchone()


@router.get("")
def listing(conn: Database):
    return conn.execute(
        f"SELECT {FIELDS} FROM analyses ORDER BY created_at DESC LIMIT 200"
    ).fetchall()


@router.get("/{key}")
def detail(key: UUID, conn: Database):
    return get(conn, key)


@router.post("/{key}/cancel", dependencies=[Depends(same_origin)])
def cancel(key: UUID, conn: Database):
    conn.execute(
        # Keep runner so a runner holding this job learns of the cancellation.
        """UPDATE analyses SET status='canceled', lease_until=NULL
           WHERE id=%s AND status = ANY(%s) AND published_at IS NULL""",
        (key, list(ACTIVE)),
    )
    return get(conn, key)


@router.post("/{key}/retry", dependencies=[Depends(same_origin)])
def retry(key: UUID, conn: Database):
    conn.execute(
        """UPDATE analyses SET status='preparing', error=NULL, result=NULL,
               runner=NULL, lease_until=NULL
           WHERE id=%s AND status = ANY(%s) AND published_at IS NULL""",
        (key, list(RETRYABLE)),
    )
    return get(conn, key)
