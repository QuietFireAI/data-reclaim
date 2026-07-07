# Using this with AI agents

The tools in this repo work across agent frameworks, but the way you *load* them differs.
Two mechanisms are involved:

1. **Skills (`SKILL.md` folders)** — procedural knowledge the agent loads on demand.
   **Both Claude and Hermes use this format** (it's compatible with the agentskills.io open
   standard). A skill is a folder: `SKILL.md` + `scripts/` + `references/`.
2. **Function calling** — the agent calls tools directly. This is how **Gemini** integrates
   (it does not use `SKILL.md`). Hermes can also use this path as an alternative.

> Correction to an earlier version of this doc: Hermes **does** use `SKILL.md` — it was wrong
> to say otherwise. The only Anthropic-specific piece is the packaged `.skill` **zip**; the
> `SKILL.md` folder itself is portable across Claude and Hermes.

| Framework | How it loads this | Data location |
|-----------|-------------------|---------------|
| Claude    | `data-reclaim.skill` (packaged), or copy `skills/data-reclaim/` to `~/.claude/skills/` | local |
| Hermes    | `skills/data-reclaim/` — install as a tap or drop into `~/.hermes/skills/` | **local** |
| Gemini    | function declarations via `integrations/` (no `SKILL.md`) | **cloud — see warning** |

## Skill folder (Claude + Hermes)
`skills/data-reclaim/` is a portable skill (`SKILL.md` + `scripts/` + `references/`). Its
description is trimmed to Hermes's ≤60-char house standard; it works in Claude too.

- **Hermes — as a tap (whole repo):**
  ```bash
  hermes skills tap add QuietFireAI/data-reclaim
  ```
  Or install one skill folder directly, or drop `skills/data-reclaim/` into `~/.hermes/skills/`.
- **Claude:** install `data-reclaim.skill`, or copy `skills/data-reclaim/SKILL.md`
  (with its `scripts/`) into `~/.claude/skills/`. (The packaged `.skill` uses a longer,
  Claude-style description for better triggering.)

## Function-calling (Gemini; optional for Hermes)
`integrations/` holds a shared, tested `dispatch.py`, a `tools_schema.json`, and reference
loops `hermes_agent.py` (local) and `gemini_agent.py` (cloud). See `integrations/gemini.md`
and `integrations/hermes.md`.

## Prerequisite for any agent
```bash
python3 reclaim_indexer.py --input-dir /path/to/Takeout --db reclaim.db
```

## Privacy, stated plainly
Claude-with-skill and Hermes run the tools locally; your data stays on your machine. **Gemini
is cloud**: the tools run locally, but passages sent back to the model leave your machine.
Choose accordingly.
