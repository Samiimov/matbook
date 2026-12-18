# Matbook — standalone Docker setup

Approved design · 2026-12-17 · Builds on the [AI drafts design](2026-12-17-ai-drafts-design.md).

## Intent

The owner sets up Matbook once with one settings file and runs everything, including AI analysis, with one command on one machine. For now that machine is the owner's workstation, with videos read from the media server over SMB. Later the same setup should run on the media-server laptop with a local video folder, changing only the settings.

## Decided with the owner

- **Everything runs in Docker Compose:** app, worker, database and a runner container.
- **The runner container uses the Codex sign-in folder of the machine it runs on.** That folder is mounted into the container, and the owner signs in to Codex on that machine.
- **The video source is chosen in the settings file:** `local` (a host folder) or `smb` (Docker mounts the share read-only itself).
- **Phone access goes through `tailscale serve`.** The machine must be awake.
- **Not in scope:** the laptop move itself, caching the video scan, and automatic backups. A manual backup command is included.

## How it works

- **`matbook` script and `matbook.env`:** the owner runs `./matbook up|stop|down|logs|ps|backup`. The script reads only the `MATBOOK_VIDEO_SOURCE` line of the settings file with `grep` (it never sources the file), picks the matching extra Compose file, and passes `matbook.env` to Compose as its env file. `matbook.env` is gitignored, and `matbook.env.example` documents every setting.
- **Local video folder:** the existing read-only bind mount of `MATBOOK_MEDIA_DIR`, set from `MATBOOK_VIDEO_DIR`. A share already mounted on the host, for example through `/etc/fstab`, also counts as local.
- **SMB:** `compose.smb.yaml` replaces the app's and worker's `/mnt/videos` mount with a `cifs` volume (read-only, `uid/gid` 65534, files `0444`, folders `0555`). The volume's name includes a hash of its settings, so a changed setting creates a fresh volume. The password goes into the mount options, which makes it visible to anyone with Docker access on that machine; the docs say so. Passwords containing commas are not supported; use local mode with an fstab mount instead. A subfolder can be part of the share path.
- **Runner container:** built from `runner/Dockerfile`. It contains the Codex CLI binary (the same pinned version as the host, 0.172.0), Python and the runner with faster-whisper. It runs as the owner's UID and GID, supplied by the script, with `CODEX_HOME=/codex` mounted read-write from `MATBOOK_CODEX_DIR`. *Update 2026-12-18 (owner chose option A):* the default is now the runner's own `codex-home` volume with a separate sign-in (`./matbook codex-login`), so the owner's personal `~/.codex` settings and `AGENTS.md` no longer apply to analyses. Copying `auth.json` was rejected, because renewing one copy can invalidate the other; so was mounting just that file, because Codex replaces it when it renews. The Whisper model is cached in a volume.
  - It is on the default network only, so it can reach the app at `http://app:8080` and the internet, but not the database. It has no video mount.
  - Inside the container, Codex's read-only sandbox can reach only the container's own files: the runner, the temporary job folder and the Codex sign-in. That is narrower than the owner's whole home folder.
- **Runner token without setup:** when `MATBOOK_RUNNER_TOKEN` is unset and `MATBOOK_RUNNER_TOKEN_FILE` is set, the app creates a random token file on first start in a shared `runner-token` volume. The runner reads the same file and waits for it to appear. An explicit token still works for a runner on another machine.
- **Phone access:** `MATBOOK_PUBLIC_URL`, for example `https://linuxmint.tail1234.ts.net`, is added to the allowed host names and to the allowed origins for changes. That way it works whether or not `tailscale serve` passes the original host name on. The host name `app` is always allowed, for the runner.
- **Operations:** all services restart `unless-stopped`. `./matbook backup` writes a compressed database dump and an archive of the generated stills and loops to `backups/` (gitignored). Restoring is documented step by step.

## Verification

- The existing suite keeps passing.
- `test.sh` drives the analysis browser test through the runner container, using the stand-in Codex and transcriber, instead of a runner on the host.
- An SMB test mounts a throwaway Samba container's share through `compose.smb.yaml` and checks that the video list shows its files.
- Inside the container, `codex login status` with a mounted sign-in folder and a `codex sandbox` run (no model call) confirm the sign-in and the sandbox work. A smoke test with Whisper's `tiny` model confirms transcription works in the image.
