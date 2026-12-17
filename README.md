# Matbook

Private, single-owner development preview. Requires Docker Compose. From the project root (Bash):

```sh
dc() { docker compose --env-file /dev/null -p matbook-dev "$@"; }
dc up -d --build --wait
dc run --rm app python -m server.demo  # optional, inserts three examples once
# http://127.0.0.1:8080
dc stop # retain database volume
```

Start with **New technique**, or run the optional demo and search `#halfgard #kneecut`. The sample illustrations and 4-second zoom loop demonstrate the reader, not actual movement instructions. Manual steps can cite sources but do not upload or play external media. Failed edits remain in the open form; revisions are retained in PostgreSQL (no history browser yet).

Only run locally on a trusted machine. The app has no login; PostgreSQL uses trust on an internal Compose network shared only with the app and worker. Do not expose ports or attach other containers. No external video or AI services are configured.

## Attach a local video

By default the video folder is empty. Choose a **dedicated folder of authorized videos** on the Docker host. All users who can reach the app can browse and stream the files in it. Use a real absolute path; confirm the folder exists first. Keep this setting in your shell for subsequent Compose commands.

```sh
export MATBOOK_MEDIA_DIR='/absolute/path/to/your/videos'
test -d "$MATBOOK_MEDIA_DIR" && dc up -d --build --wait
```

The app and worker mount the directory read-only. UID 65534 must be able to traverse the directories and read the files. MP4, MOV, WebM and MKV files appear under their folder names; hidden entries and symlinks are skipped. Browser playback depends on the original codec. When preview isn't supported, enter timestamps manually.

1. Open **New technique** or **Edit guide**. At the relevant step select **Choose video**.
2. Select a file and choose a start in seconds or use the playhead. Pick a 3–8 second loop and optional still offset within the loop. The default is its midpoint.
3. Choose **Extract locally**. One worker creates a JPEG and muted MP4. Cancel between stages, or retry after fixing a failed source. Closing the picker alone does not cancel. Choosing the identical range again reuses its result.
4. Review the preview, **Attach to step**, then **Save guide**. Neither extraction nor cancellation edits a saved guide. Click the timestamp in the reader to open the original when available.

The `data` and `excerpts` volumes hold the database and derived files respectively. Back up both. Detaching a clip does not delete assets; older revisions may still reference them. Moving or changing the source invalidates the original link, not the cached loop. Discovery uses relative path, size and modification time, not a content hash. No cloud requests or automatic transcription.

## AI drafts from a video section

Matbook can draft guides for the techniques taught in a section of a local video. The audio is transcribed on your computer with Whisper. Codex, signed in with your ChatGPT subscription, then writes the steps. Nothing is sent until you confirm.

1. **Set privacy** on the **Videos** page for a folder (applies to everything inside it) or a single video. *Transcript + stills* (the default) sends the transcript and up to 24 stills. *Transcript only* sends text only. *Local only* blocks analysis. Changing a setting cannot recall data already sent.
2. **Analyze:** choose a 10-second to 20-minute section, and optionally the instructor and focus notes, for example *"Knee cut and backstep. Skip the takedowns."* The confirmation shows exactly what will be sent.
3. **Run the analysis on your computer:** start the server with a runner token, then the runner. See [runner/README.md](runner/README.md) for setup.

   ```sh
   export MATBOOK_RUNNER_TOKEN='<long random value, same for both>'
   dc up -d --build --wait
   uv run --project runner matbook-analyze --watch
   ```

4. **Review** on the **Analyses** page. Each finished job links to its drafts. Drafts are marked AI-generated, with a still and loop per step and **Check in video:** questions for anything Codex was unsure of. Edit and verify them like any guide. Failed jobs show why and can be retried. A retry reuses the stored transcript.

Without `MATBOOK_RUNNER_TOKEN` on the server, analyses wait and the runner is refused. Analyses count against your Codex usage limit, the same one as your coding sessions. The runner must be on a machine that can reach the server. Connecting it to the media-server laptop over Tailscale is part of deployment, which isn't covered here yet.

## Testing

For the full check, free port 18080 first. Requires Node 24, npm, FFmpeg, uv and Python 3 on the host. The runner and Codex are replaced by stand-ins (`runner/tests/fake_codex.py`, `MATBOOK_TRANSCRIBER=stub`), so the check never contacts OpenAI. `test.sh` creates a disposable Compose project, checks the API, runs the mobile journeys with fresh fixtures, restarts the stack, verifies the edited guide and removes only that project's volumes.

```sh
(cd web && npm ci && npx playwright install chromium --only-shell)
bash test.sh
```

Backend alone:

```sh
dc run --build --rm app python -m pytest -q -p no:cacheprovider server/tests
```
