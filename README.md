# Matbook

A private, single-owner jiu-jitsu reference library: search techniques by position and `#tag`, review illustrated steps on your phone, and draft guides from your instructional videos with local Whisper and your Codex subscription.

## Run Matbook

Requires Docker with Compose. AI drafts use your ChatGPT plan through Codex.

```sh
cp matbook.env.example matbook.env   # then edit it: video source, port, public URL
./matbook up                         # builds and starts app, worker, database and runner
./matbook codex-login                # once: sign the runner in to Codex (shows a code to confirm in a browser)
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

## Using Matbook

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
bash test.sh                     # API, runner, browser journeys and Codex sandbox; stand-ins for Codex and Whisper
bash tests/deploy/test-matbook.sh  # ./matbook settings and a real SMB mount from a throwaway Samba container
```

Neither check contacts OpenAI. Both use their own Compose projects and remove their volumes afterwards. If port 18080 is busy, run `MATBOOK_TEST_PORT=18090 bash test.sh`. For the backend alone: `dc run --build --rm app python -m pytest -q -p no:cacheprovider server/tests`.
