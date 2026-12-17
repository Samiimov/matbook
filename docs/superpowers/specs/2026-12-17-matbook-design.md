# Matbook — private jiu-jitsu reference library

Approved design · 2026-12-17 · [Requirements and acceptance checks](../../specification.md)

## Intent and boundaries

Get from a position to a useful visual cue between rounds. Keep rich source context one tap away. A reader must not have to wait for AI, replay a whole lesson or guess which instructor taught a variation. Do not silently upload a folder, publish private content or present generated text as reviewed coaching. No cloud hosting of the archive, model training or public sharing in this design.

## Approaches

- **A. Lightweight single app:** least administration, but media processing competes with reading and is harder to restart independently.
- **B. Modular self-hosted application (chosen):** one private deployment with a web API and separate worker. More setup, but isolates background work, supports interchangeable cloud services and keeps reading local. Fits the existing laptop and Tailscale.
- **C. Cloud-hosted application:** less local maintenance, but recurring hosting, storage and transfer costs and more private data off-device.

The user accepted B, the proposed stack and delivery direction. Specific defaults below are recommendations for review, not separate user decisions.

## Reading experience

Keep the approved mockup's light background, dark green navigation, high-contrast active controls and large cards. Replace sample diagrams with genuine extracted stills when available. Do not substitute fictional anatomy for missing evidence.

```text
Library     [ #halfguard #kneecut ]       Technique map
  Knee Cut Pass · Top · 2 sources · AI-generated
    Quick review | Detailed study
    [still / play 4s loop]    Step 2 of 3
    Slide the knee across     Vol. 1 · 03:14
    ← Back                    Next →
    Instructor notes & sources (2)
```

Library filters intersect. Normalize case and underscores and resolve curated aliases such as `halfgard` → `halfguard`; do not silently merge unknown tags. Match whole tags, free text in names and cues. Preserve query, scroll and step when returning. Start with position and top/bottom filters. Allow the owner to add and edit guides, tags and citations before AI exists.

Quick review opens first. Offer a still and optional muted 3–8 second loop, bounded by the demonstration. Detailed study lists all steps, supporting cues, mistakes, variations and source-specific notes when available. Timestamp links seek the local player or open YouTube. Display unavailable media explicitly. A map centered on the current technique shows one hop of labeled edges. Selecting a neighbor opens its guide; allow recentering and provide an equivalent link list on small screens.

## Components and persistence

React/TypeScript client, React Flow map, FastAPI serving the built client and API, PostgreSQL and a separate Python worker under Docker Compose. Only the web endpoint is accessible through Tailscale. Worker uses FFmpeg for local extraction and provider adapters for cloud transcription and multimodal analysis. Start with a PostgreSQL job queue with leased claims and one worker; no extra broker or graph database. Do not load models on the laptop.

- Series → sources (local root-relative file or YouTube ID, instructor, duration, fingerprint, policy override). Keep derived assets under a separate managed root. Store paths and times, not video blobs, in PostgreSQL.
- Positions and techniques have stable IDs, names, aliases and tags. Directed edges record start, result, prerequisite, alternative, counter and follow-up. Store suggested edges separately until accepted. No automatic recursive expansion.
- A technique has source-specific guides and a combined guide. Each revision has ordered steps, citations (source, start/end milliseconds), asset references, review state and provenance. Manual notes may lack a citation but must be labeled. Keep tested status, favorites and private notes separate from generated content.
- Jobs record source fingerprint, policy snapshot, stage, attempts and provider usage. Reuse completed artifacts for the same source, settings and pipeline version. Never overwrite manual corrections. New output for an edited or verified guide is a separate candidate for owner comparison, not a replacement.

## Local processing and evidence

1. Browse configured read-only folders and group files into series. Index metadata only. Select an authorized file or range, review disclosure and cost, then explicitly queue it. No bulk cloud analysis on discovery.
2. Probe duration and storage. Extract approved inputs locally. Time-align narration and sample frames around demonstrations, allowing for explanation before movement. Separate repetitions from distinct variants; let the owner adjust times and replace frames.
3. Request structured source drafts with timestamps, technique names, steps, cues and proposed tags. Treat transcripts and model output as untrusted data. Validate schema, source membership and ranges. Reject invalid claims; display uncertain details as questions, not movement instructions. Generate stills and loops locally from validated ranges.
4. Publish valid source drafts as searchable AI-generated entries. Suggest existing technique matches; require confirmation for ambiguous merges. Combine compatible accounts with step-level citations, keeping conflicting grips, sides or setups in named variations. Retain the original breakdowns. Never infer verified status from agreement.
5. Owner can flag, edit and verify each revision. A substantive change requires fresh verification. Source removal invalidates related media links and flags affected guides for review, not deletion of personal notes.

## Privacy and network boundaries

Proposed policy order, from least to most disclosure:

| Mode | Allowed AI inputs |
|---|---|
| Local only | None. Manual guides, local stills and clips remain available. |
| Transcript only | Owner-supplied or locally produced text only. If missing, stop; never send audio for transcription. |
| Extracts (default) | Selected audio, transcript and sampled stills. No moving video, including short loops. |
| Full video | Authorized video only after explicit confirmation for that file and job. |

Show inherited series default and any explicit video override. Require confirmation to broaden access. Enforce at the worker before every outbound request, using the stricter of queued and current policy. Stop if a requested operation is no longer allowed. For synthesis, check every contributing source, including derived notes; exclude prohibited material from cloud prompts. Never send private training notes. Changing policy cannot recall data already sent. Display provider, expected payload, available cost estimate and retention terms before processing. If pricing is unknown, require explicit acknowledgment. Start with individual approvals, defer unattended batches until spending limits exist.

Use owner-only Tailscale access rules and a loopback web binding behind Tailscale Serve; no public ingress or database port. Verify actual network restrictions before deployment. Validate origin for writes, restrict file access to configured roots, and protect server-side credentials. Back up PostgreSQL and owner-selected assets separately from originals. Deleting a source must not delete its original file.

## YouTube boundary

Use supported YouTube search and playback interfaces. Store identifiers, permitted metadata and timestamp links. A public URL is not permission to download, extract frames or retrieve captions. Offer transcript-based analysis only with authorized text; use authorized local media for visual extraction. Fall back to pasted links and owner notes if search quota or access is unavailable. External playback needs connectivity; local guides do not depend on it.

## Failure handling and delivery

Show queued, running, blocked, failed, canceled and completed states. Cancel between stages, clean temporary files and retain prior successful revisions. Retry transient errors with bounds; require owner review after an ambiguous billable timeout. Pause on low disk, missing permissions or unavailable providers. Test policy enforcement with a fake provider before any live requests.

1. Library, tags, manual sample guides and responsive review screens (AC-001–002, initially using fixture media).
2. Local ingestion and extraction, then a short authorized pilot to check laptop load and timestamp quality (AC-003, AC-005–006).
3. Cloud drafts and consolidation, testing two conflicting demonstrations before scaling (AC-003–006).
4. YouTube discovery and references (AC-007).
5. Interactive relationships (AC-008).
6. Personal tools (AC-009).

Builder choices: API routes, schema migrations, search indexes, test tooling and exact sampling intervals. Provider, budget, server paths and operational checks remain [open before their respective milestones](../../open-questions.md). The design does not authorize uploads, purchases or deployment.
