# Security and privacy

This is a single-user local production tool, not a hosted service. The security
model is correspondingly narrow: keep it on loopback, keep secrets out of the
repository, treat downloaded evidence and provider responses as untrusted, and
never let a convenience feature become a publishing or shell path.

## Threat model

| Asset / entry point | Risk | Control |
| --- | --- | --- |
| Local review server | No authentication; any local process can call it | Bind to `127.0.0.1`/`localhost`/`::1` only; never expose to a network |
| Server file routes | Path traversal / arbitrary file read | Resolve and verify the path stays under `web/static`, `auditions/` or `episodes/` |
| Server request body | Memory exhaustion | 1,000,000-byte body cap; JSON, or form fields on the dashboard routes |
| Review actions | Another website posting a forged decision | POST refused unless same-origin and addressed to a loopback host name |
| Daily DAP reports | Untrusted external content, prompt injection | Treated as data only; shape checks; never executed or followed as instructions |
| Provider responses | Malformed audio/JSON, oversized data | FFmpeg decode, JSON validation, HTTP timeouts, no shell interpolation |
| API keys | Leakage via git or logs | `.env` only (git-ignored); environment variables; doctor prints presence, not values |
| Paid calls | Runaway spend | Per-request estimate guard, default $0.50; `--allow-cost` required above it |
| Model downloads | Disk exhaustion / unapproved fetch | `--allow-download` or `DISPATCH_ALLOW_MODEL_DOWNLOAD=1`; size check |
| MCP client | Broad file or shell access | Stdio server, read-only tools by default, no shell, path-contained episode lookups |
| Publication | Accidental release | `publication.published: false`; explicit review confirmations; no publish command |

The code does not claim to defend against a hostile local user, a compromised
host, malicious Chrome extensions or a browser zero-day. If the machine is
shared or untrusted, do not run the review server.

## Local server controls

`dispatch/server.py`:

- refuses a bind host outside loopback and prints why;
- sends a restrictive CSP (`default-src 'self'`; scripts self; media self; no
  frames), `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` and
  `Cache-Control: no-store`;
- restricts `/media/` and `/episode-media/` to their configured roots after
  `resolve()`, rejecting traversal;
- serves only known static files, never a directory listing;
- accepts only JSON or form bodies up to the cap, with no shell execution;
- refuses POST requests that `Sec-Fetch-Site` or `Origin` shows came from another
  site, or whose `Host` is not loopback;
- escapes all episode, evidence and reviewer text in the dashboard HTML;
- uses a lock around rating and approval writes to avoid interleaved records;
- exposes review state and artifacts locally, including audio and video.

It has **no authentication and no CSRF token**, GET requests are not checked
against a Host allow-list, and any local program can post to it. Those are
acceptable only because it is a loopback, single-user tool. Do not put it
behind a reverse proxy, port-forward it, bind `0.0.0.0`, or leave it running on a
shared machine.

## MCP server

`dispatch/mcp_server.py` is optional and stdio-only. It exposes read tools for
windows, evidence, stories, episodes, claims, providers, auditions, status and
resources. Mutation tools (`create_draft_episode`, `render_preview`) exist only
with `--allow-mutations`; they still obey the same cost/download guards and do
not publish. There is no shell tool and no arbitrary file read. Episode lookups
resolve under `EPISODES_DIR`.

The MCP server is not required for any core function. The CLI works without it.

## External data and rendering

- Daily DAP JSON is parsed and shape-checked. A missing or unexpected field is a
  reported gap, not a guess.
- Report text is never passed to a shell, `eval`, a template engine with code
  execution, or an LLM with authority to act. External content cannot change the
  review state.
- HTML transcripts escape text and URLs with `html.escape`. The render stage
  serialises episode JSON with `</` escaped before embedding it in a `<script>`.
- The renderer loads a self-contained string; it does not navigate to remote
  pages. Chrome runs headless with a fixed viewport.
- FFmpeg is invoked as a subprocess with argument arrays, not a shell string.
  Provider bytes are decoded through FFmpeg's stdin.

## Secrets and credentials

Copy `.env.example` to `.env`; never commit `.env`. Required variables are
provider-specific (`OPENAI_API_KEY`, `ELEVENLABS_API_KEY`, `AZURE_SPEECH_KEY`,
`AZURE_SPEECH_REGION`) and all are optional. `dispatch doctor` reports only which
names are present. Do not paste keys into an issue, a prompt, a transcript or a
screenshot.

If a key leaks: revoke it at the provider first, then remove it from local files.
The repository history is not a safe place to “fix” a leaked secret.

## Review and publication gates

`review_episode()` requires explicit flags for `audio_approved`,
`visual_ready` and `published`, and checks prerequisites in order. A clean lint,
a verified claim set or a rendered preview does not advance the state by itself.
Audio generation refuses to overwrite `audio_approved` or `published` work.
`publication.published` remains `false`; there is no command that flips it
silently.

## Operational checklist

```zsh
./bin/dispatch doctor
./bin/dispatch audition serve --host 127.0.0.1
lsof -nP -iTCP:8765 -sTCP:LISTEN
```

- Keep the server on loopback and stop it when finished.
- Review `git status` for `.env`, media, model weights and `var/` before a commit.
- Do not run `render final` on a machine with little free disk.
- Treat generated previews and transcripts as potentially sensitive until the
  episode is reviewed.

Report a vulnerability privately to the maintainer rather than opening a public
issue with exploit details or secrets. See [LICENSING.md](LICENSING.md) for media
rights and [HANDOFF.md](HANDOFF.md) for the pending human gate.
