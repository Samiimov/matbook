# Phase 2A — Selective chapter analysis

Scope: choose one or more chapters within one indexed video. Reuse manual analysis, not a whole-video run. No automatic uploads or runner changes.

- [x] Test original bounds, nonadjacent selections, long/short chapters, privacy, stale revisions, duplicate submission, publishing and analysis history using temporary PostgreSQL and synthetic footage.
- [x] Resolve selected starts against a locked accepted index revision. Preview costs and disclosure; queue independent bounded sections atomically. Preserve previous drafts and associate results by source and exact boundaries.
- [x] Test and implement individual and batch controls, confirmation, status and guide navigation in Chapters. Keep selection scoped to one video and show every selected range before confirmation.
- [x] Run backend, TypeScript, build and mobile/desktop browser checks in isolation. Document usage and limitations. Do not start a real runner.
