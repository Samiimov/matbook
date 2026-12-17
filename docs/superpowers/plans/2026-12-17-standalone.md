# Matbook Standalone Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One settings file and one command run Matbook, including AI analysis, on one machine, with videos from a local folder or an SMB share.

**Architecture:** A runner container joins the Compose stack. A shared volume carries an auto-generated runner token. A `matbook` script chooses between the local and SMB Compose files, and `MATBOOK_PUBLIC_URL` enables Tailscale access.

**Tech Stack:** Docker Compose, Bash, the existing FastAPI app and Python runner, Codex CLI 0.172.0 (static binary), faster-whisper, and a Samba container for tests only.

**Spec:** [Standalone design](../specs/2026-12-17-standalone-design.md)

## Global Constraints

- **No real Codex analysis.** Only `codex login status` and `codex sandbox`, neither of which calls a model, may run against the owner's sign-in. Never read the owner's `matbook.env` or any `.env` file.
- **Sign-in access:** the owner's `~/.codex` is mounted only into the runner container. Tests use a temporary copy of it, or none.
- **Isolation:** the runner container has no database network and no video mount.
- **Branch and checks:** work on `feature/standalone`, and commit only when asked. `bash test.sh` and Ruff must pass.

## Review Focus

- A restarted app keeps the existing token rather than replacing it (Task 1).
- A wrong or absent `MATBOOK_PUBLIC_URL` still refuses changes sent from other origins (Task 1).
- A runner started before the app waits for the token instead of crashing (Task 1).
- SMB settings with special characters fail with a clear message instead of a mount that silently does nothing (Task 3).
- `./matbook down` never deletes data volumes (Task 3).

---

### Task 1: Token file, allowed hosts and public URL

**Files:** Modify `server/main.py`, `server/editing.py` and `runner/matbook_runner/cli.py`. Test in `server/tests/test_settings.py` and `runner/tests/test_runner.py`.

- [ ] Write the server tests:
  - With `MATBOOK_RUNNER_TOKEN_FILE` set to a missing path, `create_app` creates the file (mode 0644, 43 or more URL-safe characters) and uses it; a second `create_app` reuses it.
  - With `MATBOOK_PUBLIC_URL=https://box.tail.ts.net`, a write with `Host: box.tail.ts.net` and that origin is allowed, and so is a write with `Host: 127.0.0.1:8080` and the same origin. A write from `https://evil.example` is refused with 403.
  - A request with `Host: app:8080` gets 200.
- [ ] Write the runner test: `token_from_environment()` waits until a missing token file appears, written by a background thread after 0.3 seconds, and then returns its contents.
- [ ] Run both; they fail.
- [ ] Implement it. Settings are read in `create_app`. The allowed hosts are the defaults plus `app` plus the public URL's host. `same_origin` accepts `str(request.base_url)` or any configured public origin.
- [ ] Run the suites; they pass.

### Task 2: Runner container in Compose

**Files:** Create `runner/Dockerfile` and `compose.test.yaml`. Modify `compose.yaml`, `.dockerignore`, `test.sh` and `server/Dockerfile` (the root `Dockerfile`: create `/run/matbook` owned by 65534).

- [ ] Set up the services:
  - `runner`: built from `runner/Dockerfile` with `user: ${MATBOOK_UID:-1000}:${MATBOOK_GID:-1000}`; environment `MATBOOK_SERVER=http://app:8080`, `MATBOOK_RUNNER_TOKEN_FILE=/run/matbook/runner-token`, `CODEX_HOME=/codex` and `HF_HOME=/models`; volumes `${MATBOOK_CODEX_DIR:-~/.codex}:/codex`, `runner-token:/run/matbook:ro` and `whisper-models:/models`; network `default` only; command `matbook-analyze --watch`.
  - All services restart `unless-stopped`.
  - The app gets `runner-token:/run/matbook`.
- [ ] `compose.test.yaml` replaces Codex with `runner/tests/fake_codex.py` (mounted) and sets `MATBOOK_TRANSCRIBER=stub` and `MATBOOK_CODEX_DIR` to an empty temporary folder. `test.sh` uses it and drops the runner on the host.
- [ ] Run `bash test.sh`. The analysis test passes through the container runner.
- [ ] Run the container checks (manual, recorded in the ledger):
  - `codex --version` reports 0.172.0.
  - `codex login status` with a temporary copy of `~/.codex` mounted reports signed in.
  - `codex sandbox -- sh -c 'touch /codex/x'` fails and `codex sandbox -- true` succeeds.
  - `MATBOOK_WHISPER_MODEL=tiny` transcribes a generated 3-second clip of speech without errors.

### Task 3: `matbook` script, settings and SMB

**Files:** Create `matbook`, `matbook.env.example`, `compose.smb.yaml` and `tests/smb/test-smb.sh`. Modify `.gitignore` (add `matbook.env` and `backups/`).

- [ ] Write `test-smb.sh`:
  - Start a Samba container serving a folder that contains `Series/one.mp4`, published on `127.0.0.1:1445`.
  - Write a temporary settings file with `MATBOOK_VIDEO_SOURCE=smb` and the share.
  - Run `./matbook up` using `MATBOOK_ENV_FILE`, `MATBOOK_PROJECT` and `MATBOOK_PORT=18081`.
  - Check that `GET /api/videos` lists `Series/one.mp4`.
  - Check that a password containing a comma makes `./matbook up` exit non-zero with `MATBOOK_SMB_PASSWORD must not contain commas`.
  - Tear everything down.
- [ ] Run it; it fails because the script doesn't exist.
- [ ] Write the script:
  - Commands `up | stop | down | logs | ps | backup | config`. `down` never passes `-v`.
  - It checks the required settings for each source, computes the SMB volume hash, and exports `MATBOOK_UID`, `MATBOOK_GID`, `MATBOOK_MEDIA_DIR` and the Compose file list.
  - `backup` writes `backups/matbook-<timestamp>.sql.gz` (via `pg_dump`) and `excerpts-<timestamp>.tar.gz`.
- [ ] Run `test-smb.sh` and a local-mode `./matbook config` check; both pass.

### Task 4: Documentation and final checks

- [ ] Rewrite the README's "run" section around `matbook.env` and `./matbook up`:
  - local versus SMB;
  - Codex sign-in (`codex login`, or `--device-auth` on a machine without a browser);
  - `tailscale serve --bg 8080` and `MATBOOK_PUBLIC_URL`;
  - backup and restore.

  Keep the developer commands.
- [ ] Run `bash test.sh`, `tests/smb/test-smb.sh` and Ruff. Review the diff, then hold the final review.
