# 0008. Claude vision recognizer: `claude -p` for development, the API for deployment

- **Status:** accepted
- **Date:** 2026-12-10

## Context

Stage 1 compares recognition strategies on the same labelled photos (ADR 0004/0006). The
vision-LLM candidate is Claude. Development and evaluation happen on the developer's machine,
where a Claude subscription and the Claude Code CLI are already set up; there is no API key yet.

## Decision

- **Development and evaluation** use `ClaudeCliReader`, which runs `claude -p` (Claude Code's
  non-interactive mode) on the developer's subscription. Each call is an isolated session: a
  task-specific system prompt, only the `Read` tool, access to one temporary folder holding the
  image, no MCP servers, no saved session, and output validated with `--json-schema`. It runs
  without `CLAUDE*` environment variables, so it starts like a fresh CLI run even from inside a
  Claude Code session. `--bare` isn't used because it never reads subscription credentials.
- **Deployment** (any Kibitz serving other people) will use an Anthropic API reader with its own
  credentials. A subscription is for the developer's own use, not for powering a service.
- **Shared by both:** `adapters/claude_vision.py`: the prompt, the output schema, and the image
  handling from Claude's vision guide. Each image is resized to exactly the size Claude processes
  (high-resolution tier: 2576 px edge, 4784 visual tokens), its pixel size is stated in the
  prompt, boxes come back as absolute pixels, and our code normalises them to 0–1.
- **Model:** `claude-opus-5-5` by default, configurable with `VISION_MODEL`.
- **Account** (added 2026-12-27): the default `claude` sign-in, or another signed-in account's
  Claude Code config folder with `VISION_CLAUDE_CONFIG_DIR` (passed to the child as
  `CLAUDE_CONFIG_DIR`; every other `CLAUDE*` variable is still dropped).
- **No UI-text filter** on Claude's output: it's asked for titles only, and the filter would drop
  number titles (*1917*) that Claude can read correctly. The title lookup still decides matches.
- **Cost reporting:** the CLI's `total_cost_usd` is recorded as the API-equivalent cost (not
  billed on a subscription), so evaluations also project what the API would cost.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| API key now | The deployment path from day one; faster per call | No key yet; per-call billing during exploration |
| Claude Agent SDK | Programmatic Claude Code | Heavier dependency for a single-shot call; same subscription question |
| **`claude -p` now, API later** | Works today on the existing subscription; one shared prompt/schema module | ~7 s per frame (session start-up); dev-only |

## Consequences

- On 3 synthetic frames (flat rendered text, real 96k-title index):

  | Recognizer | Titles | Wrong | p50 per frame | Cost per frame (API-equivalent) |
  |---|---|---|---|---|
  | RapidOCR + lookup | 10/10 | 0 | ~0.5 s | $0 |
  | Claude Opus 5.5 (`claude -p`) + lookup | 10/10 | 0 | ~6.8 s | ~$0.023 |
  | Claude Haiku 5.5 (`claude -p`) + lookup | 10/10 | 0 | ~4.4 s | ~$0.0008 |

  Synthetic text is easy for all three; real photos will separate them. If Haiku holds up on
  real photos, it's ~28x cheaper than Opus per frame.
- The API reader is a transport swap: same prompt, schema, sizing and box conversion.
- A live test exists but only runs with `KIBITZ_LIVE_CLAUDE=1`, so CI and `just test` never spend
  subscription usage.
