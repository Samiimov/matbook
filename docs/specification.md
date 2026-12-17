# Matbook — project specification

Version 1.0 · Approved 2026-12-17. The [technical design](superpowers/specs/2026-12-17-matbook-design.md) and [decision log](decisions.md) distinguish agreed direction from proposed details.

## 1–3. Purpose, problem and objectives

A practitioner should be able to check a position or movement on a phone between rounds without scrubbing through long videos. Preserve the instructor's context for deeper study. Keep the archive usable at home and remotely over Tailscale, even when AI services are unavailable.

## 4. Success criteria

Proposed first usability test: from the library, find the knee cut from half guard and see the relevant cue within 15 seconds without opening a video. Repeat on a phone over Tailscale. Measure separately from processing time. See §19 for additional checks.

## 5–8. Scope, actors and workflow

The owner currently searches videos manually. In Matbook the owner curates sources, reviews generated material and uses the same library to study. Start with one private user. Build the reading experience first, then validate one real, authorized local demonstration end to end before batch imports. See [process flow](process-flow.md). No public publishing, coaching marketplace, native apps, unrestricted video downloading or automated assessment of live sparring.

## 9. Functional requirements

P1 = first usable library; P2 = local AI pilot; P3 = subsequent releases. Status labels distinguish earlier decisions from design defaults accepted at specification approval.

| ID | Requirement | Priority | Status |
|---|---|---|---|
| FR-001 | Browse by starting position and role; combine text and multiple hashtags. | P1 | Agreed |
| FR-002 | Show one illustrated cue at a time in Quick review and all steps, sources and instructor notes in Detailed study. | P1 | Agreed |
| FR-003 | Allow manual entry and corrections, tag aliases, source timestamps, independent review and training flags. | P1 | Proposed details |
| FR-004 | Select local media; extract timed audio, representative frames and short, user-controlled looping clips locally. | P2 | Agreed |
| FR-005 | Use cloud analysis to draft ordered steps, tags and source references; preserve individual accounts alongside a combined guide. | P2 | Agreed |
| FR-006 | Configure disclosure per series and video, inspect the effective policy and start or cancel processing. | P2 | Agreed |
| FR-007 | Search and preview YouTube results, save links and associate authorized material for analysis. | P3 | Agreed |
| FR-008 | Navigate typed links between positions and techniques, including alternatives, counters and follow-ups. | P3 | Agreed |
| FR-009 | Save favorites, private notes and ordered game plans. | P3 | Proposed details |

## 10–11. Quality requirements and business rules

| ID | Rule | Priority | Status |
|---|---|---|---|
| NFR-001 | At 375 CSS pixels, read and navigate steps without horizontal scrolling. Provide labeled controls, keyboard access and stills when clips are paused. | P1 | Proposed |
| NFR-002 | Search, guides, cached media and relationships require no AI requests. | P1 | Agreed |
| NFR-003 | Keep processing off the web request path; default to one local media job at a time. | P2 | Proposed |
| BR-001 | Valid AI drafts are searchable immediately. Review state is AI-generated, verified or needs correction. Only the owner verifies; personally tested is independent. | P1 | Agreed |
| BR-002 | Default cloud allowance: extracted audio, transcript and selected stills. Never upload complete videos by default. | P2 | Agreed |
| BR-003 | Preserve disagreements as labeled variations. Flag unsupported details rather than inventing instructions. | P2 | Proposed |

## 12–14. Inputs, outputs and integrations

Inputs: owner notes, selected server files, YouTube identifiers, authorized transcripts and media. Outputs: local searchable guides, stills, clips, source links, tags and relationships. External services: Tailscale, configured cloud AI and YouTube APIs. A saved link alone does not grant media access.

## 15–18. Operations, environment and privacy

Run Docker Compose on the existing laptop if supported. Keep originals read-only, derived media and database persistent, and API keys server-side. Restrict access to the owner over Tailscale. Display job stage, failure reason, retry availability and estimated usage when available. Log identifiers and counts, not content or credentials. On failure retain the last usable guide. See design for recovery and disclosure boundaries.

## 19. Acceptance criteria (proposed)

| ID | Observable check | Requirements |
|---|---|---|
| AC-001 | With a knee cut, backstep and sweep present, `#halfgard #kneecut` returns only the knee cut; clearing restores all three. | FR-001, FR-003 |
| AC-002 | On a phone, advance and reverse steps, pause a loop, open Detailed study and return with the search intact. Disable AI access and repeat. | FR-002, FR-004, NFR-001–002 |
| AC-003 | Process a short authorized video. Inspect every displayed step against its timestamp and illustration. Invalid time ranges never publish. | FR-004–005, BR-003 |
| AC-004 | Combine two accounts with different grips. Both remain accessible and distinct; marking one personally tested does not verify it. | FR-005, BR-001, BR-003 |
| AC-005 | Capture test outbound payloads for all four policies. A queued job tightened to local-only sends nothing. Default sends no video. | FR-006, BR-002 |
| AC-006 | Cancel or interrupt a job and retry. No duplicate published steps or lost corrections; search remains available. | FR-003, FR-006, NFR-003 |
| AC-007 | Save a YouTube link without media access. It opens at the chosen time and offers no invented transcript or clips. | FR-007 |
| AC-008 | Follow Half Guard → Knee Cut Pass → Side Control, open a counter, then return to the original guide. | FR-008 |
| AC-009 | Save a favorite, private note and two-step plan; reload and confirm all persist. | FR-009 |

## 20–24. Assumptions, risks, questions, decisions and approval

ASM-001: One owner and a Tailscale-connected phone. ASM-002: The laptop can run containers and decode a short sample. Neither capacity nor provider terms have been checked. Main risks: inaccurate cues, unauthorized disclosure, storage exhaustion and unexpected cloud charges. See [questions](open-questions.md) and [decisions](decisions.md).

**Approved 2026-12-17** for implementation planning. Execution and deployment require separate authorization.
