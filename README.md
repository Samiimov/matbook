# Matbook

A private, single-owner jiu-jitsu reference library: search techniques by position and `#tag`, review illustrated steps on your phone, and draft guides from your instructional videos with local Whisper and your Codex subscription.

## Run Matbook

Requires Docker with Compose, and a Codex sign-in on this machine for AI drafts.

```sh
cp matbook.env.example matbook.env   # then edit it: video source, port, public URL
codex login                          # once; or ./matbook codex-login on a machine without a browser
./matbook up                         # builds and starts app, worker, database and runner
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
| `./matbook codex-login` | Sign in to Codex from inside the runner with a device code |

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

**Stills and loops from a video.** In the editor, at a step, choose **Choose video**, pick a start, a 3–8 second loop and optionally a still offset, then **Extract locally** and **Attach to step**. The worker creates a JPEG and a muted MP4. Extraction never edits a saved guide, and identical ranges reuse earlier results.

**AI drafts.** Nothing is sent until you confirm.

1. On **Videos**, set privacy per folder or per video. *Transcript + stills* (the default) sends the transcript and up to 24 stills. *Transcript only* sends text only. *Local only* blocks analysis. A video moved to another folder needs a new analysis.
2. Choose **Analyze**: a 10-second to 20-minute section, plus optionally the instructor and focus notes such as *"Knee cut and backstep. Skip the takedowns."* The confirmation shows exactly what will be sent to OpenAI.
3. The runner container transcribes the audio locally with Whisper, which never sends audio anywhere. It then calls Codex in its read-only sandbox, and Matbook checks the result before publishing anything.
4. **Analyses** lists each job's progress, failure reason, **Retry** and **Cancel**, and links to its drafts. Drafts are marked *AI-generated* and have a still and loop per step, plus **Check in video:** questions where Codex was unsure. Edit and verify them like any guide.

Analyses use your ChatGPT plan's Codex usage limit, the same one as your coding sessions. When it runs out, the job fails with "Codex usage limit reached — retry later", and a retry reuses the stored transcript.

**Security notes.** Matbook has no login: protect it with Tailscale, and never publish the port. The database is reachable only by the app and worker. The runner container runs as your user, with no capabilities, a read-only filesystem, and no database or video access. It does relax Docker's seccomp and AppArmor profiles, because Codex's own read-only sandbox (bubblewrap) needs that. It mounts your Codex sign-in folder read-write so Codex can refresh the sign-in. To run the runner on another machine instead, see [runner/README.md](runner/README.md).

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

Neither check contacts OpenAI. Both use their own Compose projects and remove their volumes afterwards. For the backend alone: `dc run --build --rm app python -m pytest -q -p no:cacheprovider server/tests`.
