## v2.6
- **Full rename to match the Data Reclaim brand:** `takeout_indexer/search/answer/semantic.py`
  -> `reclaim_*.py`; `run_takeout.sh` -> `run_reclaim.sh`; default DB `takeout.db` -> `reclaim.db`;
  agent tool names `takeout_*` -> `reclaim_*`. Updated across scripts, SKILL.md (Claude + Hermes),
  dispatcher, schema, tests, and all docs. `fireconverter.py` and `book_compiler.py` keep their
  names (converter component). "Google Takeout" (the product) is unchanged where referenced.

## v2.5
- **Rebrand to "Data Reclaim"** (the project a passerby understands; "converter"/"takeout"
  got skipped). README/docs lead with reclaiming your data; added a note that Google Takeout
  is an export feature, not food. Skill renamed `takeout-reclaim` -> `data-reclaim`. Repo
  references updated to `QuietFireAI/data-reclaim`. Script filenames kept (`takeout_*` and
  `fireconverter.py`) since they name the real input/component.
- Added contact (support@quietfireAI.com), Buy Me a Coffee funding link + `.github/FUNDING.yml`,
  and a 5-minute Quick Start.

## v2.4
- **Correction:** Hermes uses `SKILL.md` too (earlier docs wrongly said it couldn't). Added a
  portable Hermes-compatible skill at `skills/data-reclaim/` (≤60-char description per Hermes
  house standard); the repo now doubles as a Hermes tap. Rewrote `AGENTS.md` and
  `integrations/hermes.md` accordingly.

## v2.3
- **Agent integrations** (`AGENTS.md`, `integrations/`): shared `dispatch.py` (tested) mapping
  tool calls to the local CLIs, `tools_schema.json`, and reference loops `hermes_agent.py`
  (local/private) and `gemini_agent.py` (cloud, with privacy warning). Clarifies that the
  Claude `.skill` is not loadable by Hermes/Gemini.
- Tests: added 4 dispatcher tests (15 total). Added `TESTING.md` (standalone + agent).

## v2.2
- **takeout_answer.py:** relevance now reported higher = better (was raw negative bm25);
  added `--mode semantic` so cited answers can retrieve by concept using the embeddings
  index. Keyword mode remains zero-dependency and default.
- **Tests + CI:** added `tests/test_pipeline.py` (11 end-to-end tests) and a GitHub Actions
  workflow across Python 3.9/3.11/3.12.
- Added CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, issue/PR templates, requirements-optional.txt.

# Changelog

## v2.1
- **Added `takeout_indexer.py`** (query path): ingests Takeout JSON into a local SQLite
  database + JSONL exports. Shape-agnostic, zero third-party dependencies, ~75k records/sec.
  Makes the archive queryable with SQL and AI-analyzable without uploading it.
- License set to MIT.
- Added `INSTALL_AND_USAGE.md`.

## v2.0
- **fireconverter:** auto-split large output into numbered volumes (`name.partNNN.docx`).
  Fixes unopenable million-paragraph documents and the super-linear slowdown on large files.
  Added `--max-elements`, `--quiet`; errors now go to stderr with proper exit codes.
- **book_compiler:** fixed `<w:sectPr>` corruption that produced structurally invalid
  documents. Added `--input-dir` and `--manifest` to avoid the `ARG_MAX` command-line limit
  on large Takeout archives. Master book now splits into volumes. Natural-sorted, de-duped
  input order.
- Added `run_takeout.sh` end-to-end pipeline and corrected n8n notes.

## v1.4 (original)
- `parse_known_args()` so unexpected environment args don't crash the converter.

## v1.1–v1.3 (original)
- Initial JSON→DOCX converter; argument-parsing iterations.
