# Claude next to Codex

**Approved by the owner for implementation, 2026-12-22.** Every AI job can run with Codex or Claude, chosen by the owner.

## Behavior
- `ai` (`codex` or `claude`) is stored with each analysis, request and build. The default is a setting; every confirmation offers the choice and names the company that receives the text (OpenAI or Anthropic).
- A job never changes AI by itself, including when retried or when a usage limit is reached.
- A usage limit pauses only that AI for 30 minutes.
- The runner reports which AIs are signed in. Jobs for one that is not wait, and the pages say so. Whisper needs neither.
- Drafts, essays, answers and job lists show which AI wrote them.

## Running Claude
- `claude -p` with stream-json input (text and base64 stills) and `--json-schema`. The server validates the answer exactly as for Codex.
- Locked down: `--tools ""`, `--strict-mcp-config`, `--setting-sources ""`, `--safe-mode`, `--no-session-persistence`, an own system prompt and an empty working directory. It can only return structured data.
- Pinned CLI version, own sign-in volume (`claude-home`), `./matbook claude-login` and `claude-status`. Model: `MATBOOK_CLAUDE_MODEL`, default `sonnet`.

## Open until tried with a real sign-in
- How well Claude reads the stills, and whether the prompts need changes.
