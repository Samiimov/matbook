"""One local extraction at a time; the database lock dies with the worker."""

import shutil
import subprocess
import time
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from . import db, media

# No network inputs, manifests, external data references or automatic demuxer selection.
FORMATS = {".mp4": "mov", ".mov": "mov", ".webm": "matroska", ".mkv": "matroska"}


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


def run_one(database, root, output) -> bool:
    # Session-level advisory lock spans FFmpeg without holding a SQL transaction.
    with psycopg.connect(database, autocommit=True, row_factory=dict_row) as conn:
        if not conn.execute(
            "SELECT pg_try_advisory_lock(782041) AS acquired"
        ).fetchone()["acquired"]:
            return False
        # Any running row left without the lock was interrupted. Its outputs are not yet visible.
        row = conn.execute("""UPDATE excerpts SET status='running' WHERE id=(
            SELECT id FROM excerpts WHERE status IN ('queued','running')
            ORDER BY created_at LIMIT 1) AND status IN ('queued','running') RETURNING *""").fetchone()
        if not row:
            return False
        extract(conn, row, root, output)
        return True


if __name__ == "__main__":
    while True:
        if not run_one(db.DATABASE, media.ROOT, media.OUTPUT):
            time.sleep(2)
