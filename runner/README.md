# Matbook analysis runner

`matbook-analyze` picks up the analyses you confirm in Matbook and processes them on **this computer**:

1. downloads the section's audio and, when your privacy setting allows it, its stills;
2. transcribes the audio locally with faster-whisper (audio never leaves this computer);
3. rechecks the privacy setting, then asks the Codex CLI, signed in with your ChatGPT account, for structured drafts;
4. sends the result back to Matbook, which checks it before publishing anything.

Codex runs in a read-only sandbox in an empty temporary directory, without web search. Temporary files are deleted after each job.

## Setup (Linux)

```sh
uv sync --project runner --extra whisper   # first run downloads the Whisper model (~0.5 GB for "small")
codex login                                # once; uses your ChatGPT subscription
```

Pick a long random token and give the **same value** to the server and the runner. Keep it out of the repository and out of your shell history where you can:

```sh
export MATBOOK_RUNNER_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose --env-file /dev/null -p matbook-dev up -d --wait   # server picks up the token
```

## Run

```sh
uv run --project runner matbook-analyze            # process waiting analyses, then exit
uv run --project runner matbook-analyze --watch    # keep waiting for new ones
```

Settings (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `MATBOOK_RUNNER_TOKEN` | required | Shared with the server |
| `MATBOOK_SERVER` / `--server` | `http://127.0.0.1:8080` | Matbook address |
| `MATBOOK_WHISPER_MODEL` | `small` | faster-whisper model; `medium` is more accurate and slower |
| `MATBOOK_CODEX_BIN` | `codex` | Codex executable |
| `MATBOOK_TRANSCRIBER` | `whisper` | `stub` returns fixed text; for tests and demos only |

Analyses count against your ChatGPT plan's Codex usage limit, the same limit as your coding sessions. When it is reached the analysis fails with "Codex usage limit reached — retry later"; retrying later reuses the stored transcript.

## Tests

```sh
cd runner && uv run pytest -q tests
```

The tests use `tests/fake_codex.py` and never contact OpenAI.
