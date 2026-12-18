# Activity Log Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A live, plain-language activity timeline and an estimated time left for each folder or video analysis.

**Spec:** [Activity log design](../specs/2026-12-17-activity-log-design.md)

**Global constraints:**
- Events are written in the same transaction as the state change they describe.
- Messages are plain language; structured details go in `data`.
- No change to manual analyses.
- Everything fits 375 px.
- Branch `feature/activity-log`; commit only when asked.

## Review Focus
- An event must not be logged when its transaction rolls back (for example, a claim that loses a race).
- The estimate must never be negative and must be omitted when it can't be computed.
- Polling must not slow down the Analyses page: events are fetched only while the panel is open.

### Task 1: Events and their sources
**Files:** create `server/events.py` (with `log(conn, kind, message, *, request_id=None, run_id=None, analysis_id=None, data=None)` and `GET /api/requests/{id}/events`). Modify `server/schema.sql`, `server/requests.py`, `server/runner_api.py`, `server/analysis.py` and `server/worker.py`. Test in `server/tests/test_events.py`.
- [ ] **Tests:**
  - A full single-video flow logs, in order:
    - started
    - audio extracted
    - transcribing
    - transcript ready (with section count)
    - stills ready
    - section sent (words and stills)
    - section done (techniques, plus dropped-item reasons)
    - video done (drafts)
    - finished
  - Codex limit: logs the next attempt time.
  - Failures: logs "retrying", then "giving up".
  - Pause and cancel are logged.
  - `?after=` returns only newer events.
- [ ] Implement it.
  - Each event's request is resolved through `run_id` → `video_runs.request_id`.
  - Claims set `claimed_at`.

### Task 2: Live line and estimate
- [ ] **Tests:** for a transcribing run at 25% after 60 seconds, `live` is "Transcribing Vol 1.mp4 … 25%" and `etaMs` is about 180,000. With a claimed section, the live line reads "Codex is working". A paused request reads "Paused". A finished request has no estimate.
- [ ] Implement it in `requests.summary`.

### Task 3: Activity panel
- [ ] **Browser test:** extend `web/tests/auto.spec.ts` to open **Activity** and check for "Transcript ready", "Section 1 done" and "drafts published", at 375 px.
- [ ] Implement it in `web/src/Analyses.tsx`: the live line, the estimate, and the open-by-default `<details>` that polls `/events` while open. Update the README.
- [ ] Run `bash test.sh` and Ruff, and hold the final review.
