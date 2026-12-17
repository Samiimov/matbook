# Matbook — analyze a whole video or folder automatically

Approved design · 2026-12-17 · Builds on the [AI drafts design](2026-12-17-ai-drafts-design.md) and the [standalone setup](2026-12-17-standalone-design.md).

## Intent

Choosing sections and privacy settings before every analysis is too much work. The owner wants to point at **one video or one folder** (an instructional series) and get AI-generated drafts for everything taught in it, with Matbook choosing the sections itself.

## Decided with the owner

- An **Analyze** action exists on a single video and on a folder. A folder means every video under it, subfolders included.
- Videos are split by **approach 1**: sections of about 12 minutes, cut at the longest pause near each boundary, overlapping by 1 minute. Approaches considered and rejected:
  - Codex finding the chapters first: better boundaries, but one extra Codex call per video; it can be added later.
  - The whole video in one Codex call: long input lowers accuracy and stills become too sparse.
- The owner no longer chooses sections or privacy for this flow. The default (transcript + stills) applies. The privacy settings stay available, but out of the way.

## Approved with this document

- **Confirmation.** One dialog per click. It lists how many videos and how many hours are included, how many are skipped because they were already analyzed or are set to local only, an estimate of Codex calls (one per section), that transcripts and up to 24 stills per section go to OpenAI through Codex while audio stays local, and an optional focus note that applies to every section. **Analyze again** is an explicit checkbox that includes videos analyzed before.
- **Order and skipping.** Videos are processed one at a time in natural name order (`Vol 2` before `Vol 10`). A video counts as analyzed when a completed automatic run exists for its current fingerprint (path, size and modification time). Local-only videos are skipped with a note. A video becomes **blocked** if its file disappears or changes before its turn. The rest of the folder continues.
- **Drafts appear per video.** When all sections of a video are done, that video's drafts are merged and published together. Publishing per section would show duplicates first and merge them later, rewriting guides the owner may already be reading.

## How it works

### Requests and per-video runs

- A **request** records what the owner clicked: a video or a folder path, the focus note, *analyze again*, and status *active*, *paused*, *done* or *canceled*.
- When a request is created it expands to an ordered list of **video runs**, one per included video. Videos added to the folder later are not included.
- The **Analyses** page shows requests, newest first. Each entry has a progress line, for example *"Half guard series · video 3 of 9 · section 4 of 7 · 5 drafts so far"*, the per-video state when expanded, links to drafts, and **Pause**, **Resume** and **Cancel** buttons.
- Manually chosen sections from the earlier milestone remain available as **Analyze part of a video**, and keep working as before.

### Steps for one video

1. **Prepare (worker, local):** probe the duration and extract the whole video's audio as 16 kHz mono.
2. **Transcribe (runner, local Whisper):** a new job type. The runner downloads the audio, transcribes it, and uploads segments with absolute times. It reports progress (the percentage of the duration covered) in its heartbeats, so the page can show *"Transcribing 40%"*. The transcript is stored **per video fingerprint**, so analyzing the same video again, or a manual section of it, never transcribes it twice. Transcription does not use Codex.
3. **Split (server):**
   - Target length 12 minutes. Each boundary is placed at the largest gap between transcript segments within ±2 minutes of the target.
   - Each section after the first starts 1 minute before the previous boundary.
   - A final section shorter than 4 minutes is joined to the previous one. A video under 15 minutes becomes a single section.
   - Sections cover the speech from the first to the last segment. A video with no speech completes with *"No speech found"* and creates no drafts.
4. **Analyze sections (runner, Codex):** each section becomes an analysis job of the existing kind, with its transcript slice already attached. The worker extracts only its stills, so no section audio is needed. The runner skips Whisper because the transcript is present, then calls Codex as today. Validation and step stills and loops work as today.
5. **Merge and publish (server):** once every section of the video has finished, the server groups techniques by normalized name: lowercase, with punctuation and extra spaces removed.
   - Same name with overlapping or adjacent time spans (within the 1-minute overlap): merge into one technique. Steps are sorted by start time. A step that overlaps an already kept step by more than half is dropped. Tags are combined.
   - Same name with separate time spans (taught twice in one video): keep separate drafts.

   Drafts are published as today: AI-generated, one source per video, citations, stills and loops, and "check in video" questions. Publishing happens once per video run.

### Codex usage limit

When a section's analysis fails because the Codex usage limit was reached, the server:
- does not count it as a failure: the section returns to the queue;
- sets a global **Codex pause** for 30 minutes, so no Codex job is handed out until then;
- shows *"Waiting for the Codex limit to reset (next try 21:40)"*.

Transcription jobs keep running during the pause. Other Codex failures (not signed in, timeout, rejected output) fail that section after 2 attempts. The video still publishes its other sections, and its run shows which sections failed, with **Retry failed sections**.

### Privacy, moved out of the way

The Videos page shows videos and folders with an **Analyze** button each. The privacy menu moves into a collapsed **Advanced: what may be sent** section with one-line explanations. Settings keep working as before: local-only videos are skipped, and transcript-only sends no stills. The confirmation always says what will be sent. Changing a setting while a request runs affects only sections not yet handed to the runner.

### Limits and safety

- A request covers at most 200 videos, and a video at most 6 hours.
- Each section still sends at most 24 stills.
- One runner job runs at a time.
- Disk is checked before extracting the whole audio, and the audio is deleted after transcription.
- All existing rules stay: the token, leases, the stricter of the confirmed and current privacy modes, a moved video blocking, publishing exactly once, and nothing published from canceled work.

## Testing

- All tests use generated speech-free video, the stand-in Whisper (which returns segments with chosen gaps) and the stand-in Codex.
- **Splitting rules:** tested as pure functions. Cases: a boundary at the largest gap, the overlap, joining a short final section, a short video, and no speech.
- **Merging rules:** the same technique across the overlap is merged with duplicate steps removed, the same name far apart stays separate, and tags are combined.
- **End to end:** a folder with two videos, one of them already analyzed, produces drafts for the other only. *Analyze again* includes it. A local-only video is skipped.
- **Codex limit:** the stand-in Codex in limit mode causes a pause, the section is retried after the pause, and transcription continues meanwhile.
- **Pause, resume and cancel.**
- **Browser:** analyze a folder from the Videos page and follow progress on Analyses at 375 px.

## Analyze again (owner chose option A)

When **Analyze again** republishes a video, drafts from earlier automatic runs of the same video path that are still untouched are deleted and replaced. Untouched means revision 1, AI-generated and not marked tested. Anything the owner edited, verified or tested is kept, and the new drafts are added alongside it. Drafts from manual sections are never deleted.

## Calls made after the builder review

These are the designer's calls, listed for the owner to check:

- **Failed sections and retries:** a video publishes once all its sections have either succeeded or failed twice. **Retry failed sections** runs only those sections again. Their techniques publish as extra drafts and are never merged into drafts already published.
- **Order:** requests run first in, first out. Within a request, one video is analyzed at a time. Only the *next* video may be prepared and transcribed ahead, for example during a Codex pause, which limits the disk used for whole-video audio.
- **Pause:** a job the runner already holds may finish, but no new jobs start. **Cancel:** the runner's current job is stopped through its heartbeat, unpublished sections of the current video are discarded, and drafts from videos that already finished are kept. Each video's fingerprint is checked again when its turn comes, including after resuming.
- **"Analyzed" means** the video's run finished: published, partly failed, or no speech. Blocked or canceled videos count as not analyzed. A video already in an active request is skipped by a new request.
- **Techniques per section:** for every analysis, manual ones included, the cap rises from 5 to 8. Further techniques are dropped with a note instead of the whole result being rejected.
- **Instructor:** an optional field in the confirmation that applies to every video in the request.
- **Merge key:** normalized name plus top or bottom role. The position comes from the earliest section.
- **Transcript size:** uploads accept up to 50,000 segments, enough for 6-hour videos. A manual section reuses a stored whole-video transcript if one exists, but never triggers one.

## Left to the builder

Table and endpoint names, the natural-sort implementation, the progress wording, and how the stand-in Whisper is told about gaps.
