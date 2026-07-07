#!/usr/bin/env python3
"""
reclaim_answer.py - answer questions from reclaim.db WITH mandatory source citations.

Purpose: reduce hallucination and drift. This tool never composes prose from thin air.
It RETRIEVES real records and returns them as verbatim quoted passages, each tagged with
a stable citation (source file + record id + type + relevance). Every passage can be
re-fetched by id to verify it against the factual record.

Retrieval modes:
  keyword  (default) - SQLite FTS5 full-text, zero dependencies. Auto-builds its index.
  semantic           - concept match via the embeddings built by reclaim_semantic.py
                       (needs fastembed + numpy; falls back with a clear message if absent).

Relevance is reported as "higher = better" in both modes.

Commands:
  ask   - retrieve the top matching records for a query, printed as cited passages.
  cite  - re-fetch one record verbatim by its id (independent verification).

Anti-hallucination contract (for any human or AI consuming the output):
  - Answer ONLY from the passages returned here.
  - Attach the [id] citation to every claim.
  - If the passages do not contain the answer, say so. Do not fill gaps from memory.
Pass --json to get machine-readable output for an agent bound by that contract.

Usage:
  python3 reclaim_answer.py ask  --db reclaim.db "python tutorials I watched" --limit 10
  python3 reclaim_answer.py ask  --db reclaim.db "feeling anxious" --mode semantic --limit 10
  python3 reclaim_answer.py ask  --db reclaim.db "searches about python" --type "My Activity" --json
  python3 reclaim_answer.py cite --db reclaim.db --id 12345
"""

import argparse
import json
import os
import sqlite3
import sys

MODEL_NAME = "BAAI/bge-small-en-v1.5"  # must match reclaim_semantic.py


def _collect_text(value, out, budget=4000):
    if sum(len(s) for s in out) > budget:
        return
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            _collect_text(v, out, budget)
    elif isinstance(value, list):
        for v in value:
            _collect_text(v, out, budget)


def ensure_search_index(conn, quiet=False):
    cur = conn.cursor()
    have = cur.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name='search'"
    ).fetchone()
    if have:
        return
    try:
        cur.execute("SELECT COUNT(*) FROM records")
    except sqlite3.OperationalError:
        print("Error: no 'records' table. Run reclaim_indexer.py first.", file=sys.stderr)
        sys.exit(1)
    if not quiet:
        print("(building search index on first use...)", file=sys.stderr)
    cur.execute("""
        CREATE VIRTUAL TABLE search USING fts5(
            text, rec_id UNINDEXED, source UNINDEXED, data_type UNINDEXED
        );
    """)
    batch = []
    for rec_id, source, data_type, record in cur.execute(
        "SELECT id, source, data_type, record FROM records"
    ).fetchall():
        try:
            obj = json.loads(record)
        except Exception:
            obj = record
        parts = []
        _collect_text(obj, parts)
        text = " ".join(parts).strip()
        if not text:
            continue
        batch.append((text, rec_id, source, data_type))
        if len(batch) >= 5000:
            conn.executemany("INSERT INTO search(text,rec_id,source,data_type) VALUES (?,?,?,?)", batch)
            batch = []
    if batch:
        conn.executemany("INSERT INTO search(text,rec_id,source,data_type) VALUES (?,?,?,?)", batch)
    conn.commit()


def _keyword_hits(conn, query, limit, data_type):
    """Return list of (rec_id, relevance) with relevance higher = better."""
    ensure_search_index(conn)
    cur = conn.cursor()
    try:
        if data_type:
            rows = cur.execute(
                "SELECT rec_id, bm25(search) FROM search "
                "WHERE search MATCH ? AND data_type=? ORDER BY bm25(search) LIMIT ?",
                (query, data_type, limit)).fetchall()
        else:
            rows = cur.execute(
                "SELECT rec_id, bm25(search) FROM search "
                "WHERE search MATCH ? ORDER BY bm25(search) LIMIT ?",
                (query, limit)).fetchall()
    except sqlite3.OperationalError as e:
        print(f"Query error (check FTS5 syntax, e.g. quotes/AND/OR): {e}", file=sys.stderr)
        sys.exit(1)
    # SQLite bm25 is negative, more-negative = better. Flip so higher = better.
    return [(rid, round(-float(score), 4)) for rid, score in rows]


def _semantic_hits(conn, query, limit, data_type):
    """Return list of (rec_id, cosine_similarity) with higher = better."""
    try:
        import numpy as np
        from fastembed import TextEmbedding
    except ImportError as e:
        print(f"Error: semantic mode needs fastembed + numpy ({e}).", file=sys.stderr)
        print("Install: pip install fastembed numpy   — or use --mode keyword (zero deps).", file=sys.stderr)
        sys.exit(1)
    cur = conn.cursor()
    have = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='embeddings'"
    ).fetchone()
    if not have:
        print("Error: no embeddings. Run: reclaim_semantic.py build --db <db>", file=sys.stderr)
        print("Or use --mode keyword (no embeddings required).", file=sys.stderr)
        sys.exit(1)
    if data_type:
        rows = cur.execute("SELECT rec_id, vec FROM embeddings WHERE data_type=?", (data_type,)).fetchall()
    else:
        rows = cur.execute("SELECT rec_id, vec FROM embeddings").fetchall()
    if not rows:
        return []
    ids = [r[0] for r in rows]
    mat = np.frombuffer(b"".join(r[1] for r in rows), dtype=np.float32).reshape(len(rows), -1)
    model = TextEmbedding(model_name=MODEL_NAME)
    qv = np.asarray(list(model.embed([query]))[0], dtype=np.float32)
    mat_n = mat / (np.linalg.norm(mat, axis=1, keepdims=True) + 1e-9)
    qn = qv / (np.linalg.norm(qv) + 1e-9)
    sims = mat_n @ qn
    order = np.argsort(-sims)[:limit]
    return [(ids[int(i)], round(float(sims[int(i)]), 4)) for i in order]


def ask(db_path, query, limit=10, data_type=None, as_json=False, mode="keyword"):
    conn = sqlite3.connect(db_path)
    if mode == "semantic":
        hits = _semantic_hits(conn, query, limit, data_type)
    else:
        hits = _keyword_hits(conn, query, limit, data_type)

    cur = conn.cursor()
    results = []
    for rec_id, relevance in hits:
        row = cur.execute(
            "SELECT source, data_type, idx, record FROM records WHERE id=?", (rec_id,)
        ).fetchone()
        if not row:
            continue
        source, dtype, idx, record = row
        results.append({
            "id": rec_id,
            "source": source,
            "source_file": os.path.basename(source),
            "data_type": dtype,
            "record_index": idx,
            "relevance": relevance,   # higher = better
            "passage": record,        # verbatim source record — the authoritative quote
        })
    conn.close()

    if as_json:
        print(json.dumps({
            "query": query,
            "mode": mode,
            "instruction": ("Answer ONLY from these passages. Cite each claim with its [id]. "
                            "If the answer is not present, say so; do not use outside knowledge."),
            "results": results,
        }, ensure_ascii=False, indent=2))
        return

    if not results:
        print("No matching records. (No answer can be grounded in the database for this query.)")
        return
    print(f"Query: {query}   [mode: {mode}]")
    print(f"{len(results)} source passage(s), relevance higher = better. "
          f"Every answer must cite an [id] below and quote it.\n")
    for r in results:
        print(f"[{r['id']}] {r['source_file']} · {r['data_type']} · relevance {r['relevance']}")
        print(f"      source: {r['source']}")
        print(f"      quote:  {r['passage']}")
        print()
    print("Verify any passage with:  reclaim_answer.py cite --db <db> --id <id>")


def cite(db_path, rec_id):
    conn = sqlite3.connect(db_path)
    row = conn.execute(
        "SELECT source, data_type, idx, record FROM records WHERE id=?", (rec_id,)
    ).fetchone()
    conn.close()
    if not row:
        print(f"No record with id={rec_id}.", file=sys.stderr)
        sys.exit(1)
    source, dtype, idx, record = row
    print(f"[{rec_id}] {dtype}")
    print(f"source: {source}  (record #{idx})")
    print(f"verbatim: {record}")


def main():
    ap = argparse.ArgumentParser(description="Answer questions from reclaim.db with source citations (anti-hallucination).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask")
    a.add_argument("--db", default="reclaim.db")
    a.add_argument("terms")
    a.add_argument("--limit", type=int, default=10)
    a.add_argument("--type", dest="data_type", default=None)
    a.add_argument("--mode", choices=["keyword", "semantic"], default="keyword",
                   help="keyword (FTS5, zero deps) or semantic (needs embeddings).")
    a.add_argument("--json", dest="as_json", action="store_true")
    c = sub.add_parser("cite")
    c.add_argument("--db", default="reclaim.db")
    c.add_argument("--id", dest="rec_id", type=int, required=True)
    args, _unknown = ap.parse_known_args()
    if args.cmd == "ask":
        ask(args.db, args.terms, limit=args.limit, data_type=args.data_type,
            as_json=args.as_json, mode=args.mode)
    else:
        cite(args.db, args.rec_id)


if __name__ == "__main__":
    main()
