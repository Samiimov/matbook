# Matbook Auto-Analysis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner clicks Analyze on a video or a folder. Matbook transcribes each video once, splits it into sections automatically, analyzes them with Codex, merges the results and publishes drafts per video, and waits out Codex usage limits by itself.

**Architecture:**
- New tables: `requests` (what was clicked), `video_runs` (one per included video), `transcripts` (one per video fingerprint), `video_meta` (durations) and `settings` (the Codex pause).
- The existing `analyses` job table gains `kind` (`section` or `transcribe`), `run_id`, `section_index` and `attempts`, so transcription and auto sections reuse claims, leases, privacy and cancellation.
- The worker loop gains `advance_one`, which moves requests and runs forward.

**Tech Stack:** The existing FastAPI, PostgreSQL, worker, runner and React stack.

**Spec:** [Auto-analysis design](../specs/2026-12-17-auto-analysis-design.md)

## Global Constraints

- **Splitting:** 12-minute target. Boundaries at the largest segment gap within ±2 minutes of the target. 1 minute of overlap. A final section under 4 minutes joins the previous one. A video under 15 minutes is one section.
- **Codex limit and attempts:** a 30-minute Codex pause on a usage limit. Two attempts for other Codex failures on auto sections. Manual analyses keep their behavior.
- **Size limits:** at most 8 techniques per result, with the rest dropped and noted. At most 200 videos per request and 6 hours per video. Transcript uploads up to 50,000 segments.
- **Ordering:** requests run first in, first out. Within a request, one video at a time, with transcription allowed for the next video only.
- **Analyze again (option A):** delete the untouched drafts (revision 1, ai-generated, not tested) from earlier automatic runs of the same video path.
- **No real Codex or Whisper.** The stand-ins gain a segments mode: `MATBOOK_TRANSCRIBER=stub` returns segments with gaps scaled to the audio length.
- **Git:** work on `feature/auto-analysis`, and commit only when asked. `bash test.sh` and Ruff must pass.

## Review Focus

- A Codex pause must not stop transcription, and must not mark sections as failed (Task 3).
- Canceling during the last section must publish nothing for that video (Tasks 3 and 4).
- Analyze again must never delete edited, verified or tested drafts (Task 4).
- A video changed or removed before its turn blocks only that video (Task 2).
- Two requests over the same folder must not analyze a video twice (Task 2).

---

### Task 1: Splitting and merging rules (pure functions)

**Files:** Create `server/sections.py` and `server/tests/test_sections.py`.

**Interfaces:**
- `split_sections(segments: list[dict], duration_ms: int) -> list[tuple[int, int]]`
- `merge_techniques(results: list[list[dict]]) -> list[dict]`. The input is each section's validated techniques (`validate_result` output, with steps that already have `excerptId`), and the output is the merged list.

- [ ] **Tests for splitting:**
  - Segments every 10 seconds over 40 minutes, with gaps of 9 s at 11:30 and 1 s elsewhere, put the first boundary at 11:30. The next section starts at 10:30.
  - A 14-minute video gives one section.
  - A 26-minute video's last 2 minutes join the previous section.
  - No segments gives `[]`.
  - Sections start at the first segment and end at the last.
- [ ] **Tests for merging:**
  - "Knee Cut Pass" (top) in sections 1 and 2 with spans 600–700 s and 690–760 s becomes one technique. Its steps are sorted, a step overlapping another by more than half is dropped, and the tags are combined.
  - The same name taught at 100 s and again at 2,000 s gives two techniques.
  - The same name with roles top and bottom gives two techniques.
  - The position comes from the first occurrence.
- [ ] Run; the tests fail. Implement; they pass.

### Task 2: Requests, runs, transcription jobs and sections

**Files:** Create `server/requests.py` and `server/tests/test_requests.py`. Modify `server/schema.sql`, `server/analysis.py`, `server/runner_api.py`, `server/worker.py` and `server/main.py`.

**Interfaces:**
- `POST /api/requests/preview` takes `{path, again}` and returns:
  - `videos: [{name, durationMs, skip: null|"analyzed"|"local-only"|"queued"}]`
  - `totalMs`, `sections` (the estimate) and `sends`
- `POST /api/requests` takes `{path, again, focus, instructor}` and returns the request.
- `GET /api/requests` lists requests, each with runs and progress.
- `POST /api/requests/{id}/pause|resume|cancel` and `POST /api/requests/{id}/retry-failed`.
- `advance_one(database, root, output) -> bool` in the worker.
- On a claim, a `transcribe` job returns `kind: "transcribe"` and `stills: []`.
- A heartbeat may carry `progress` (0–100). Posting a transcript to a `transcribe` job completes it.

- [ ] **Tests:**
  - **Preview:** two videos, one with a completed run, show `skip: "analyzed"`; `again: true` includes it; a local-only video is skipped; durations are cached.
  - **Request flow:** a request creates runs in natural order. `advance_one` creates a transcribe job for the first run only, and the worker prepares the whole-video audio. A claim returns `kind: "transcribe"`. Posting the transcript stores it per video fingerprint and creates section jobs with transcript slices. Preparing a section extracts stills only, with no audio file.
  - **Transcribing ahead:** while video 1's sections wait, video 2 gets a transcribe job, and video 3 does not.
  - **Pause and cancel:** a paused request's jobs can't be claimed. Cancel sets every pending job and run to canceled.
  - **Removed or duplicate videos:** a video removed before its turn gives a blocked run, and the request continues. A second request over the same folder skips videos that are queued.
- [ ] Run; the tests fail. Implement.
  - **Schema:** new columns default so that the existing manual analyses are unchanged.
  - **Sections:** section jobs carry `mode` from the run's confirmed mode.
  - **Manual sections:** prefill their transcript from `transcripts` when present.
- [ ] Run the backend suite; it passes, including the existing tests.

### Task 3: Codex limit, attempts and per-run publishing

**Files:** Modify `server/runner_api.py`, `server/analysis.py` and `server/worker.py`. Test in `server/tests/test_requests.py`.

- [ ] **Tests:**
  - **Codex limit:** a limit failure on an auto section returns it to `waiting` and sets the pause, so section claims return 204 while transcribe jobs are still claimable. After the pause time passes, the section is claimable again, with attempts unchanged.
  - **Other failures:** a second non-limit failure makes the section `failed`.
  - **Publishing:** when all sections are settled, the run publishes merged drafts once, using the Task 1 rules. A failed section is listed in the run's error. **Retry failed sections** publishes extra drafts only.
  - **Cancel:** canceling during the last section publishes nothing for that run.
  - **Technique cap:** a result with 9 techniques keeps 8, with a note, for manual analyses too. Update the existing test for 5 techniques accordingly.
- [ ] Implement it. Auto sections stop at `ready` after their media settles, instead of publishing individually. The run publishes in a single transaction.

### Task 4: Analyze again replaces untouched drafts

- [ ] **Test:** run 1 of `lesson.mp4` publishes drafts A and B. The owner edits B. An *again* request publishes C. A is deleted, B is kept, and C exists. Manual-section drafts of the same video are kept.
- [ ] Implement it in run publishing, within the same transaction.

### Task 5: Runner: transcribe jobs and progress

**Files:** Modify `runner/matbook_runner/{cli,transcribe}.py`, `runner/tests/test_runner.py` and `runner/tests/fake_codex.py`.

- [ ] **Tests:**
  - A `kind: "transcribe"` job downloads audio, uploads the segments and never calls Codex.
  - Heartbeats carry `progress`.
  - The stub transcriber in segments mode returns segments covering the audio duration, with a long gap every 11.5 minutes.
- [ ] Implement it. The faster-whisper path reports progress from each segment's end relative to `info.duration`.

### Task 6: Videos and Analyses screens

**Files:** Modify `web/src/{Videos,Analyses,api}.tsx` and `web/tests/analysis.spec.ts`, and add a new spec, `web/tests/auto.spec.ts`.

- [ ] **Videos page:**
  - Folders and videos each have **Analyze**, plus **Analyze part…** on videos, which opens the existing dialog.
  - Privacy moves into a collapsed `<details>` named "Advanced: what may be sent".
  - The Analyze dialog shows the preview summary (videos, skipped videos with reasons, hours, the estimated Codex calls and what is sent), plus instructor, focus notes, **Analyze again** and **Confirm**.
- [ ] **Analyses page:**
  - Requests show progress, expandable runs, and **Pause**, **Resume**, **Cancel** and **Retry failed sections**.
  - A Codex pause shows *"Waiting for the Codex limit to reset (next try HH:MM)"*.
  - Manual analyses are listed below the requests.
- [ ] **Browser test (`auto.spec.ts`, 375 px):** analyze the `Series` folder, with `Training.mp4` at 12 seconds. The preview shows 1 video. Confirm, wait for `Done`, open the draft, then check that **Analyze again** shows the previous run's draft replaced. Update the existing analysis spec for the moved privacy menu.
- [ ] Run `bash test.sh` and Ruff, update the README's AI drafts section, and hold the final review.
