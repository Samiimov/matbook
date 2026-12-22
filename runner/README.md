# Matbook analysis runner

`matbook-analyze` picks up the analyses you confirm in Matbook and processes them on **this computer**:

1. downloads the section's audio and, when your privacy setting allows it, its stills;
2. transcribes the audio locally with faster-whisper (audio never leaves this computer);
3. rechecks the privacy setting, then asks the Codex CLI, signed in with your ChatGPT account, for structured drafts;
4. sends the result back to Matbook, which checks it before publishing anything.

Codex runs in a read-only sandbox in an empty temporary directory, without web search. Claude runs without any tools, settings, plugins or saved sessions, so it can only return data. Temporary files are deleted after each job.

## Setup

Normally you don't set up the runner yourself: `./matbook up` starts it as the `runner` container with its own Codex folder (the `codex-home` volume) and a token the server creates automatically. Sign it in once with `./matbook codex-login`; `./matbook codex-status` checks it. See the main [README](../README.md).

To run it **outside Docker**, for example on another computer that reaches Matbook over Tailscale (Linux):

```sh
uv sync --project runner --extra whisper   # first run downloads the Whisper model (~0.5 GB for "small")
codex login                                # once; uses your ChatGPT subscription
./matbook compose exec app cat /run/matbook/runner-token   # on the Matbook machine: the token
```

Keep the token out of the repository and shell history where you can. If you also leave the `runner` container running on the Matbook machine, the two runners share the work: each job goes to whichever claims it first.

## Run

```sh
export MATBOOK_RUNNER_TOKEN='<the token>'
uv run --project runner matbook-analyze --server https://<matbook address> --watch
```

Settings (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `MATBOOK_RUNNER_TOKEN` | required outside Docker | The server's token |
| `MATBOOK_RUNNER_TOKEN_FILE` | set in Docker | File holding the token (the container's default) |
| `MATBOOK_SERVER` / `--server` | `http://127.0.0.1:8080` | Matbook address |
| `MATBOOK_WHISPER_MODEL` | `small` | faster-whisper model; `medium` is more accurate and slower |
| `MATBOOK_CODEX_BIN` | `codex` | Codex executable |
| `MATBOOK_CLAUDE_BIN` | `claude` | Claude executable |
| `MATBOOK_CLAUDE_MODEL` | `sonnet` | Model for Claude jobs |
| `MATBOOK_TRANSCRIBER` | `whisper` | `stub` returns fixed text; for tests and demos only |

Analyses count against your ChatGPT plan's Codex usage limit, the same limit as your coding sessions. When it is reached the analysis fails with "Codex usage limit reached — retry later"; retrying later reuses the stored transcript.

## Tests

```sh
cd runner && uv run pytest -q tests
```

The tests use `tests/fake_codex.py` and never contact OpenAI.
