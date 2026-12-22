"""matbook-analyze: process queued Matbook analyses on this computer.

The token comes from MATBOOK_RUNNER_TOKEN (never a command-line argument,
so it does not show up in process listings).
"""

import argparse
import base64
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

from . import claude, codex, transcribe
from .process import AIError, Cancelled
from .prompt import (
    build_chart_prompt,
    build_combine_prompt,
    build_essay_prompt,
    build_match_prompt,
    build_pick_prompt,
    build_prompt,
    build_question_prompt,
    build_search_prompt,
    build_titles_prompt,
)

# Text-only jobs: no audio and no stills. Each has a schema of the same name.
TEXT_PROMPTS = {
    "combine": build_combine_prompt,
    "match": build_match_prompt,
    "chart": build_chart_prompt,
    "essay": build_essay_prompt,
    "question": build_question_prompt,
    "titles": build_titles_prompt,
    "pick": build_pick_prompt,
    "search": build_search_prompt,
}

SCHEMA = Path(
    os.environ.get("MATBOOK_SCHEMA")
    or Path(__file__).resolve().parents[2] / "server" / "analysis_schema.json"
)


class AIs:
    """The AIs this runner can use. Each job names the one its owner chose."""

    def __init__(self, codex_bin="codex", claude_bin="claude", model="sonnet"):
        self.codex_bin, self.claude_bin, self.model = codex_bin, claude_bin, model
        self.known, self.asked = [], None

    def ready(self, every: float = 60) -> list[str]:
        """Which are signed in, asked again now and then so a new sign-in is noticed."""
        if self.asked is None or time.monotonic() - self.asked >= every:
            self.known = [
                name
                for name, signed_in in (
                    ("codex", codex.signed_in(self.codex_bin)),
                    ("claude", claude.signed_in(self.claude_bin)),
                )
                if signed_in
            ]
            self.asked = time.monotonic()
        return self.known

    def run(self, name: str, prompt, images, schema, tmp, cancelled) -> dict:
        if name == "claude":
            return claude.run_claude(
                prompt,
                images,
                schema,
                tmp,
                claude_bin=self.claude_bin,
                model=self.model,
                cancelled=cancelled,
            )
        return codex.run_codex(
            prompt, images, schema, tmp, codex_bin=self.codex_bin, cancelled=cancelled
        )


class Job:
    """One claimed job: talks to the server with the job's lease."""

    def __init__(self, client: httpx.Client, data: dict):
        self.client, self.data = client, data
        self.base = f"/api/runner/jobs/{data['id']}"
        self.headers = {"X-Lease": data["lease"]}
        self.status = "transcribing"
        self.mode = data["mode"]
        self.progress = None  # percent of the audio transcribed, for whole videos
        self.stop = threading.Event()

    def call(self, method, path, **kwargs):
        response = self.client.request(
            method, self.base + path, headers=self.headers, **kwargs
        )
        if response.status_code == 409:
            raise Cancelled()  # The server no longer considers this runner the holder.
        response.raise_for_status()
        return response

    def beat(self, status=None):
        self.status = status or self.status
        body = {"status": self.status}
        if self.progress is not None:
            body["progress"] = self.progress
        reply = self.call("POST", "/heartbeat", json=body).json()
        self.mode = reply["mode"]
        if reply["canceled"]:
            self.stop.set()
        return reply

    def report(self, percent: float):
        self.progress = max(0, min(100, int(percent)))

    def keep_alive(self, every):
        while not self.stop.wait(every):
            try:
                self.beat()
            except Cancelled:
                self.stop.set()
            except httpx.HTTPError:
                pass  # Transient; the lease outlasts several missed beats.

    def download(self, path, dest: Path):
        dest.write_bytes(self.call("GET", path).content)
        return dest


def process_text(job: Job, tmp: Path, ais: AIs):
    """An AI call without audio or video stills; chapter titles bring their small pictures."""
    data = job.data
    job.beat("analyzing")
    if job.stop.is_set():
        raise Cancelled()
    prompt = TEXT_PROMPTS[data["kind"]](data["payload"])
    images = []
    for chapter in data["payload"].get("chapters", []):
        if chapter.get("picture"):  # numbered in the prompt in this same order
            images.append(tmp / f"{chapter['label']}.jpg")
            images[-1].write_bytes(base64.b64decode(chapter["picture"]))
    result = ais.run(
        data.get("ai", "codex"),
        prompt,
        images,
        SCHEMA.with_name(f"{data['kind']}_schema.json"),
        tmp,
        job.stop.is_set,
    )
    if job.stop.is_set():
        raise Cancelled()
    job.call("POST", "/result", json=result)


def process(job: Job, tmp: Path, transcriber, ais: AIs):
    data = job.data
    if data.get("kind") in TEXT_PROMPTS:
        return process_text(job, tmp, ais)
    job.beat("transcribing")
    if job.stop.is_set():
        raise Cancelled()
    segments = data["transcript"]
    if segments is None:
        audio = job.download("/audio", tmp / "audio.flac")
        try:
            if getattr(transcriber, "supports_progress", False):
                relative = transcriber(audio, progress=job.report)
            else:
                relative = transcriber(audio)
        except Exception as error:  # Any decoder or model failure is reportable.
            raise AIError(f"Transcription failed: {error}") from error
        segments = [
            {
                "startMs": s["startMs"] + data["startMs"],
                "endMs": s["endMs"] + data["startMs"],
                "text": s["text"],
            }
            for s in relative
        ]
        job.call("POST", "/transcript", json={"segments": segments})
        if data.get("kind") == "transcribe":
            return  # A whole-video transcription ends here; sections are separate jobs.
    job.beat("analyzing")  # Recheck privacy immediately before anything is sent.
    if job.stop.is_set():
        raise Cancelled()
    if job.mode == "local-only":
        raise AIError("This video is now set to local only.")
    stills, images = [], []
    if job.mode == "transcript-stills":
        (tmp / "stills").mkdir()
        for still in data["stills"]:
            try:
                path = job.download(
                    f"/stills/{still['name']}", tmp / "stills" / still["name"]
                )
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 403:
                    raise
                # The server refused stills: the setting was tightened. Send none.
                images, stills = [], []
                break
            images.append(path)
            stills.append(still)
    result = ais.run(
        data.get("ai", "codex"),
        build_prompt(data, segments, stills),
        images,
        SCHEMA,
        tmp,
        job.stop.is_set,
    )
    if job.stop.is_set():
        raise Cancelled()
    job.call("POST", "/result", json=result)


def handle(client, data, transcriber, ais, heartbeat_every):
    job = Job(client, data)
    alive = threading.Thread(
        target=job.keep_alive, args=(heartbeat_every,), daemon=True
    )
    alive.start()
    try:
        with tempfile.TemporaryDirectory(prefix="matbook-") as tmp:
            try:
                process(job, Path(tmp), transcriber, ais)
                print(f"Analysis {data['id']}: submitted", flush=True)
            except Cancelled:
                print(f"Analysis {data['id']}: canceled", flush=True)
            except (AIError, RuntimeError, httpx.HTTPError) as error:
                reason = str(error)
                if isinstance(error, httpx.HTTPStatusError):
                    reason = (
                        f"Lost contact with Matbook (HTTP {error.response.status_code})"
                    )
                elif isinstance(error, httpx.HTTPError):
                    reason = f"Lost contact with Matbook ({error})"
                print(f"Analysis {data['id']}: {reason}", flush=True)
                try:
                    job.call("POST", "/failure", json={"reason": reason[:300]})
                except (Cancelled, httpx.HTTPError):
                    pass  # The lease lapses and the job becomes claimable again.
    finally:
        job.stop.set()
        alive.join(5)


def run(
    server: str,
    token: str,
    watch: bool,
    transcriber,
    ais: AIs | None = None,
    transport=None,
    heartbeat_every: float = 60,
    poll_every: float = 10,
) -> int:
    """Process jobs until none are left (or forever with watch). Returns jobs handled."""
    ais = ais or AIs()
    handled = 0
    with httpx.Client(
        base_url=server,
        headers={"Authorization": f"Bearer {token}"},
        transport=transport,
        timeout=httpx.Timeout(30, read=120),
    ) as client:
        while True:
            try:
                response = client.post(
                    "/api/runner/claim",
                    json={"runner": socket.gethostname(), "ais": ais.ready()},
                )
                response.raise_for_status()
            except httpx.HTTPError as error:
                if not watch:
                    raise
                print(
                    f"Cannot reach Matbook ({error}); retrying",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(poll_every)
                continue
            if response.status_code == 204:
                if not watch:
                    return handled
                time.sleep(poll_every)
                continue
            handle(client, response.json(), transcriber, ais, heartbeat_every)
            handled += 1


def token_from_environment(wait: float = 120) -> str:
    """MATBOOK_RUNNER_TOKEN, or the token file the server creates on first start."""
    token = os.environ.get("MATBOOK_RUNNER_TOKEN", "")
    path = os.environ.get("MATBOOK_RUNNER_TOKEN_FILE", "")
    if token or not path:
        return token
    deadline = time.monotonic() + wait
    while True:
        try:
            token = Path(path).read_text().strip()
        except OSError:
            token = ""
        if token or time.monotonic() >= deadline:
            return token
        time.sleep(0.2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--server", default=os.environ.get("MATBOOK_SERVER", "http://127.0.0.1:8080")
    )
    parser.add_argument(
        "--watch", action="store_true", help="keep waiting for new analyses"
    )
    parser.add_argument(
        "--poll", type=float, default=10, help="seconds between checks with --watch"
    )
    args = parser.parse_args()
    token = token_from_environment()
    if not token:
        parser.error(
            "set MATBOOK_RUNNER_TOKEN to the server's token, or MATBOOK_RUNNER_TOKEN_FILE"
            " to the token file it creates"
        )
    try:
        handled = run(
            args.server,
            token,
            args.watch,
            transcribe.from_environment(),
            AIs(
                os.environ.get("MATBOOK_CODEX_BIN") or "codex",
                os.environ.get("MATBOOK_CLAUDE_BIN") or "claude",
                os.environ.get("MATBOOK_CLAUDE_MODEL") or "sonnet",
            ),
            poll_every=max(args.poll, 0.5),
        )
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 403:
            sys.exit(
                "Matbook refused the runner token. Check MATBOOK_RUNNER_TOKEN on both sides."
            )
        sys.exit(f"Matbook error: {error}")
    except httpx.HTTPError as error:
        sys.exit(f"Cannot reach Matbook at {args.server}: {error}")
    except KeyboardInterrupt:
        sys.exit(130)
    print(f"Done: {handled} analysis(es) processed.")


if __name__ == "__main__":
    main()
