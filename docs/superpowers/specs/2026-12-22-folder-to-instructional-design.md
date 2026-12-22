# Turn a folder into an instructional

**Requested by the owner 2026-12-22.** From a folder in Videos, one action indexes the chosen videos, analyzes their chapters and creates the instructional.

- **One confirmation.** It lists the videos (each can be unticked), what is sent, and a **call limit**. Chapters are unknown before indexing, so the limit is the owner's upper bound; the estimate is one call per four minutes of unindexed video. Chapters past the limit are added but not analyzed.
- **Chain** (`instructional_builds`, advanced by the worker): index what has no index, wait until every video has settled, create the instructional from all chapters in natural file order, queue one analysis per chapter of at least 10 seconds. Indexed and analyzed chapters are reused. Videos that cannot be indexed are left out with a note; if none can, the build fails.
- **Privacy:** each video is sent with the stricter of the mode shown at confirmation and its mode when queued. Local-only videos are indexed and added, never sent.
- **Control:** cancel while indexing (indexing itself is local and continues), or stop the remaining analyses from the instructional's page.
- A chapter analysis that hits the Codex usage limit now waits for the pause to end, as whole-video sections already do, instead of failing.
