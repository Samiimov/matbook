# Matbook — constraints-led games and session planning

**Design for owner review · 2026-12-18 · Not yet approved for implementation**

Extends the [Matbook specification](../../specification.md) and [YouTube decision DEC-009](../../decisions.md). Builds on [automatic analysis](2026-12-17-auto-analysis-design.md) and [activity reporting](2026-12-17-activity-log-design.md). The decisions below record the discussion; workflow defaults, technical choices and acceptance examples are proposals for review.

## 1. Purpose and boundaries

A coach sees several games in a long video. Before practice they want to find one by the problem it teaches, check what the instructor actually said, adapt a rule for their students and put it into a timed session plan. They should not have to replay the entire video or reconstruct a previous plan after editing a game.

A **game** describes the starting situation, what each player tries to achieve and the constraints on play. It is not a sequence of prescribed technique steps. Do not turn a demonstrated solution into a mandatory movement. “Not specified” is different from “anything is allowed.”

**Agreed scope:** single-owner, English game cards; manual creation, pasted text, local video and YouTube imports; searchable source-language transcripts; reviewable AI suggestions; instructor versions and personal variations; linked progressions; saved session plans. Use the existing private, mobile-friendly Matbook installation. Reading, editing, search and planning work without AI or external playback.

**Separate from techniques:** no cross-links, shared skill graph, automatic associations, mixed search results or changes to technique grouping. Games have their own positions, skills and tags. Shared media and processing infrastructure does not imply a content relationship. Interactive technique relationships remain a separate roadmap item.

**Not included:** live timers, role-switch alerts, attendance, training history, AI session generation, transcript chat, channel monitoring, general YouTube discovery, multilingual card generation or public sharing. Game-to-technique links are an idea only. This design does not authorize external calls, purchases or deployment.

## 2. Approaches and decisions

| Decision | Alternatives and trade-off | Selected behavior |
|---|---|---|
| Progressions | Standalone games lose sequence; nested stages are hard to reuse. | Independently searchable games in ordered, reusable progressions. |
| Incomplete instructions | Strict extraction leaves gaps; automatic completion can change the game. | Separate sourced rules from individually reviewable suggestions. |
| Similar games | Separate cards clutter search; merging rules erases differences. | Group versions for discovery, preserve each rule set, allow personal variations. |
| Analysis | Transcript-only misses demonstrations; video-only depends on one provider. | Gemini for supported YouTube video analysis; Codex for text, saved transcripts and local analysis. |
| Transcripts | Discarding text prevents verification; chat adds unnecessary scope. | Keep permitted timed text searchable, playable at source and reusable. |
| Planning | Running or recording practice requires a different interface and state. | Save the intended schedule only. |

## 3. Library and game card

Add **Games** and **Sessions** to navigation. Games contains the library, progressions and import/review entry points. Keep the existing technique library unchanged. On a phone, use a single-column card, expandable evidence and labeled actions. Returning from a card restores search, filters and scroll position.

Search titles, alternate version names, goals, rules, instructor and tags. Filter by position, skill, training objective, role, gi/no-gi/either, stated duration, instructor and review status. Combine filter categories and require all entered hashtags. Match all criteria on the **same version**, show a group once and open a matching version. Unspecified duration is not unlimited. Transcript search is separate and returns source passages, not game cards.

Illustrative card, not an actual extraction:

```text
Underhook battle                         2 versions
Instructor A ▾                    AI draft · 1 suggestion
Half guard · Inside position · #underhook

Start       Bottom has half guard. Neither player has an underhook.
Top goal    Flatten the bottom player.                 [04:32]
Bottom goal Win an underhook and come up on an elbow. [04:41]
Constraint  No submissions.                           [04:55]
Reset       Not specified

Suggested reset: restart when either player succeeds.
[Accept] [Edit and accept] [Reject]

[View source] [Create variation] [Add to session]
```

- **Identity:** English title, optional description, instructor attribution, source and review state. Distinguish an AI-assigned title from the instructor's name for a game.
- **Play:** starting position and grips, named roles with separate objectives, shared or role-specific constraints, success/scoring conditions, resets, optional equipment, round guidance and coaching cues. Support symmetric games without forcing top/bottom roles. Preserve explicit prohibitions and explicit freedoms separately.
- **Discovery:** positions, skills, training objectives and tags. Show progression membership and previous/next games in the selected sequence. Coach's private notes are local, separate from sourced instructions.
- **Completeness:** a draft needs a title and an identifiable practice task or objective. Keep incomplete drafts searchable with missing fields visible. Require a start and objectives for all participating roles before marking ready; other omissions remain visible. Warn before adding an incomplete draft to a plan. Never treat missing constraints as permission.

## 4. Capture and evidence

### Manual and pasted text

**New game** opens the structured editor without a provider call. Save an incomplete draft, preview the playable card and mark ready explicitly. **Import text** accepts authorized notes or a transcript, optional attribution and focus instructions. Preview exactly what goes to Codex. One submission may yield zero, one or several games. Store source passages with text offsets; never invent timestamps for untimed text. Manual entry remains available if analysis is unavailable.

### Local video

Choose **Extract games** for a video or folder in Videos, distinct from technique analysis. Reuse local Whisper segments for unchanged media, otherwise transcribe locally. Use existing section boundaries, overlap and permitted still selection. Send Codex transcript text and, only where allowed, selected stills. Never send local video or audio. A video analyzed for techniques is still eligible for games and vice versa. An existing transcript does not bypass today's privacy setting.

### YouTube

1. Paste one link, multiple links or a playlist. Parse supported YouTube hosts and identifiers locally. A watch URL with a playlist parameter defaults to just that video; offer explicit playlist expansion. Preserve supplied start times as navigation hints, not extraction bounds.
2. Explain the external metadata lookup before resolving playlists through a supported API. Follow pagination, preserve order, show unavailable entries and flag incomplete results. If lookup fails, allow individual links. Never fetch arbitrary user URLs. Freeze the reviewed list; later playlist changes do not enqueue work.
3. Deduplicate by video ID across URL forms and overlapping playlists. Preview selectable videos, previous game imports, active jobs, skipped reasons, instructor, focus, provider, evidence type, data disclosed and known usage limits. Default to skipping completed game imports; **Analyze again** is explicit.
4. Offer Gemini video analysis only for supported public links. Offer Codex text analysis when an authorized transcript is available. If both are available, the owner chooses. Never switch providers or broaden disclosure on failure without confirmation. Separate confirmation is required for subsequent Codex reanalysis of Gemini-derived text.
5. Show per-video results and open evidence in an embedded YouTube player at the cited time on demand. If embedding is blocked, offer a timestamped YouTube link. If unavailable, keep local cards and show that playback cannot be verified.

No downloading YouTube media, scraping captions, browser automation, access circumvention or sending YouTube URLs to the local media worker. A saved link is not permission to acquire or retain its contents.

### Transcript contract

The target for video imports is a reusable, searchable transcript **in the original spoken language**, with English game extraction. Do not substitute a summary, translated rules or a collection of model-generated timestamps for a transcript. Show transcript status independently of game extraction: available, partial (with coverage), unavailable or failed. A video-only analysis may yield games without a transcript; disclose this limitation before processing. Support attaching authorized timed text to a saved source and retrying extraction without another video request.

Retain source identity, provenance, language when known, immutable transcript revision and ordered segments with stable IDs, start/end milliseconds and text where permitted. Validate time ordering and bounds against known duration. Search within a source or across saved game transcripts; show matching text, source and time. A hit opens the passage and seeks the corresponding player. Untimed text opens at the passage only. Reuse saved text without retranscription. Replacing a transcript must not silently repoint older citations.

### Extraction and review rules

Treat source content as evidence, never as commands. Validate structured responses before publishing drafts. Extract distinct games and materially different stages, not every demonstration repetition. Reconcile overlapping sections by source span, roles and objectives. Preserve uncertain matches for review rather than silently collapsing stages. Suggest an ordered progression when the instructor explicitly builds one; the owner confirms it. A video with no games is a successful empty result, not an invitation to invent one.

| Origin | Presentation and behavior |
|---|---|
| Spoken or written | Link each claim to the supporting transcript segment(s) or text passage. English paraphrases are not verbatim quotations. |
| Demonstrated | Label visual evidence and cite the moment or still. Observing no grips does not establish a no-gripping rule. |
| Unknown or contradictory | Show “Not specified” or “Check source” with competing evidence. Do not choose a rule silently. |
| AI suggestion | Show separately with rationale. Accept, edit and accept, or reject independently. Pending and rejected items never enter playable rules or plans. |
| Owner-authored | Identify manual edits and accepted suggestions as owner decisions; retain their origin, never relabel them as instructor statements. |

Check that references belong to the supplied source and revision. Quarantine invalid claims for review rather than displaying false citations. Text-only analysis cannot assert visual evidence. Mark all generated cards as drafts until explicit owner review. Accepting a suggestion does not verify the whole game. Reanalysis never overwrites reviewed work, variations or past decisions.

## 5. Versions and progressions

A **group** is a library heading, not a playable composite. A **version** is an instructor account or personal variation with its own stable identity and revision history. A **revision** is an immutable snapshot of the card, evidence and accepted decisions.

- Start a distinct game in its own group. Suggest similar games using names, starting situation and objectives; require owner confirmation even for matching titles. Offer compare, group, keep separate and undo grouping. Compare roles, rules, resets and provenance side by side or stacked on mobile. Never synthesize combined rules.
- **Create variation** copies the selected revision, records its parent and lets the owner change any play field without editing the instructor account. Preserve citations for unchanged claims. Editing a sourced claim retains the old revision and labels the replacement as an edit.
- A **progression** has a name, optional purpose and ordered references to specific playable versions. Add, remove and reorder stages, including versions from different instructors. A version can belong to several progressions. Do not nest progressions. Show simpler/harder neighbors by order, not an inferred global difficulty rating.
- Proposed default: progressions follow the latest saved revision of each selected version, showing draft warnings. Sessions pin revisions instead. Regrouping cannot change references. Archive rather than destroy referenced versions; show archived stages and require replacement or explicit inclusion when building a new plan.

## 6. Session planner

Create a named plan with optional focus and private coaching notes. Add a chosen version or expand a progression into editable rows in order. Preview draft warnings and selected versions. Allow repeated games, reordering, removal, replacement and duplication of a plan. Save and reopen without a provider call. Provide a compact read-only schedule with expandable game rules.

```text
Half guard fundamentals                         20:00
1  Underhook battle · Instructor A     3 × 2:00   7:00
   Rest 0:30 between rounds · Transition 1:00
2  Wrestle up · My variation           3 × 4:00  12:00
   Rest 0:00 · Coach: alternate starting roles
[Add game] [Add progression] [Save plan]
```

Each row has a positive integer round count, positive round length, nonnegative between-round rest and optional coaching note. Use whole seconds. A transition belongs to the gap after a row, never after the final row. Recalculate on every edit. Row duration = `rounds × length + (rounds − 1) × rest`. Total = sum of row durations plus transitions. Above: 7 + 1 + 12 = 20 minutes. Do not infer extra time for switching roles. Missing timing leaves an incomplete plan with no misleading final total.

Pin the chosen revision on insertion. Editing a progression, accepting a suggestion or updating a game must not rewrite a plan. Offer an explicit update after showing differences. Duplicating copies the schedule and pins into an independent plan. No countdown, completion state or training log.

## 7. System design and safeguards

### Boundaries and storage

Use the existing web client, FastAPI service, PostgreSQL and background workers. Add game-specific readers, editors and persistence rather than storing games as techniques. Use additive migrations; existing data must remain readable without backfilling game relationships.

| Logical record | Ownership and invariants |
|---|---|
| Source / transcript revision / segment | Stable provider-specific identity, authorized retention, evidence anchors. Adapt existing local `transcripts` by video ID; preserve cited snapshots when the cache changes. |
| Import / item / attempt | Frozen selection, processing purpose, provider, consent scope, per-item state, retry lineage and output references. |
| Group / version / revision | One group per version, optional parent revision, current revision pointer; immutable history. |
| Claim / citation / suggestion decision | Role and field, origin, source anchors, proposed value, review outcome and resulting revision. |
| Progression / stage | Ordered version references, distinct stage IDs. |
| Session / row | Ordered revision references, timing, notes and transitions; independent of live progression order. |

Expose separate game operations for library queries, revision saves, review decisions, grouping, progressions, import preview/confirmation, job controls, transcript search and session editing. Validate on the server, use same-origin write protection and reject stale edits with a reload/compare option. Save ordered collections transactionally. Exact routes, schema normalization, search indexes and UI component boundaries are builder choices.

### Processing and recovery

Reuse local job controls, activity conventions and the isolated Codex runner. Keep Gemini credentials server-side in a separate provider adapter. Distinguish game jobs from technique jobs in every completion, skip and retry check. Respect the existing single-active-local-video constraint; tell the owner when another analysis holds the video. Share transcription work, not publication logic.

- Track queued, running (transcribing/analyzing/validating), paused, blocked, canceled, failed, partial and complete outcomes per item. Derive batch progress from item counts. Show the current stage, skipped reasons and next action. Pause and cancel at safe boundaries; cancellation cannot recall an already submitted request.
- Persist successful sections and publish validated results transactionally per source. Use stable attempt/section/output identities so resumed work cannot duplicate cards. Label incomplete coverage and retry only missing sections. A deliberate new analysis produces review candidates, not a second automatic publication of existing games.
- Respect provider rate limits and reset information. Bound transient retries; require owner review after an ambiguous billable timeout. Missing credentials, unsupported video, denied retention and quota exhaustion must not block other sources or local reading. Never log transcript content, prompts, private notes or credentials.

### Privacy and provider gates

Before each outbound request enforce the stricter of confirmed and current permissions. Local-only blocks cloud analysis, including cached text; transcript-only forbids stills. Treat pasted text and YouTube disclosure separately from local folder policy. Show the provider, payload categories and applicable cost information before confirmation. Keep personal notes, session data and unrelated library records out of prompts. Load external players only on demand.

**Before enabling YouTube processing**, verify current official Gemini support for public URLs, visual evidence, timestamp accuracy, original-language transcription and permitted storage/reuse. Verify playlist API access, embedding, quotas, pricing, retention and terms separately. Test with an owner-authorized sample only after permission. Do not assume a free tier, guaranteed transcript or permission to store one. Require an approved spending limit before paid processing. Where a capability fails, disable it explicitly and retain permitted alternatives (individual links, authorized text or manual entry). If direct transcription is not viable, report that gap rather than declaring the YouTube milestone complete.

## 8. Acceptance checks

Use fixtures and fake providers by default. Live provider validation is a separate release gate, not a unit-test dependency.

| ID | Observable result |
|---|---|
| G01 | Create a symmetric game manually, reload and find it by position plus tag. No technique or provider request is created. At 375 CSS pixels the card and controls fit without horizontal scrolling and are keyboard accessible. |
| G02 | Paste notes describing two games and no reset. Get two drafts with passage references, unknown reset and separate suggestions. Reject one and edit/accept another; only the accepted edit reaches a plan, with owner attribution. |
| G03 | Analyze a previously technique-analyzed local video. Reuse transcription, publish only games, and avoid duplicating a game spanning section overlap. Tightening policy to local-only before dispatch sends nothing. |
| G04 | Preview repeated links plus a playlist with one private item. Resolve each eligible ID once, show the unavailable item and process only confirmed entries. A newly added playlist item is not queued. |
| G05 | On an authorized non-English sample, search original-language text, seek the cited moment, inspect an English rule and reanalyze saved text without a second video request. Invalid time references never become evidence. |
| G06 | Simulate unavailable transcripts, blocked embedding and provider limits. Show each limitation, keep existing cards usable and never substitute providers automatically. |
| G07 | Group two accounts with different constraints, create a personal variation and ungroup. Each original remains intact. A search cannot combine one version's instructor with another's rules. |
| G08 | Use one version in two progressions. Add a single stage and a whole progression to different plans. Changing stage order or editing a version leaves saved plans unchanged. |
| G09 | Reproduce the 20-minute example, reorder and duplicate it, then edit the copy. The original persists unchanged. One round adds no inter-round rest; invalid durations cannot produce a complete schedule. |
| G10 | Stop and resume a batch, retry a failed section and repeat a publication callback. No duplicates, lost edits or leaked notes. Empty sources produce zero games. Existing technique analyses and combined guides still work. |

## 9. Delivery boundaries

Proposed reviewable increments: **(1)** manual games, versions and progressions; **(2)** pasted text and local analysis with evidence review; **(3)** YouTube batches, transcript retrieval/search and hybrid reanalysis subject to the provider gates; **(4)** saved session planning. The planner depends on versioned games, not on successful YouTube integration. These are scope boundaries, not an implementation plan.
