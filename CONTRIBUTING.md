# Contributing

Thanks for considering a contribution.

## Ground rules
- Keep the core pipeline **dependency-light**. `reclaim_indexer.py`, `reclaim_search.py`,
  and `reclaim_answer.py` (keyword mode) must stay standard-library only. Heavier features
  (e.g. embeddings) go behind an optional import with a clear fallback message.
- **Local-only.** No tool may transmit user data off the machine. The one network action
  allowed is `reclaim_semantic.py` downloading its embedding model on first run.
- **Tests must pass.** Run `python -m unittest discover -s tests -v` before opening a PR.
  Add a test for any new behavior. DOCX-producing changes must assert structural validity
  (exactly one trailing `<w:sectPr>`).

## Dev setup
```bash
pip install -r requirements.txt            # core (python-docx)
pip install -r requirements-optional.txt   # only if touching semantic search
python -m unittest discover -s tests -v
```

## Scope
This project reclaims and queries personal data exports locally. Please keep additions
aligned with that: privacy-preserving, offline-capable, and honest about limitations in
both code comments and docs.

## Contact
Questions: **support@quietfireAI.com**. Support the project: https://buymeacoffee.com/jeffphillips ☕
