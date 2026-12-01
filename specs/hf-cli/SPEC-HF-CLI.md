# SPEC - Hugging Face `hf` CLI

Station settings for the Hugging Face Hub CLI (`hf`) and the
`huggingface_hub` Python library behind it.
It is a station tool, not an agent harness.
It is here because it phones home and writes agent context, which
invariant 7 in [`docs/SPEC.md`](../../docs/SPEC.md) does not allow.

Checked against `huggingface_hub` 2.5.0 from source and the official
[environment variable reference](https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables),
2026-11-27.

## Install

- The official installer (`https://hf.co/cli/install.sh`, installed
  `huggingface_hub` 2.5.0) puts a private venv at `~/.hf-cli/venv` and
  links `~/.local/bin/hf` to it. As with any piped installer, read the
  script before running it, back up the shell profiles and diff them
  afterwards, and confirm `command -v hf` resolves to `~/.local/bin/hf`.
- `~/.local/bin` must be on `PATH`. `~/.zshrc` already adds it.
- **The installer also writes an agent skill.** It creates
  `~/.agents/skills/hf-cli/` and links it into `~/.claude/skills/hf-cli`.
  The skill's description claims every mention of Hugging Face or "AI and
  ML in general". Remove both after any install or upgrade, and do not
  run `hf skills add`. The station rule is no third-party instructions in
  agent context.

## Station config

One `FRAGMENT` in `~/.zshrc`. The variables are read when the library is
imported, so a new shell picks them up.

```sh
# Hugging Face hf CLI and huggingface_hub: no telemetry, no update or skill
# checks, and the token is sent only when a call needs it.
export HF_HUB_DISABLE_TELEMETRY=1
export HF_HUB_DISABLE_UPDATE_CHECK=1
export HF_HUB_DISABLE_IMPLICIT_TOKEN=1
```

| Variable | Effect | Cost |
|---|---|---|
| `HF_HUB_DISABLE_TELEMETRY` | Stops library telemetry calls. Removes the torch version and the detected agent harness from the User-Agent. `DO_NOT_TRACK=1` does the same; Claude Code's `settings.json` already sets it. | None |
| `HF_HUB_DISABLE_UPDATE_CHECK` | Stops the daily PyPI version check, the `hf-cli` skill freshness hint, and the GitHub check per installed CLI extension. | Update `hf` by hand |
| `HF_HUB_DISABLE_IMPLICIT_TOKEN` | The token is sent only on write calls, not on every read. | Gated or private reads need the token passed explicitly. Use the `curl -K -` form under "Getting model files", never `hf download --token`, which puts the token on the command line. |

## Left on, and why

- **Agent-harness registry fetch.** `hf` fetches `/api/agent-harnesses`
  at most once a day to detect which agent runs it. The cache is
  `~/.cache/huggingface/.agent_harnesses.json`. Telemetry off keeps the
  result out of the User-Agent, but only `HF_HUB_OFFLINE=1` stops the
  fetch, and that also stops downloads.
- **Xet transfers** (`HF_HUB_DISABLE_XET` unset). Xet is the Hub's storage
  backend and the fast path.
- **Base User-Agent.** Library name, `huggingface_hub` version and Python
  version are always sent.

## Token

- A fine-grained, read-only token, limited to public gated repos, is
  enough for gated model downloads.
- It lives at `~/.cache/huggingface/token`, mode 600. Never print it,
  `cat` it, or pass it on a command line. The one supported use is the
  `curl -K -` form under "Getting model files".

## Getting model files onto the station

The house path is `hooks/web_download.py`, not `hf download`, so every
file is scanned before use.

1. `curl -sI https://huggingface.co/<repo>/resolve/main/<file>` and take
   the `Location` header. It is a signed CDN link, valid for 1 hour, and
   anyone holding it can fetch that file until it expires, so keep
   manifests in scratch. For a gated repo, feed the token header on
   stdin. Only builtins and a file read touch the token, so it is never
   on a command line and never printed:

   ```sh
   { printf 'header = "Authorization: Bearer '; tr -d '\n' < ~/.cache/huggingface/token; printf '"\n'; } \
     | curl -sI -K - "https://huggingface.co/<repo>/resolve/main/<file>"
   ```

   Never add `-v`, `--trace` or `-L` to it, since each would print or
   forward the header.
2. Put the CDN links in the manifest. The downloader does not follow a
   redirect to another host.
3. Run the downloader under `procguard.py` with `--max-mb` above the
   file size. One file gets 600 s, so a 23 GB file needs about 40 MB/s.
4. Check each file's SHA-256 against `lfs.oid` in
   `https://huggingface.co/api/models/<repo>/tree/main`.
5. `ollama create` with a Modelfile that sets `PARAMETER num_ctx` and
   `PARAMETER num_batch 256`. With the default batch, Ollama 0.40.19
   spilled Inkling 2 Mini to CPU at a 262K context on a 64 GB machine
   and ran 8x slower. With `num_batch 256` the full 262K context fit on
   the GPU at 30 to 35 GB.
