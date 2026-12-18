# Matbook — activity log for analyses

Approved design · 2026-12-17 · Builds on the [auto-analysis design](2026-12-17-auto-analysis-design.md).

## Intent

"Section 2 of 4" doesn't say what's happening, how long it will take, or why something stopped. The owner wants to follow a folder or video analysis, often from a phone, through a plain-language timeline with time estimates.

## Decided with the owner

**Option A: following progress.** Each request gets a live timeline of plain-language events and an estimated time left. Option B, an expandable "Technical details" section with runner output, Codex text and FFmpeg errors, is deferred. The structured data behind each event is stored so B can be added later. Manual "Analyze part…" jobs are out of scope.

## What is shown

```text
Half Guard Series · Working · video 1 of 3 · ~25 min left
▾ Activity
 21:42  Section 2: Codex is working (1:35 so far)          ← live line, not stored
 21:40  Section 1 done: 2 techniques: Knee Cut Pass (4 steps), Backstep (3 steps)
        · 1 step dropped: outside the analyzed section
 21:38  Section 1 sent to Codex: transcript (2,140 words) + 24 stills
 21:37  Transcript ready: 312 segments, 41 min of speech → 4 sections
 21:15  Transcribing Vol 1.mp4 with Whisper
 21:14  Audio extracted from Vol 1.mp4 (45 min)
 21:14  Started: 3 videos (1 skipped) · focus "Passing only"
```

**Stored events, newest first:**
- **Requests:** started (videos, skipped count, focus), paused, resumed, canceled, finished.
- **Preparing a video:** audio extracted (with the video's length); video blocked because it moved or changed.
- **Transcription:** transcribing started; transcript ready (segments, minutes of speech, number of sections); no speech found.
- **Sections:**
  - stills ready (count);
  - sent to Codex (transcript words and stills sent);
  - done (techniques with their step counts, and each dropped item with its reason);
  - output rejected (retrying, or giving up);
  - failed (reason, and retrying or giving up);
  - Codex limit reached (with the next attempt time).
- **Publishing:** video done (drafts published, techniques merged, and any untouched earlier drafts replaced).

**The live line** (computed, not stored) shows what is running now: *"Transcribing Vol 1.mp4 … 35%"*, *"Section 2: Codex is working (1:35)"*, *"Waiting for the Codex limit to reset (next try 21:50)"*, *"Waiting for the runner"*, or *"Paused"*.

**Estimated time left** (shown when it can be computed) is the sum of:
- the rest of the current transcription, from its progress rate so far;
- the remaining sections × the average section time in this request (3 minutes until one has finished);
- videos not yet started × (their length × the measured Whisper rate, or 0.5 × length by default, plus their estimated sections × the average section time).

**Problems** read as plain sentences with what to do. These reuse the existing failure reasons, for example *"Codex not found or not signed in: run codex login, then Retry failed sections"*.

## How it works

- A table `events(id, request_id, run_id, analysis_id, at, kind, message, data jsonb)` is written in the same transaction as each state change. The changes happen in the worker (preparing, advancing, publishing) and in the runner API (claim, result, failure). `data` keeps the structured details for option B.
- `analyses.claimed_at` records when the runner took the current job, for the "Codex is working" timer.
- `GET /api/requests` adds `live`, `etaMs` and `startedAt`. `GET /api/requests/{id}/events?after=<id>` returns events newest first, at most 200.
- The **Activity** section is open by default on active requests and collapsed on finished ones. It refreshes every 2 seconds while open and active. Times are shown in local hours and minutes.

## Testing

- **Backend events:**
  - a full run's events in order;
  - a section's dropped-step reasons;
  - a Codex-limit event with the next attempt time;
  - a retrying failure and a final failure;
  - pause and cancel events;
  - `after` paging;
  - the live line and the estimate for a transcribing run.
- **Browser:** the existing folder test also opens **Activity** and sees "Transcript ready", "Section 1 done" and "drafts published", all at 375 px.
