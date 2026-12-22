from pathlib import PurePosixPath
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError, model_validator

from .ai import NAMES, Ai
from .combine import TEXT_KINDS
from .db import Database, append_revision
from .editing import same_origin
from .events import base, log, plural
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
    ai: Ai = "codex"

    @model_validator(mode="after")
    def section(self):
        if not MIN_MS <= self.endMs - self.startMs <= MAX_MS:
            raise ValueError("Choose a section of 10 seconds to 20 minutes")
        return self


FIELDS = """id, kind, target_id AS "targetId", name, video_id AS "videoId", start_ms AS "startMs", end_ms AS "endMs",
    instructor, focus, mode, ai, status, error, drafts, created_at AS "createdAt\""""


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


MAX_TECHNIQUES, MAX_STEPS, MAX_QUESTIONS = 8, 30, 10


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
    techniques, reasons = [], []
    for technique in parsed.techniques[:MAX_TECHNIQUES]:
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
    if len(parsed.techniques) > MAX_TECHNIQUES:
        reasons.append(f"Only the first {MAX_TECHNIQUES} techniques were kept.")
    return techniques, reasons


def accept_result(conn, row, data):
    """Validate the runner's result and queue a still and loop for each step."""
    try:
        techniques, reasons = validate_result(data, row["start_ms"], row["end_ms"])
    except ValueError as error:
        if row["run_id"] is not None:
            # Sections of whole-video runs get a second attempt, as for other failures.
            from .runner_api import SECTION_ATTEMPTS, log_failure

            attempts = row["attempts"] + 1
            status = "waiting" if attempts < SECTION_ATTEMPTS else "failed"
            log_failure(conn, row, str(error)[:300], status)
            conn.execute(
                """UPDATE analyses SET status=%s, attempts=%s, error=%s, runner=NULL,
                   lease_until=NULL, finished_at=CASE WHEN %s='failed' THEN now() END
                   WHERE id=%s""",
                (status, attempts, str(error)[:300], status, row["id"]),
            )
            return get(conn, row["id"])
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
    if row["run_id"] is not None:
        found = ", ".join(
            f"{t['name']} ({plural(len(t['steps']), 'step')})" for t in techniques
        )
        log(
            conn,
            "section-done",
            f"Section {row['section_index'] + 1} done: "
            + (
                f"{plural(len(techniques), 'technique')}: {found}"
                if techniques
                else "no techniques found"
            )
            + (f" · dropped: {'; '.join(reasons)}" if reasons else ""),
            run_id=row["run_id"],
            analysis_id=row["id"],
            data={"techniques": [t["name"] for t in techniques], "dropped": reasons},
        )
    conn.execute(
        """UPDATE analyses SET result=%s, error=%s, status='creating-media', runner=NULL,
           lease_until=NULL, finished_at=now() WHERE id=%s""",
        (Jsonb(techniques), error, row["id"]),
    )
    return get(conn, row["id"])


def time_label(ms):
    return f"{ms // 60000}:{ms // 1000 % 60:02d}"


def excerpt_states(conn, techniques):
    ids = [s["excerptId"] for t in techniques for s in t["steps"]]
    return ids, {
        str(r["id"]): r["status"]
        for r in conn.execute(
            "SELECT id, status FROM excerpts WHERE id = ANY(%s::uuid[])", (ids,)
        )
    }


def create_drafts(conn, techniques, states, source: Source) -> list:
    """Insert AI-generated techniques (revision 1) with their settled step media."""
    drafts = []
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
            "INSERT INTO techniques(id, status, origin) VALUES (%s, 'ai-generated', 'analysis')",
            (key,),
        )
        append_revision(conn, key, 1, draft)
        drafts.append(key)
    from .grouping import auto_group, suggest

    for key in drafts:
        auto_group(conn, key)
    if drafts:
        suggest(conn, drafts)
    return drafts


def publish(conn, row):
    """Create the drafts for a job whose media has settled. Returns False to wait.

    Sections of a whole-video run only become `ready`; the run publishes them together.
    """
    techniques = row["result"] or []
    ids, states = excerpt_states(conn, techniques)
    if any(states.get(i) in ("queued", "running") for i in ids):
        return False
    if row["run_id"] is not None:
        conn.execute("UPDATE analyses SET status='ready' WHERE id=%s", (row["id"],))
        return True
    source = Source(
        id="video",
        title=PurePosixPath(row["name"]).name,
        instructor=row["instructor"],
        notes=f"AI draft by {NAMES[row['ai']]} from {time_label(row['start_ms'])}–{time_label(row['end_ms'])}"
        + (f". Focus: {row['focus']}" if row["focus"] else ""),
    )
    drafts = create_drafts(conn, techniques, states, source)
    error = row["error"]
    if not techniques and not error:
        error = "No techniques were found in this section."
    conn.execute(
        """UPDATE analyses SET drafts=%s, published_at=now(), status='done', error=%s
           WHERE id=%s""",
        (drafts, error, row["id"]),
    )
    return True


SETTLED = ("ready", "failed", "canceled", "blocked", "done")


def publish_run(conn, request, run) -> bool:
    """Publish a whole-video run once every section has settled: merged, exactly once."""
    from .sections import merge_techniques

    sections = conn.execute(
        """SELECT * FROM analyses WHERE run_id=%s AND kind='section'
           ORDER BY section_index FOR UPDATE""",
        (run["id"],),
    ).fetchall()
    if run["published_at"] or any(s["status"] not in SETTLED for s in sections):
        return False
    ready = [s for s in sections if s["status"] == "ready"]
    techniques = merge_techniques([s["result"] or [] for s in ready])
    _, states = excerpt_states(conn, techniques)
    source = Source(
        id="video",
        title=PurePosixPath(run["name"]).name,
        instructor=request["instructor"],
        notes=f"AI draft by {NAMES[request['ai']]} from the whole video"
        + (f". Focus: {request['focus']}" if request["focus"] else ""),
    )
    replaced = 0
    if request["again"] and not run["retry_of"] and techniques:
        # Only when there is something to replace them with.
        replaced = replace_untouched(conn, run)
    drafts = create_drafts(conn, techniques, states, source)
    problems = [
        f"Section {s['section_index'] + 1} {s['status']}: {s['error'] or 'no details'}"
        for s in sections
        if s["status"] != "ready"
    ]
    notes = [n for s in ready if s["error"] for n in [s["error"]]]
    if not techniques and not problems:
        problems.append("No techniques were found in this video.")
    # A run with no successful section is "failed", so a later analysis offers it again.
    status = "done" if ready or not sections else "failed"
    found = sum(len(s["result"] or []) for s in ready)
    failed = sum(1 for s in sections if s["status"] != "ready")
    merged = found - len(techniques)
    log(
        conn,
        "published",
        f"{base(run['name'])} done: {plural(len(drafts), 'draft')} published"
        + (f" · {merged} merged across sections" if merged > 0 else "")
        + (
            f" · {plural(replaced, 'untouched earlier draft')} replaced"
            if replaced
            else ""
        )
        + (f" · {plural(failed, 'section')} failed" if failed else "")
        if status == "done"
        else f"{base(run['name'])} failed: no section succeeded",
        run_id=run["id"],
        data={
            "drafts": [str(d) for d in drafts],
            "merged": merged,
            "replaced": replaced,
        },
    )
    conn.execute(
        """UPDATE video_runs SET drafts=%s, published_at=now(), status=%s, error=%s
           WHERE id=%s""",
        (drafts, status, "; ".join(problems + notes)[:1000] or None, run["id"]),
    )
    return True


def replace_untouched(conn, run):
    """Analyze again: delete earlier automatic drafts of this video the owner never touched.

    Untouched: still revision 1, AI-generated and not marked tested. Anything edited,
    verified or tested stays. Drafts from manual sections are never listed in runs.
    """
    return conn.execute(
        """DELETE FROM techniques WHERE revision = 1 AND status = 'ai-generated' AND NOT tested
           AND id IN (SELECT unnest(drafts) FROM video_runs
                      WHERE name = %s AND id <> %s AND published_at IS NOT NULL)""",
        (run["name"], run["id"]),
    ).rowcount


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
        f"""INSERT INTO analyses(video_id,name,start_ms,end_ms,instructor,focus,mode,ai)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {FIELDS}""",
        (
            data.videoId,
            name,
            data.startMs,
            data.endMs,
            data.instructor.strip(),
            data.focus.strip(),
            mode,
            data.ai,
        ),
    ).fetchone()


@router.get("")
def listing(conn: Database):
    return conn.execute(
        f"SELECT {FIELDS} FROM analyses WHERE run_id IS NULL AND kind IN ('section', 'chart', 'essay', 'question', 'titles', 'pick', 'search') ORDER BY created_at DESC LIMIT 200"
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
    # Serialize chapter retries with confirmation. An older failed part must not
    # be reactivated after it has already been resubmitted from Chapters.
    chapter = conn.execute(
        """SELECT c.video_id FROM chapter_indexes c JOIN analyses a
        ON a.video_id=c.video_id WHERE a.id=%s AND a.chapter_start_ms IS NOT NULL
        FOR UPDATE OF c""",
        (key,),
    ).fetchone()
    if (
        chapter
        and conn.execute(
            """SELECT 1 FROM analyses a JOIN analyses newer
        USING(video_id,chapter_start_ms,chapter_end_ms,start_ms,end_ms)
        WHERE a.id=%s AND newer.created_at>a.created_at""",
            (key,),
        ).fetchone()
    ):
        raise HTTPException(409, "A newer chapter analysis exists. Check Chapters.")
    conn.execute(
        # Text-only jobs have no video to prepare; the runner's claim rechecks their privacy.
        """UPDATE analyses SET error=NULL, status=CASE WHEN kind = ANY(%s)
                   THEN 'waiting' ELSE 'preparing' END, result=NULL,
               runner=NULL, lease_until=NULL
           WHERE id=%s AND status = ANY(%s) AND published_at IS NULL""",
        (list(TEXT_KINDS), key, list(RETRYABLE)),
    )
    return get(conn, key)
