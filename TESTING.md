# Testing Guide

Two levels: (1) test the tools by themselves, (2) test them inside an agent deployment.

## 1. Standalone

### Automated suite (fastest confidence)
```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
```
Covers: DOCX validity (single trailing `sectPr`), volume-splitting, book merge, indexing
counts/shapes, full-text search, cited answers (relevance higher = better), the no-match
refusal, `cite` round-trip, and the agent dispatcher. The semantic test auto-skips unless
`fastembed` + `numpy` are installed.

### Manual smoke test on real-ish data
```bash
# make a tiny fake Takeout
mkdir -p /tmp/tk/Takeout/"My Activity"/Search
echo '[{"header":"Search","title":"searched for python","time":"2024-06-11"}]' \
  > /tmp/tk/Takeout/"My Activity"/Search/MyActivity.json

python3 reclaim_indexer.py --input-dir /tmp/tk/Takeout --db /tmp/t.db     # ingest
sqlite3 /tmp/t.db "SELECT data_type, n_records FROM sources;"             # counts
python3 reclaim_answer.py ask --db /tmp/t.db "python" --limit 5           # cited answer
```
Expect: a `[id]` line + a verbatim `quote:` line, relevance shown higher = better. A query
with no match must print "No answer can be grounded in the database" — not a guess.

### Semantic (optional)
```bash
pip install -r requirements-optional.txt
python3 reclaim_semantic.py build --db /tmp/t.db
python3 reclaim_answer.py ask --db /tmp/t.db "feeling anxious" --mode semantic
```

## 2. Agent deployment

### Test the tool layer WITHOUT any model (deterministic)
The dispatcher is what an agent actually invokes. Test it directly:
```bash
python3 integrations/dispatch.py --db /tmp/t.db --tool reclaim_answer_ask \
  --args '{"query":"python","limit":3}'
```
Expect JSON with `"ok": true`, a `results` array of cited passages, and an `instruction`
field carrying the cite-or-refuse contract. Then verify a citation:
```bash
python3 integrations/dispatch.py --db /tmp/t.db --tool reclaim_answer_cite --args '{"id":1}'
```

If dispatch works, the tools are agent-ready; anything above that is the model wiring.

### Test with a model
- **Hermes (local):** follow `integrations/hermes.md`, then:
  ```bash
  python3 integrations/hermes_agent.py "what did I search about python?"
  ```
  Verify the model's answer cites an `[id]` you can re-check with `dispatch ... cite`.
- **Gemini (cloud — see privacy warning):** follow `integrations/gemini.md`, then run
  `gemini_agent.py`. Same check: every claim should carry a citable `[id]`.

### What "passing" means for an agent
1. The model actually calls a tool (doesn't answer from its own memory).
2. Every factual claim carries an `[id]` that `cite` resolves to the same text.
3. For an out-of-data question, the agent says it's not in the data instead of inventing.

If (2) or (3) fail, the model is drifting — tighten the system prompt (the cite-or-refuse
instruction is already in `dispatch`'s output and the agent system prompts) or lower
temperature.
