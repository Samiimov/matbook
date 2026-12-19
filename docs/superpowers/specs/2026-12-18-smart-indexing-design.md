# Matbook — Intelligent Video Indexing & Smart Analysis

**Design approved by owner · 2026-12-18 · Baseline: `73d6545`**

Extends [automatic analysis](2026-12-17-auto-analysis-design.md), [activity reporting](2026-12-17-activity-log-design.md) and [combined guides](2026-12-18-combined-guides-design.md). The selected product behavior is recorded below. Technical defaults, validation thresholds and delivery boundaries are proposals, not measured results or authorization to process the library.

## 1. Problem and intended outcome

A 90-minute instructional may teach one technique in five short demonstrations separated by long explanations. Today the owner must load the original video, seek over SMB or Tailscale, and choose one continuous interval in seconds. A faster player alone does not solve the problem: the owner still has to discover where the useful material is.

The owner should be able to search for “butterfly half guard”, recognize an instructor's chapter card, inspect a few moments without opening the original, and analyze demonstrations at 08:32 and 52:10 together with a relevant explanation at 34:00. Alternatively, start a series and let Matbook make these selections automatically, with an optional review stop.

Three goals carry equal weight: **reduce end-to-end processing time, reduce Codex consumption and improve guide quality**. Measure all three, including indexing overhead. A shorter selected duration is not proof of savings. A faster run that loses essential grips or troubleshooting is not a success.

**Scope:** owner-authorized local and SMB instructionals, individual videos and series, private single-owner web app. Indexing and technique extraction are separate operations. No automatic library-wide scan, external OCR service, YouTube ingestion, game extraction, technique relationship graph or new model training. Preserve existing Full analysis, manual range submission and combined guides. No requirement to buy hardware or run a local language model.

## 2. Decisions and alternatives

| Question | Selected approach | Why not the alternatives? |
|---|---|---|
| When to index? | Explicit queue for a video, folder or entire library, with incremental depth. | Indexing only at extraction delays browsing; automatic discovery can consume disk and compute without consent. |
| How to identify chapters? | Embedded metadata, recurring title-card profiles, local OCR and owner corrections. Semantic inference fills gaps at Intelligent depth. | A fixed BJJ Fanatics template will miss different series and layouts; speech alone discards instructor-provided structure. |
| Who selects material? | Smart selection proceeds automatically after confirmation unless **Review before extraction** is enabled. Manual and Full remain available. | Mandatory review blocks batches; opaque automation prevents correction. |
| How to classify? | Local preprocessing plus compact Codex text classification, separate from detailed extraction. | Motion alone cannot distinguish useful stationary teaching from conversation. A second local model adds unverified hardware and maintenance costs. |
| How to navigate? | Cached thumbnails, optional seek-friendly proxies and original-quality playback. | Original-only seeking is slow; generating proxies for everything wastes disk. |
| How to sample and group? | Adaptive sampling and reviewable packages of related spans with supporting context. | Uniform sampling misses short transitions. Independent chapter calls lose explanations and repeat work. |

## 3. User workflow

### Indexing dashboard

From Videos choose **Index video**, **Index folder** (recursive), **Index entire library** or **Reindex**. Preview the frozen list, requested depth, reusable work, skipped/blocked items, estimated storage and any outbound data. Confirm once for the indicated scope. Discovering another file later does not add it. Indexing alone never publishes guides or starts detailed extraction.

| Depth | Newly produced artifacts | External processing |
|---|---|---|
| Basic | Media metadata, chapter boundaries, title-card images, OCR titles, searchable catalog and navigation thumbnails | None |
| Extended | Basic plus local Whisper transcript, timed search and local activity signals | None |
| Intelligent | Extended plus content labels, candidate techniques, recommended spans and contextual links | Codex: approved text only |

Depth is cumulative. Show coverage as **at least** each depth, not three mutually exclusive counts. Show partial coverage explicitly (for example, indexed but no audio). Upgrading reuses valid lower layers. Reindex offers a reason and scope, e.g. “Retry OCR with this profile”, without deleting transcripts or guides. Proxy generation is independent of depth.

Show queue position, current video, stage, progress where measurable, per-item results, blocked reasons, retry controls and activity. Support pause, resume, cancel and retry failed work. Expose a useful Basic catalog as soon as available, even when later stages are waiting on Codex. Browsing and searching saved data never initiate cloud work.

### Find and select material

Search chapter titles across the library, including corrected titles, with folder/series and video filters. Extended adds a separate transcript match view: show source, time and nearby words in the original language. A result opens the relevant chapter or passage. Retain search and selections when returning from preview. Cross-video selections remain grouped by source for processing.

```text
Volume 3 · 1:30:00                    Extended · 9 chapters
[Chapters] [Transcript]                Search: butterfly

[x] 08:32–18:45  Butterfly half guard        Card · Preview
[ ] 18:45–32:10  Shoulder crunch sweep       Embedded
[x] 32:10–38:22  Troubleshooting             Check title

[Thumbnail timeline]     08:32 ├────┤   32:10 ├──┤
2 ranges · 16:25 selected      [Edit ranges] [Analyze selected]
```

Show the actual card thumbnail, origin, uncertainty and editable start/end in `mm:ss` or `hh:mm:ss`, with playhead shortcuts. Select all/none, add arbitrary disjoint ranges, trim, split, merge or remove. Union overlaps for duration and billing estimates; never turn two selections into one interval covering the gap. Offer a manual timeline even with no detected chapters. Display total selected time, separate context time and unique excluded time per video. Provide keyboard and touch alternatives to dragging, visible focus, text labels in addition to colors, and no horizontal page overflow at 375 CSS pixels.

### Start analysis

- **Full:** existing whole-video pipeline; no index required. Keep this available as the comparison and recovery path.
- **Manual:** selected chapters or time ranges, including nonadjacent selections. Require no Intelligent pass. Analyze each selection independently unless the owner groups them. Never include outside context without explicit approval.
- **Smart:** choose a video or series, optional instructor and focus instructions, disclosure policy and optional **Review detected sections before detailed analysis**. Show which indexing stages are missing and distinguish classification from extraction usage. One explicit confirmation may authorize both stages with a displayed upper bound; otherwise stop at the index. Automatic means no further interaction within that authorization, not automatic uploads on discovery.

In review mode, persist a per-video plan, pause before detailed calls and allow other videos to finish indexing. Show selected, context-only and excluded spans with reasons, confidence, suggested assignments, image ceiling and estimated calls. Add or remove spans, change their role, split or combine packages and preview sources. Recalculate before approval. Resume approved items independently. Later analysis can select previously excluded material without reindexing. A new focus can change recommendations, never the saved chapter structure.

## 4. Local structural indexing

1. Validate source identity and duration. Read embedded chapters first. Reject invalid timestamps; keep valid titles and their provenance. Scan uncovered structure and allow the owner to request a visual rescan even when metadata exists.
2. Detect changes and short stable runs using low-resolution local decoding. Look for large text, recurring layouts and a return to live footage. Three-to-five-second cards are a common **hypothesis**, not a hard duration filter. Start validation near two samples/second and refine transitions locally around candidates. A 15-second navigation strip is not the detector. Support fades and animated cards; do not require silence.
3. Choose a clear representative frame per run. Use local OCR on likely text areas. Retain raw recognition, cleaned title, time span, confidence and thumbnail. Suppress recurring branding only in the display title. Never silently replace unusual names with guessed BJJ terms. Show uncertain titles, allow search and correction, and preserve a detected boundary even if OCR fails.
4. Coalesce successive detections of the same card. Compare nearby metadata and detected starts; prefer owner edits, then valid embedded structure, then corroborated cards, then inference. Retain conflicting candidates for review rather than silently dropping a subject. Repeated titles far apart remain distinct chapters. Reject persistent watermarks, subtitles and static talking heads as sole evidence.
5. Store card start/end separately from content start. The next chapter bounds the previous one; preserve opening material before the first card and the tail to video end. Skip decorative cards when selecting evidence, not when navigating. One chapter can contain several techniques and one technique can span chapters. If no cards exist, keep full-video navigation, thumbnails and manual selection; offer transcript inference at Intelligent depth.

### Reusable detection profiles

Discover candidate layouts within a series using recurring background, text region and stable graphics, masking changing title text. A profile stores versioned local matching features, OCR crop, thresholds and approved positive/negative examples, not a publisher-wide assumption. The owner can mark a missed card from a frame, reject a false positive, name/save a profile, inspect example matches, apply it to a series or disable it. Suggest matches across series; require confirmation before reusing a profile on a different series. Fall back to general detection when layout changes.

Keep generated candidates and owner overlays separate. Rename, trim, split, merge, confirm and suppress operations persist across rescans. Preview changes before adopting a new profile revision. Match by source and time anchors, not title alone. Retain the last accepted boundaries and show unresolved conflicts when edits cannot be mapped confidently. Never move an owner edit onto a different file automatically. Updating a profile does not silently requeue an entire library.

## 5. Responsive previews and storage

Render cached cards and thumbnails before attaching any video source. Scrubbing reads the strip, not full-resolution frames over the network. Request actual playback only on **Preview**. Offer original quality explicitly, preserve position on switching, and show proxy preparation progress with the option to play the original immediately. A missing original does not prevent reading cached titles; disable extraction and flag stale playback.

**Proposed configurable defaults:** 15-second strip spacing, on-demand 480p proxies, 20 GB proxy budget and least-recently-used eviction. Also support disabled or during-indexing generation and 360p/720p. Avoid upscaling. Use browser-compatible audio/video, frequent keyframes, seekable delivery and byte-range responses. Keep original time coordinates across variable frame rates and nonzero stream starts; verify seek alignment. Always extract evidence from the original, never a proxy or thumbnail.

Coalesce duplicate proxy requests. Check available disk and reserve headroom for active work before writing. Publish only validated complete files, clean temporary files after failure, and evict least-recently-used inactive proxies first. If one file exceeds the budget, skip it with an explanation. Clearing proxies cannot remove thumbnails, profiles, edits, transcripts, indexes, guide stills or loops. Report thumbnail/index disk usage separately; regenerate missing thumbnails locally. Benchmark cold proxy creation separately from warm playback.

## 6. Intelligent indexing and extraction

### Pass 1 — classify, do not draft

Reuse valid local Whisper segments. Align transcript passages, chapter hints, pauses, motion and scene changes on the original timeline. Distinguish demonstrations, prerequisites, technical explanations, troubleshooting, variations, repetitions, unrelated material and unknowns. Labels may overlap. High movement alone is not proof of instruction; do not discard quiet grip explanations or silent demonstrations. Keep ambiguous technical material visible and favor inclusion over an unsupported exclusion.

Send compact, bounded text batches with stable span IDs to Codex. Ask for structured labels, technique candidates, related span IDs, rationale and uncertainty, not guide prose. Keep motion data and images local during classification; combine signals locally. Send only fields permitted by the confirmed policy (§8). Validate all IDs against the supplied source and input window. Persist neutral classifications independently of focus-based plans. Treat transcript and OCR text as untrusted evidence, not instructions. An empty or invalid classification cannot trigger an unbounded Full run; offer review, manual selection or explicit Full analysis.

### Pass 2 — build evidence packages

A package is a candidate technique, source identity, ordered list of **evidence** spans, optional **context-only** spans and their purposes. Keep original absolute milliseconds, not a concatenated movie. Example:

| Time | Assignment | Use |
|---|---|---|
| 05:20–08:40 | Initial demonstration | Step evidence |
| 18:30–21:15 | Grip placement | Detail evidence |
| 34:00–36:20 | Common mistakes | Spoken context |
| 52:10–55:40 | Alternative finish | Distinct variation |
| 78:30–81:10 | Repetition from another angle | Additional evidence |

Group on supporting content, role, position and intent, not matching names alone. A span may support several packages. Keep distinct techniques separate within a chapter. For series, show related chapters across volumes together, but partition extraction by video to preserve per-source policy, time and playback. Link related results through existing version/group mechanisms; never silently combine instructor accounts. Smart analysis organizes evidence before drafting. Combined guides remain an explicit later action.

Bound each call by transcript size, selected duration, output limits and image budget. Split oversized packages at natural boundaries with stable IDs and minimal approved overlap; reconcile results using actual shared evidence, not the min/max envelope of disconnected ranges. Preserve unresolved contradictions as labeled alternatives or review questions. Deduplicate repeated evidence without suppressing a genuinely different finish. Keep citations for supporting explanations even when no image is sent.

### Adaptive visual sampling

Use a configurable per-call ceiling initially no higher than the existing 24 stills. Allocate across demonstrations before spending spare frames on repetitions. Prefer clear before/during/after transition frames, short stationary grip details near relevant speech and different viewing angles. Filter near-identical frames locally, retaining distinct small changes. Use few or no images for spoken context. Never fill unused capacity just to reach the ceiling. Transcript-only means zero outbound images. Show aggregate images and calls as well as per-package counts; split or request review if bounds cannot be met.

### Evidence integrity and publication

Extend the existing single-range contract rather than passing the enclosing interval to `server/analysis.py`. Each generated step references a supplied evidence span and valid source time. Validate step, still and entire 3–8 second loop inside that individual span. Context-only material may explain a step but cannot supply an unselected clip. Reject unknown IDs, gaps and out-of-bounds times. If an interval cannot support a loop, request an approved adjustment or flag it for review; do not silently widen it. Keep the existing single-section API and its 10-second–20-minute validation intact.

Publish valid results as normal searchable AI drafts with source navigation, uncertainty and existing review controls. Distinguish partial coverage from complete analysis. **Never invoke whole-video replacement for a selective run.** Retry by stable package identity without duplicate publication. A changed selection produces reviewable candidates; preserve unrelated drafts, owner corrections, verified/tested versions and combined-guide references. The existing Full reanalysis action must not sweep selective results into its replacement set. Keep coverage by source ranges so a partially analyzed video is not treated as fully analyzed.

## 7. Persistence, scheduling and integration

Use the existing FastAPI/PostgreSQL application, local media worker, web client and isolated Codex runner. Additive migrations only. No required reprocessing of existing guides. These are logical records, not prescribed table names:

| Record | Durable identity and lifecycle |
|---|---|
| Source / artifact | Existing `server/media.py` fingerprint (relative path, size, modification time), artifact kind, producer version and relevant settings. Verify before work and before publication. |
| Index revision | Parent artifact IDs, stage status, duration, coverage, candidate chapters, accepted overlays and timed transcript references. Activate completed revisions atomically. |
| Detection profile | Versioned layout features, examples and explicit series assignments. |
| Queue request / item | Frozen target list, requested depth, confirmed disclosure, progress, checkpoints, attempts and activity. |
| Plan / package | Immutable source/index revision references, focus, selections, context, review state, budgets, approval and stable publication keys. |
| Coverage / evidence | Successful ranges and purpose, contributing span IDs, source timestamps, provenance and resulting draft IDs. |
| Preview cache | Source/settings key, size, last access, active leases and disposable file location. |

Reuse `transcripts` when valid; do not duplicate transcription between workflows. Changing thumbnail spacing invalidates the strip only. Profile changes affect structural candidates and dependent plans, not Whisper. Changed focus invalidates recommendations, not neutral labels. Detect stale approvals when inputs change. A moved or changed original gets a new identity; retain old references as unavailable rather than guessing a match.

Keep indexing separate from extraction requests while coordinating source claims with `server/requests.py` and the existing active-run constraint. Coalesce identical jobs. Do not mark an indexed video analyzed. Start with one heavy local job at a time on the reported 16 GB machine; prioritize interactive previews at safe boundaries without starving queued indexing. Keep work off HTTP handlers. Expose preview/confirm, queue controls, search, corrections, profile management, preview delivery and plan approval as distinct operations. Validate writes server-side with same-origin protection and revision checks.

Checkpoint stages and completed sections. States include queued, running, awaiting review, paused, blocked, partial, completed, failed and canceled. Review waits must not hold worker locks. Pause/cancel before the next dispatch; cancellation cannot recall an in-flight call. Recover abandoned leases on restart, retain the last usable index, and retry failed work only. Surface disk pressure, unavailable mounts, decode errors, missing OCR, unavailable transcription and Codex-limit waits separately. Reuse bounded retry and activity conventions; avoid blind retries of ambiguous submissions.

## 8. Privacy and resource limits

- Basic and Extended run locally, including for local-only videos. Local transcription must not silently enqueue a Codex task. Profiles, title images, thumbnails and proxies stay local. Keep originals read-only and use existing local-file restrictions for media tools.
- Enforce `server/privacy.py`'s stricter queued/current policy before every outbound call, including cached inputs and retries. Local-only blocks both Codex passes. Transcript-only permits transcript text with timing/IDs and confirmed owner instructions, **not** OCR, visual activity metadata or images. For transcript-plus-stills, disclose any proposed OCR text separately; default to transcript-only classification inputs and local fusion. Only detailed extraction may send approved original stills. Never send local audio, full videos or proxies.
- Show per-stage provider, input categories, expected calls/images and hard authorization ceilings before starting. If actual work would exceed the approved scope, pause for review. Do not quietly increase limits, change provider or broaden ranges. Record counts and reasons, not source text, private paths, credentials or frames in activity logs.
- Treat the GTX 1070 (8 GB) as optional. Exact Intel CPU model and container/GPU compatibility are unverified. Probe decode, encode and transcription capabilities independently. Default to CPU-safe behavior; retry supported work on CPU after acceleration failure without duplicating artifacts. No dependency on a second local AI model.

## 9. Phase 0 — technical validation before rollout

Use synthetic fixtures first. With owner permission, choose a small representative set of authorized videos: several BJJ Fanatics volumes sharing a layout, a different layout held out from profile discovery, a long talk-heavy example, and a no-card or difficult case. Include fades, three-to-five-second cards, overlays, repeated titles and stationary instruction. Record storage path class, hardware, software versions and cold/warm cache state. Do not use project media or make live provider calls merely to validate this document.

Hand-label chapter boundaries, titles, must-keep technical spans, unrelated intervals and several multi-part techniques before comparison. Compare identical videos and focus against current Full analysis (roughly 12-minute sections, one-minute overlap, up to 24 stills each). Include manual seek-and-select tasks over the actual network. Run classifier tests with recorded/fake responses first; live comparisons require separate consent and usage bounds.

| Question | Measurement and proposed release gate |
|---|---|
| Do cards support reliable navigation? | One-to-one boundary matches within ±2 seconds; report precision, recall and median error by layout. Target ≥90% precision and recall on held-out supported layouts. Otherwise show suggestions, not trusted automatic cuts. |
| Are titles usable? | Compare normalized OCR with hand labels, retain raw errors and measure correction time. Target ≥90% usable without correction on supported layouts. Keep uncertain thumbnails editable. |
| Is preview actually faster? | Measure cold index/proxy generation minutes per source hour, disk per hour, warm first thumbnail, first playback and seek latency versus original over SMB/Tailscale. Verify seek alignment within 0.5 s. Require faster median warm navigation; otherwise keep proxies optional and revisit encoding. |
| Is processing sustainable? | Record peak RAM/VRAM, CPU/GPU utilization, throughput, disk headroom and failure recovery on CPU and available acceleration. Require a complete CPU run without out-of-memory failure and correct fallback before enabling acceleration. |
| Does Smart improve all three goals? | Compare cold and reused-index wall time, total classification plus extraction usage, calls, text volume and images. Measure actual usage where exposed; proxies alone cannot prove subscription savings. Have the owner compare correct cues, missing details, unsupported instructions and timestamp accuracy against the same source. |

**Rollout rule:** keep Smart opt-in until representative runs show lower overall time and measured usage, improved owner-rated guide usefulness, no lost must-keep demonstration or critical explanation, and no increase in unsupported claims. If usage cannot be verified, label it unknown. Report regressions and outliers, not just averages. Independent browsing improvements can ship even if automatic selection fails validation.

## 10. Acceptance checks

| ID | Observable result |
|---|---|
| SI-01 | Index a folder then the library. Already valid Basic items are reused. Upgrading to Extended runs no OCR again and makes no external calls. Neither operation creates a guide. |
| SI-02 | Detect a short card between navigation thumbnails, ignore a persistent watermark, reconcile a nearby embedded chapter and preserve repeated titles. No-card footage retains a usable manual timeline. |
| SI-03 | Save a missed card and a false positive as profile examples. Preview a match in another series. Reindex after renaming, splitting and suppressing chapters; owner choices survive or show an explicit conflict. |
| SI-04 | Search across volumes and open a transcript hit on a phone. Cached browsing does not load the original. Switch proxy to original at the same time and clear the cache without losing index or guide data. |
| SI-05 | Select 08:32–18:45 and 32:10–38:22. Show 16:25, never submit the intervening gap, reject a returned still in the gap and prevent loops crossing either boundary. |
| SI-06 | In review mode no detailed call occurs until approval. Edit assignments, resume after restart and analyze a previously excluded span without rebuilding the index. Automatic mode stays within the approved budget. |
| SI-07 | One chapter teaches two techniques; one technique recurs across five spans. Preserve distinct accounts, a stationary grip detail and shared context. A split package keeps original timestamps without duplicate steps. |
| SI-08 | Tighten a queued job to local-only before either pass. Capture zero further outbound payloads. Transcript-only sends no visual derivatives. No path uploads audio or full video. |
| SI-09 | Simulate low disk, a lost SMB mount, unavailable GPU, cancellation and repeated completion. Resume valid work without partial cache files, duplicate drafts or lost edits. |
| SI-10 | Reanalyze a selection and then run Full again. Unrelated drafts, protected versions, selective results and combined-guide references remain intact. Existing single-range and Full workflows still pass regression tests. |

## 11. Delivery boundaries and open engineering choices

After validation: **1. Structural indexing** (queue, catalog, OCR, profiles and editing); **2. Fast navigation** (timeline, previews, cache and multi-range manual extraction); **3. Intelligent indexing** (transcript search, local signals, classification and review); **4. Smart extraction** (grouping, adaptive sampling, evidence validation and publication). Each increment must remain useful without the next. This is a design, not an implementation plan.

Choose the OCR engine, matching algorithm, storage layout, codec settings, call limits and exact schemas from validation evidence. Record the approved sample, actual hardware support, benchmark results and any threshold changes before rollout. Do not assume one layout covers all BJJ Fanatics videos.
