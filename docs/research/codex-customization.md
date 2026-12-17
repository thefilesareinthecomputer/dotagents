---
type: reference
title: docs-research-codex-customization
description: Official documentation research for Codex skills, hooks, configuration, and execution environments.
tags: [codex, skills, hooks, configuration, environments, reference]
updated: 2026-12-16
---

# CODEX CUSTOMIZATION REFERENCE

## Research scope

Access date: 2026-12-16. All eight requested pages were accessible. This is documentation research, with no live behavior probes or installation. Quotations are short supporting excerpts; documented behavior is not verification of an installed version.

## Hooks

“Non-managed hooks must be reviewed and trusted before they run.” Changed definitions need review via CLI `/hooks` or desktop Settings > Hooks. Managed scripts need installation. Discovery: `/etc/codex/hooks.json`, `$CODEX_HOME/hooks.json` (default `~/.codex/hooks.json`), trusted `.codex/hooks.json`; inline `[hooks]` also works. Sources combine; duplicates can execute twice. [Hooks](https://learn.chatgpt.com/docs/hooks)

Shape: `hooks.EVENT = [{matcher, hooks: [{type, command, timeout}]}]`; handlers support `command` and `mcp_tool`; `prompt`/`agent` are skipped. Events: `SessionStart`, `SessionEnd`, `SubagentStart`, `SubagentStop`, `PreToolUse`, `PermissionRequest`, `PostToolUse`, `PreCompact`, `PostCompact`, `UserPromptSubmit`, `Stop`, `Interrupt`, `PreModelRequest`, `PostModelRequest`. [Hooks](https://learn.chatgpt.com/docs/hooks)

`PreToolUse`: `hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:…}` blocks; exit 2 plus stderr also blocks. `ask` fails, reports error, continues execution. `PermissionRequest`: `hookSpecificOutput:{hookEventName:"PermissionRequest",decision:{behavior:"deny",message:…}}`; any deny wins; allow bypasses the prompt; no decision preserves approval. `PostToolUse` cannot undo effects. Background hooks cannot enforce decisions. Hooks are incomplete enforcement boundaries. [Hooks](https://learn.chatgpt.com/docs/hooks)

## Skills and shared discovery

“Codex supports symlinked skill folders”. User discovery uses `$HOME/.agents/skills`; repository discovery scans `.agents/skills` from the working directory through repository root; admin discovery uses `/etc/codex/skills`; built-ins are bundled. Same-name skills can both appear, without merging. A skill requires `SKILL.md` with `name` and `description`; optional `agents/openai.yaml` supplies UI metadata, invocation policy, and dependencies. [Build skills](https://learn.chatgpt.com/docs/build-skills)

CLI 0.176.0 onward omits descriptions from the initial skill list by default; `[features] omit_skill_descriptions = false` restores them. Explicit invocation is `@` in ChatGPT, `/skills` or `$` in CLI/IDE. Local changes are detected automatically; restart if missing. `[[skills.config]]` accepts one `path` or `name` selector plus `enabled`; last matching entry wins. A trusted project can disable bundled skills with `[skills.bundled] enabled = false`. [Build skills](https://learn.chatgpt.com/docs/build-skills)

## Environment boundaries

“Both Local and Worktree chats run on your computer.” Local uses the project directory; Worktree isolates Git files; Cloud runs a remote task with its own working files. Local files, processes, browser sign-ins, and VPN access do not transfer automatically. Editing task files does not update a published environment; future starting points require updating and republishing its setup. [Codex environments](https://learn.chatgpt.com/docs/environments/modes)

Worktrees require Git and default to “detached HEAD”. Managed worktrees default to `$CODEX_HOME/worktrees`; Settings > Worktrees can change the root. Handoff moves chat/code between Local and Worktree. `.worktreeinclude` copies matching ignored files into local managed worktrees, skipping source symlinks; it does not apply to remote or manually created Git worktrees. Ignored `AGENTS.override.md` is copied automatically. Default retention is 15 managed worktrees; pinned/in-progress chats protect them, and deletion saves a restorable snapshot. [Worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees)

A dev box is a persistent remote Linux development host connected over SSH: “Codex’s remote app server and tools run on the host”. The configured model service handles inference. It differs from OpenAI-hosted Cloud execution. The documented EC2 setup is an example with user-managed infrastructure and costs, not a requirement for local customization. [Set up a dev box](https://learn.chatgpt.com/docs/environments/dev-box)

## Configuration and surface distinctions

“Cloud tasks run in a managed environment and don’t read local Codex configuration files.” Desktop Codex agents inherit CLI/IDE agent configuration. Personal defaults use `~/.codex/config.toml`; trusted project/subfolder `.codex/config.toml` supplies overrides. CLI flags and `--config` have highest precedence; `/debug-config` inspects layers and managed requirements, `/status` shows model/approvals/writable roots/usage, and `--strict-config` rejects unknown keys. Shared MCP settings live in `config.toml`. IDE editor settings are separate `chatgpt.*` settings. [Developer settings](https://learn.chatgpt.com/docs/developer-settings?surface=app)

CLI customization is terminal-specific. `/theme` saves `tui.theme` under `$CODEX_HOME/config.toml`; custom themes go under `$CODEX_HOME/themes`. `tui.max_conversation_width` controls terminal width. `codex completion` generates shell completions. “For longer prompts, press” Ctrl+G to edit using `VISUAL`, falling back to `EDITOR`. [CLI customization](https://learn.chatgpt.com/docs/cli-customization)

Despite `surface=app`, the commands reference catalogs CLI commands and flags alongside desktop links. “ChatGPT web has its own composer command menu.” CLI options do not thereby apply to web. Desktop composer examples include `/init`, `/mcp`, `/plan`, `/review`, `/status`. CLI `-c key=value` overrides defaults for one invocation. `--dangerously-bypass-hook-trust` bypasses persisted hook review for a run. [Developer commands](https://learn.chatgpt.com/docs/developer-commands?surface=app)

## Remote controls and telemetry coverage

The commands page documents `codex remote-control`, including `start`, `stop`, and `pair`. The bare command starts remote control through an eligible managed background server with foreground fallback; `--no-daemon` requests foreground operation. This research did not run these commands. No disabled-by-default claim is established here. [Developer commands](https://learn.chatgpt.com/docs/developer-commands?surface=app)

The inspected developer settings, developer commands, and dev-box pages contained no match for `telemetry`. This is a coverage limitation, not evidence that telemetry is absent or disabled. Telemetry keys, remote supervision/session-export controls, and their complete disablement requirements remain unverified. Leads: the settings page links Configuration reference and Advanced configuration, outside this bounded research. [Developer settings](https://learn.chatgpt.com/docs/developer-settings?surface=app), [Developer commands](https://learn.chatgpt.com/docs/developer-commands?surface=app), [Dev box](https://learn.chatgpt.com/docs/environments/dev-box)

## Implications and unresolved questions

Shared `~/.agents/skills` has direct documented discovery. These pages do not establish automatic discovery for shared `~/.agents/{agents,hooks,lib,docs,kb}` or generic `.codex` source files beyond the named configuration/hook locations. Treat further seeding as an implementation proposal requiring separate verification. Claude compatibility remains untested. [Build skills](https://learn.chatgpt.com/docs/build-skills), [Hooks](https://learn.chatgpt.com/docs/hooks), [Developer settings](https://learn.chatgpt.com/docs/developer-settings?surface=app)
