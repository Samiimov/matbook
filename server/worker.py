"""One local extraction at a time; the database lock dies with the worker."""

import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from . import db, media
from .cards import FORMATS


def duration(path: Path) -> float:
    data = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            FORMATS[path.suffix.lower()],
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        stderr=subprocess.DEVNULL,
        timeout=20,
    )
    return float(data)


def render(source, dest, at_ms, length_ms=None):
    options = (
        ["-frames:v", "1", "-q:v", "3"]
        if length_ms is None
        else [
            "-t",
            str(length_ms / 1000),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-r",
            "24",
        ]
    )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-threads",
            "2",
            "-protocol_whitelist",
            "file",
            "-f",
            FORMATS[source.suffix.lower()],
            "-ss",
            str(at_ms / 1000),
            "-i",
            str(source),
            "-map",
            "0:V:0",
            "-an",
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-threads",
            "2",
            "-vf",
            "scale=960:720:force_original_aspect_ratio=decrease:force_divisible_by=2",
            *options,
            str(dest),
        ],
        check=True,
        timeout=90,
        stderr=subprocess.DEVNULL,
    )
    if not dest.is_file() or not dest.stat().st_size:
        raise ValueError("Missing output")


def extract(conn, row, root, output):
    key = row["id"]
    still, clip = output / f"{key}.jpg", output / f"{key}.mp4"

    def finish(status, error=None):
        return (
            conn.execute(
                "UPDATE excerpts SET status=%s,error=%s WHERE id=%s AND status='running'",
                (status, error, key),
            ).rowcount
            == 1
        )

    published = False
    try:
        source = media.original(root, row["name"], row["video_id"])
        if not source:
            finish("blocked", "Source missing or changed. Select it again.")
            return
        if shutil.disk_usage(output).free < 128 * 1024**2:
            finish("blocked", "Not enough free space for extraction.")
            return
        if row["end_ms"] > duration(source) * 1000:
            finish("failed", "The loop ends after the video. Choose an earlier start.")
            return
        render(source, still, row["frame_ms"])
        if not conn.execute(
            "SELECT 1 FROM excerpts WHERE id=%s AND status='running'", (key,)
        ).fetchone():
            return
        length = row["end_ms"] - row["start_ms"]
        render(source, clip, row["start_ms"], length)
        if abs(duration(clip) * 1000 - length) > 100:
            raise ValueError("Truncated clip")
        if source != media.original(root, row["name"], row["video_id"]):
            finish("blocked", "The source changed during extraction.")
            return
        published = finish("completed")
    except (OSError, ValueError, subprocess.SubprocessError):
        finish(
            "failed", "Cannot extract video. Check the file, timestamps and disk space."
        )
    finally:
        if not published:
            still.unlink(missing_ok=True)
            clip.unlink(missing_ok=True)


@contextmanager
def locked(database):
    """Yield a connection holding the single media lock, or None if another worker has it.

    The session-level advisory lock spans FFmpeg without holding a SQL transaction.
    """
    with psycopg.connect(database, autocommit=True, row_factory=dict_row) as conn:
        if not conn.execute(
            "SELECT pg_try_advisory_lock(782041) AS acquired"
        ).fetchone()["acquired"]:
            yield None
            return
        try:
            yield conn
        finally:
            conn.execute("SELECT pg_advisory_unlock(782041)")


def run_one(database, root, output) -> bool:
    with locked(database) as conn:
        if conn is None:
            return False
        # Any running row left without the lock was interrupted. Its outputs are not yet visible.
        row = conn.execute("""UPDATE excerpts SET status='running' WHERE id=(
            SELECT id FROM excerpts WHERE status IN ('queued','running')
            ORDER BY created_at LIMIT 1) AND status IN ('queued','running') RETURNING *""").fetchone()
        if not row:
            return False
        extract(conn, row, root, output)
        return True


def has_audio(path: Path) -> bool:
    streams = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            FORMATS[path.suffix.lower()],
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(path),
        ],
        stderr=subprocess.DEVNULL,
        timeout=20,
    )
    return bool(streams.strip())


def audio_timeout(length_ms: int) -> float:
    """Seconds allowed for extracting audio: long videos on a network share need longer."""
    return max(300, length_ms / 1000 / 2)


def extract_audio(source: Path, dest: Path, start_ms: int, length_ms: int):
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-threads",
            "2",
            "-protocol_whitelist",
            "file",
            "-f",
            FORMATS[source.suffix.lower()],
            "-ss",
            str(start_ms / 1000),
            "-i",
            str(source),
            "-t",
            str(length_ms / 1000),
            "-map",
            "0:a:0",
            "-vn",
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "flac",
            str(dest),
        ],
        check=True,
        timeout=audio_timeout(length_ms),
        stderr=subprocess.DEVNULL,
    )
    if not dest.is_file() or not dest.stat().st_size:
        raise ValueError("Missing audio")


def prepare(conn, row, root, output):
    key = row["id"]
    final = output / "analysis" / str(key)
    work = output / "analysis" / f".{key}.tmp"

    from .events import base, log, plural, span

    def finish(status, error=None):
        changed = (
            conn.execute(
                "UPDATE analyses SET status=%s,error=%s WHERE id=%s AND status='preparing'",
                (status, error, key),
            ).rowcount
            == 1
        )
        if changed and error and row["run_id"]:
            log(
                conn,
                status,
                f"{base(row['name'])}: {error}",
                run_id=row["run_id"],
                analysis_id=key,
            )
        return changed

    shutil.rmtree(work, ignore_errors=True)
    try:
        source = media.original(root, row["name"], row["video_id"])
        if not source:
            finish("blocked", "Source missing or changed. Select it again.")
            return
        if shutil.disk_usage(output).free < 256 * 1024**2:
            finish("blocked", "Not enough free space for analysis.")
            return
        length_ms = round(duration(source) * 1000)
        whole = row["kind"] == "transcribe"
        if whole:
            # A whole-video transcription: the job's end is the video's length.
            from .requests import MAX_VIDEO_MS

            if length_ms > MAX_VIDEO_MS:
                finish("failed", "The video is longer than 6 hours.")
                return
            conn.execute("UPDATE analyses SET end_ms=%s WHERE id=%s", (length_ms, key))
            row = {**row, "end_ms": length_ms}
        elif row["end_ms"] > length_ms:
            finish("failed", "The section ends after the video. Choose an earlier end.")
            return
        # A section with a transcript already (from a whole-video transcription) needs no audio.
        needs_audio = row["transcript"] is None
        if needs_audio and not has_audio(source):
            finish("failed", "This video has no audio track.")
            return
        if whole and shutil.disk_usage(output).free < 1024**3:
            finish("blocked", "Not enough free space to transcribe this video.")
            return
        work.mkdir(parents=True)
        if needs_audio:
            extract_audio(
                source,
                work / "audio.flac",
                row["start_ms"],
                row["end_ms"] - row["start_ms"],
            )
        if not whole:
            from .analysis import still_times

            for at in still_times(row["start_ms"], row["end_ms"]):
                render(source, work / f"still-{at}.jpg", at)
        shutil.rmtree(final, ignore_errors=True)
        work.rename(final)
        if not finish("waiting"):
            shutil.rmtree(final, ignore_errors=True)
        elif row["run_id"] and whole:
            log(
                conn,
                "audio",
                f"Audio extracted from {base(row['name'])} ({span(length_ms)})",
                run_id=row["run_id"],
                analysis_id=key,
            )
        elif row["run_id"]:
            stills = len(list(final.glob("still-*.jpg")))
            log(
                conn,
                "stills",
                f"Section {row['section_index'] + 1}: {plural(stills, 'still')} ready",
                run_id=row["run_id"],
                analysis_id=key,
            )
    except (OSError, ValueError, subprocess.SubprocessError):
        what = "video" if row["kind"] == "transcribe" else "section"
        finish("failed", f"Cannot prepare the {what}. Check the file and disk space.")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def prepare_one(database, root, output) -> bool:
    with locked(database) as conn:
        if conn is None:
            return False
        row = conn.execute(
            "SELECT * FROM analyses WHERE status='preparing' ORDER BY created_at LIMIT 1"
        ).fetchone()
        if not row:
            return False
        (output / "analysis").mkdir(exist_ok=True)
        prepare(conn, row, root, output)
        return True


def publish_one(database, root, output) -> bool:
    """Publish one job whose step media has settled. No FFmpeg, so no media lock."""
    from .analysis import publish

    with psycopg.connect(database, row_factory=dict_row) as conn:
        for row in conn.execute(
            """SELECT * FROM analyses WHERE status='creating-media' AND published_at IS NULL
               ORDER BY created_at FOR UPDATE SKIP LOCKED"""
        ).fetchall():
            if publish(conn, row):
                return True
    return False


def advance_one(database, root, output) -> bool:
    """Move the oldest active whole-video/folder request forward by one step."""
    from .requests import advance

    with psycopg.connect(database, row_factory=dict_row) as conn:
        return advance(conn, root, output)


def work_one(database, root, output) -> bool:
    from .build import build_one
    from .indexing import index_one
    from .previews import preview_one

    return (
        run_one(database, root, output)
        or preview_one(database, root, output)
        or prepare_one(database, root, output)
        or publish_one(database, root, output)
        or advance_one(database, root, output)
        or build_one(database, root)
        or index_one(database, root)
    )


if __name__ == "__main__":
    while True:
        if not work_one(db.DATABASE, media.ROOT, media.OUTPUT):
            time.sleep(2)
