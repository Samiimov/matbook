# Matbook

A private, single-owner jiu-jitsu reference library: search techniques by position and `#tag`, review illustrated steps on your phone, and draft guides from your instructional videos with local Whisper and your Codex or Claude subscription.

## Run Matbook

Requires Docker with Compose. AI drafts use your ChatGPT plan through Codex, your Claude plan through Claude Code, or both.

```sh
cp matbook.env.example matbook.env   # then edit it: video source, port, public URL
./matbook up                         # builds and starts app, worker, database and runner
./matbook codex-login                # once: sign the runner in to Codex (shows a code to confirm in a browser)
./matbook claude-login               # and/or to Claude (shows a link; paste back the code)
```

Open http://127.0.0.1:8080. Everything restarts automatically after a reboot until you run `./matbook stop`.

Guides made in an earlier development preview are in the Compose project `matbook-dev`. To keep using them, add `MATBOOK_PROJECT=matbook-dev` to `matbook.env`.

| Command | What it does |
|---|---|
| `./matbook up` | Start, or update after pulling new code |
| `./matbook stop` / `./matbook down` | Stop, or remove the containers. Your data is never deleted. |
| `./matbook logs -f runner` | Follow a service's logs (`app`, `worker`, `runner`, `db`) |
| `./matbook ps` / `./matbook config` | Status, or the effective configuration with the SMB password hidden |
| `./matbook backup` | Database dump and an archive of stills and loops in `backups/` |
| `./matbook codex-login` / `codex-status` | Sign the runner in to Codex with a device code, or check whether it is signed in |
| `./matbook claude-login` / `claude-status` | The same for Claude, with a link and a code |

### Videos: local folder or SMB share

Set `MATBOOK_VIDEO_SOURCE` in `matbook.env`:

- **`local`:** `MATBOOK_VIDEO_DIR` is a folder on this machine. It can also be a share you mounted yourself, for example through `/etc/fstab` with a credentials file.
- **`smb`:** Docker mounts `MATBOOK_SMB_SHARE` (for example `//mediaserver/videos/Instructionals`) read-only, using `MATBOOK_SMB_USER` and `MATBOOK_SMB_PASSWORD`. Anyone who can run Docker commands on this machine can see that password, and it must not contain commas. If either is a problem, mount the share yourself and use `local`.

Either way Matbook only reads videos. MP4, MOV, WebM and MKV files appear under their folder names, and hidden entries and symlinks are skipped. Everyone who can reach Matbook can browse and stream these videos, so point it at a dedicated folder of videos you're entitled to use.

### On your phone through Tailscale

```sh
tailscale serve --bg 8080      # prints an address such as https://linuxmint.tail1234.ts.net
```

Put that address in `matbook.env` as `MATBOOK_PUBLIC_URL`, then run `./matbook up`. Matbook is then reachable only from your tailnet, and only while this machine is awake. `tailscale serve reset` turns it off. If `tailscale serve` asks for permission, run `sudo tailscale set --operator=$USER` once.

### Backups

`./matbook backup` writes `backups/matbook-<time>.sql.gz` and `backups/excerpts-<time>.tar.gz`. Copy them somewhere else. To restore into a fresh installation:

```sh
./matbook compose up -d --wait db     # database only, so no empty tables are created
gunzip -c backups/matbook-<time>.sql.gz | ./matbook compose exec -T db psql -q -v ON_ERROR_STOP=1 -U postgres -d matbook
./matbook compose run --rm --no-deps -T --entrypoint tar worker -xzf - -C /app/excerpts < backups/excerpts-<time>.tar.gz
./matbook up
```

Restore only into a new installation, before its first `./matbook up`. The dump recreates the tables.

### Moving data between installations

Your data lives in Docker volumes named after the Compose project (`matbook_data`, `matbook_excerpts`, and so on). A test instance under another project name, or a copy on another machine, has its own empty volumes. Using the same project name and never running `docker compose down -v` keeps your data. The rest of this section is for copying between two installations that already exist. Run `./matbook backup` on the target first.

**A whole installation.** Restore a backup into a fresh installation as above.

**Chapters only.** The chapter tables (`chapter_indexes`, `chapter_images` and `chapter_profiles`) are separate from your guides, so they can be copied on their own. Run this from the target installation's repository folder, with the source's database container name in place of `<source-db-container>` (`docker ps` lists it):

```sh
docker exec <source-db-container> pg_dump -U postgres -d matbook --data-only \
  -t chapter_indexes -t chapter_images -t chapter_profiles \
  | ./matbook compose exec -T db psql -q --single-transaction -v ON_ERROR_STOP=1 -U postgres -d matbook
```

This works only while the target has no chapters. If the same video is already indexed there, the load stops with a duplicate-key error and changes nothing. Chapters belong to a particular video file. If the target's library has a different or moved file, its chapters show as **Source unavailable**.

**AI drafts.** There is no command for this. Drafts share tables with your guides and point at their loops and stills by ID, so a plain dump can collide with existing data or leave guides without media. To move some, copy in one transaction the techniques, their revisions, the excerpts they use and the chapter analysis records, then copy the matching files from the `excerpts` volume. Group the new drafts afterwards and check that every step's loop and still exist. Rehearse on a restored backup first. Re-running the analysis on the target costs Codex usage but is simpler and cannot affect existing guides.

## Using Matbook

**Find help.** The start page asks what you are struggling with. While you type, it shows techniques, chapters and spoken phrases that contain your words; that search stays on your computer. **Find help** asks the AI instead, which also finds help that uses other words: a short explanation with links to the video moments, and techniques to work on with a reason for each. It says how it understood you, and if your problem could mean something else, a button searches for that. It answers only from what you have analyzed, and says so when there is nothing. One search is one AI call; a library with more than about 40,000 words of transcript takes two, the first to choose the videos. You confirm what is sent for the first search of a visit, and again when the library has changed. Searches are saved until you delete them. The technique list is under **Techniques**.

**Codex or Claude.** Every confirmation lets you choose which AI does the job and names the company that receives the text: OpenAI for Codex, Anthropic for Claude. **Make … the default** changes which one is preselected. Where this README says Codex, it means the one you chose. A job stays with that AI, also when you retry it or its usage limit is reached; a limit pauses only that AI's jobs. If the runner is not signed in to it, the job waits, and works on within about a minute of signing in. Analyses, essays, answers and drafts show which one wrote them. Claude jobs count against the same limits as your other Claude use. Check that your plan's terms allow this kind of automated use. Claude runs without any tools or access to files, with the `sonnet` model; set `MATBOOK_CLAUDE_MODEL` in `matbook.env` to use another.

**Local chapter indexing.** In **Videos**, choose **Index video**, **Index folder** (including subfolders) or **Index entire library**. Confirm the list. Existing indexes are skipped unless you choose to reindex. This runs locally, including for local-only videos. It does not transcribe, call Codex, mark videos analyzed or modify the originals. Rebuild the app and worker images to include English Tesseract. If OCR is missing, check the candidate times manually.

- **Chapters** shows queue progress, pause/resume/cancel/retry and cached chapter thumbnails. Search by title, video or folder. Select a chapter to play it at its start. If your browser can only play the audio or cannot decode the video, the worker creates a local H.264/AAC preview up to 480p. The first request can take several minutes; later requests reuse the copy. The separate `previews` volume has a 20 GiB budget and evicts older copies first. The originals are still used for extraction and analysis. Pause and cancel take effect at processing checkpoints; resuming an interrupted video restarts that video, not the completed ones.
- Each indexed video is a collapsed card showing its status and chapter count. Click its name to open or close it, or use **Expand all** / **Collapse all** for the videos shown. Open cards are remembered in this browser. While you search, matching cards open without changing what you collapsed. The **Folder** menu limits the list to one folder and its subfolders; the choice is kept in the address (`?view=chapters&folder=Course`). Queue controls and errors stay visible on collapsed cards.
- **Edit chapters** lets you rename, split, merge or adjust starts in `minutes:seconds` (for example `63:15.5`). Ends follow the next start. Videos without detected chapters can be split manually. OCR is approximate. **Reindex** keeps the saved list until you compare and save the proposed changes. A moved or changed file needs a new index.
- **Teach a detection profile** lets you pause at a representative title card or false match and save the example under a name. Choose that profile in a later queue preview to reuse the layout on a video or series. Choose Automatic to ignore saved profiles. Changes to a profile do not alter previously queued scans.
- The database holds indexes, example signatures and thumbnails. They are included in database backups. This is Basic indexing only; technique analysis remains a separate action.

**Library.** Start with **New technique**. Search with words and tags, for example `#halfgard #kneecut`, where aliases and case don't matter. Quick review shows one step at a time; Detailed study shows every step and instructor note. Edits create a new revision. An edited guide needs re-verification, and "personally tested" is tracked separately.

**Versions and combined guides.** The same technique often appears in several videos or from several instructors. Drafts with the same name and top/bottom role are grouped automatically, and the library shows one card such as *"Knee Cut Pass · 3 versions"*.

- **On the technique page,** the tabs switch between the **Combined** guide and each original version.
- **Write combined guide** asks Codex to merge the versions into one step list. Each step shows who teaches it, differences become labeled variations with their own loops, and every step links back to the version steps it came from.
- **What is sent:** only the versions' text (names, steps, details). No transcripts, stills or videos. Versions whose video is set to local only are left out, and your own hand-written guides are included only if you tick **Include my own guides**.
- **When versions change:** a new version makes the page show *"1 new version since this guide was written · Update guide"*. Updates add a revision and never overwrite your edits.
- **Similar names,** such as *Knee Slice* and *Knee Cut Pass*, appear under **Duplicates** (linked from Analyses). There you choose **Same technique**, **Different** or **Ask Codex**.
- **Manage versions** on a technique page lets you rename the group, add a technique to it, or remove a version.
- **Group with another technique…** on any technique that isn't grouped yet lets you pick the matching technique yourself. Saving a technique in the editor also groups it with an exact name-and-role match, unless you removed it from that group before.

**Stills and loops from a video.** In the editor, at a step, choose **Choose video**, pick a start, a 3–8 second loop and optionally a still offset, then **Extract locally** and **Attach to step**. The worker creates a JPEG and a muted MP4. Extraction never edits a saved guide, and identical ranges reuse earlier results.

**Instructionals.** An instructional collects the parts of videos you care about, with the techniques found in them. In **Chapters**, tick **Add to instructional** on any chapters (analyzed or not, from one or several videos), **Add all … chapters** on a video's card, or **Select all … shown** for everything the folder menu and search currently list, then choose **Create instructional** or add them to an existing one. Each part remembers its video and its time range, not the chapter, so re-indexing or editing chapters never breaks it. The **Instructionals** page shows each part with its thumbnail, whether it is analyzed, and **Play** at its exact start (using the compatible player). Techniques from a chapter analysis inside a part attach automatically. Rename a part with **Rename** (parts start with their chapter's title, which may be rough OCR). Attach others by hand, or **Detach** one: a detached technique stays detached. Whole-video analyses have no time range, so attach those by hand. A technique's page shows **From:** with its instructionals. Removing a part, detaching a technique or deleting an instructional never deletes techniques, analyses, indexes or videos. If a video is moved or changed, its parts stay readable but cannot be played. Only **Suggest links** (below) uses Codex. Instructionals are in database backups.

**Watch.** Each video in **Videos** has a **Watch** link that plays it on its own page, with an address you can bookmark. If your browser cannot show the original, a compatible copy is made first, as described under Chapters.

**Turn a folder into an instructional.** Open a folder in **Videos** and choose **Turn into instructional**. Untick videos you do not want, name it, and set how many Codex calls it may use at most: chapters are only known after indexing, so the number shown before that is an estimate. **Start** then finds the chapters, creates the instructional and analyzes every chapter of at least 10 seconds, all in the background. **Instructionals** shows the progress. Techniques arrive on the instructional's page as chapters finish, and **Stop analyzing** cancels the rest. Chapters that are already indexed or analyzed are reused. Chapters past the limit are added without analysis, and local-only videos are added but never sent. If your Codex usage limit is reached, the remaining chapters wait and continue later.

**Essay.** The **Essay** section holds a concise text (about 250 to 500 words) about what the instructional teaches. **Write essay** shows what would be sent, by the same rules as **Suggest links** below, and takes one Codex call after you confirm. Techniques you wrote yourself are never sent for it. **Show sources** lists the video moments behind each paragraph. You can edit the text; **Write again** keeps the version it replaces, and **Switch to the other version** goes back and forth. Rebuild the runner together with the app when updating.

**Questions.** Ask about an instructional in the **Questions** section and get a short answer with links to the video moments behind it. The answer uses only that instructional and says so when it is not covered. Each question is one Codex call and is sent with the same text as the essay. You confirm that text for your first question; it is shown again only if it changes or you reopen the section. Earlier questions are not sent along, so ask each one in full. Questions and answers are saved, and **Delete** removes them.

**Essay**, **Questions**, **Parts**, **Techniques** and **Flow chart** on an instructional's page fold, and this browser remembers which ones you left open.

**Flow chart.** Each instructional has a **Flow chart** section for showing how its techniques branch. A chart is made of boxes of three kinds, **Position** (Half Guard), **Situation** (the opponent has a high knee shield) and **Technique** (optionally linked to one in your library), joined by labelled arrows that lead to, offer an alternative to, counter, or are a prerequisite of another box. Add boxes and arrows with the forms under the chart, or choose **Edit chart** and drag boxes, or drag between their dots, on the canvas. Until then nothing in the chart can be moved by accident. The outline below lists every box and arrow as text and does everything without dragging, for keyboards, touch and screen readers. While editing, **Tidy layout** arranges the boxes left to right and keeps lines clear of other boxes. A step that also leads back is one line with an arrowhead at both ends. Click a box to see only its connections. Scroll the mouse wheel over the chart to zoom toward the pointer. **Open in a new tab** shows the chart alone, as large as the window; you can edit it there too. **In words**, folded below the chart, spells out the same logic as text ("If the opponent does this: use that"), with links between the moves and **Copy text**. It is written from the chart itself, without AI, so it always matches, and it shows where a situation has no answer yet. On a phone, drag the background to pan sideways and use the zoom buttons or pinch. Drag positions are saved. A technique box with a guide has **Open technique**, and that page has **← Back to chart**. If a linked technique is deleted, its box stays with its label and says **Technique removed**. Building a chart by hand never uses Codex. Charts are in database backups. The diagram code loads only when a chart is opened.

**Suggested links.** **Suggest links** in the flow chart section asks Codex to propose boxes and arrows from the instructional's text. First you see how many Codex calls it takes, how much text is sent, and what is left out and why. Nothing is sent until you confirm. It sends text only: the instructional's name and instructor, part titles and transcripts, the names, positions and cues of its techniques, and the labels of boxes already in the chart. Parts from local-only, moved or changed videos are never sent, and this is checked again just before sending. Parts without a transcript are skipped, so analyze them first. Techniques you wrote yourself are sent only if you tick **Include techniques I wrote myself**. Suggestions are marked **Suggested** and show the moments they are based on. **Accept**, **Reject** or **Edit** each one, or accept or reject all. Running it again adds only new suggestions, never changes yours, and does not bring back anything you rejected or deleted. Long instructionals are split into several calls of up to 60,000 characters of transcript. Progress is also listed under **Analyses**. This feature changes the runner, so rebuild it together with the app (`./matbook up` does both).

**Clean titles.** Titles read from the picture often contain noise, for example from subtitles in another language. In **Chapters**, **Clean titles** on a video's card asks the AI for readable ones. **Clean all titles shown** at the top does it for every video the folder menu and search currently list. It takes one call per video. For each such chapter it sends the recognized text, the start of its transcript if it was analyzed, the names of its techniques, and its small picture if the video is set to **Transcript + stills**. The suggestions appear on the video's card next to the old titles; tick the ones you want and choose **Use … titles**. Nothing changes before that. Titles you wrote are never replaced, and instructional parts that still have the old title get the new one.

**Selective chapter analysis.** In **Chapters**, choose **Analyze chapter**, or check **Select** on multiple chapters in the same video and choose **Analyze selected** above the list. Review the exact times, estimated Codex calls and privacy disclosure. Optionally add an instructor and focus notes. **Confirm** queues only those sections; no intervening footage is included. Local-only and missing originals cannot be submitted. Without a runner, prepared sections wait.

Chapters under 10 seconds are too short. Chapters over 20 minutes are split into equal-length parts, each analyzed and published independently. **Chapters** shows status and links to the resulting drafts; **Analyses** provides cancellation and retry controls. Completed parts are skipped unless you choose **Analyze again**, which keeps earlier drafts. History follows the original video and exact chapter boundaries, not the title. Changing boundaries does not delete earlier drafts.

**AI drafts.** On **Videos**, choose **Analyze** on a folder (an instructional series, including subfolders) or on a single video. The confirmation lists the videos, their total length, roughly how many Codex calls it takes, and anything skipped: already analyzed, set to local only, already in another analysis, or longer than 6 hours. You can add an instructor and focus notes such as *"Only passing. Skip the intro talk."* Nothing is sent until you confirm.

1. Each video is transcribed once, locally, with Whisper. Audio never leaves your computer, and the transcript is reused if you analyze the video again.
2. Matbook splits the transcript into sections of about 12 minutes at natural pauses, overlapping by 1 minute, and asks Codex to draft the techniques in each section. By default, the transcript and up to 24 stills per section are sent to OpenAI.
3. When all sections of a video are done, its drafts appear: AI-generated, with a still and loop per step, and **Check in video:** questions where Codex was unsure. The same technique found in two overlapping sections becomes one draft.
4. **Analyses** shows each folder or video analysis with a live line of what's happening now, such as *"Transcribing Vol 3.mp4 … 40%"* or *"Section 2: Codex is working (1:35)"*, and an estimated time left. **Activity** is a timeline in plain language: audio extracted, transcript ready, what was sent to Codex, what it found and what was dropped and why, retries, Codex-limit pauses and drafts published. Buttons let you **Pause**, **Resume**, **Cancel** and **Retry failed sections**. Videos run one at a time, and the next one is transcribed ahead.

**Analyze again** includes videos analyzed before and replaces their earlier drafts that you haven't edited, verified or marked tested. Anything you've touched is kept. **Analyze part…** on a video still lets you choose one section by hand.

What may be sent can be set per folder or video under **Advanced: what may be sent** on the Videos page:
- **Transcript + stills** (the default) sends the transcript and stills.
- **Transcript only** sends text only.
- **Local only** blocks analysis.

A video moved to another folder needs a new analysis.

Analyses use your ChatGPT plan's Codex usage limit, the same one as your coding sessions. When the limit is reached, Matbook shows *"Waiting for the Codex limit to reset"* and tries again every 30 minutes. Transcription continues in the meantime. Other Codex failures are retried once; after that, the video is published without that section and you can use **Retry failed sections**.

**Security notes.** Matbook has no login: protect it with Tailscale, and never publish the port. The database is reachable only by the app and worker. The runner container runs as your user, with no capabilities, a read-only filesystem, and no database or video access. It does relax Docker's seccomp and AppArmor profiles, because Codex's own read-only sandbox (bubblewrap) needs that. It has its own Codex folder (the `codex-home` volume) holding only its sign-in, so your personal Codex settings and `AGENTS.md` never apply to analyses or get sent with them. To run the runner on another machine instead, see [runner/README.md](runner/README.md).

## Development

```sh
dc() { docker compose --env-file /dev/null -p matbook-dev "$@"; }
MATBOOK_MEDIA_DIR=/path/to/test/videos dc up -d --build --wait
dc run --rm app python -m server.demo   # optional: three sample guides
```

A plain `docker compose` stack like this one has no runner, so it never spends Codex quota. The runner is behind the Compose profile `runner`, which only `./matbook` enables.

Full check: free ports 18080 and 18081 first. You need Node 24, npm, FFmpeg, uv and Python 3 on the host.

```sh
(cd web && npm ci && npx playwright install chromium --only-shell)
bash test.sh                     # API, runner, browser journeys, Codex sandbox and Claude lockdown; stand-ins for Codex, Claude and Whisper
bash tests/deploy/test-matbook.sh  # ./matbook settings and a real SMB mount from a throwaway Samba container
```

Neither check contacts OpenAI. Both use their own Compose projects and remove their volumes afterwards. If port 18080 is busy, run `MATBOOK_TEST_PORT=18090 bash test.sh`. For the backend alone: `dc run --build --rm app python -m pytest -q -p no:cacheprovider server/tests`.
