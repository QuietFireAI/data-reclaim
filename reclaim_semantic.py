#!/usr/bin/env python3
"""
reclaim_semantic.py - OPTIONAL local semantic (vector) search over Takeout text.

This is the Phase 2 layer. Unlike reclaim_search.py (keyword/FTS5, zero deps), this
does *conceptual* matching -- a query for "anxiety" can surface a record about a
"panic attack" even with no shared words. It runs a local embedding model via
fastembed (ONNX); no data leaves the machine.

HONEST DEPENDENCY / HARDWARE WARNING:
  - Requires `fastembed` and `numpy` (pip install fastembed numpy).
  - First run downloads an embedding model (~130 MB) once, then works offline.
  - It needs a CPU that runs onnxruntime. On a low-power / ARM NAS this may be slow
    or may not run at all. If it won't run on your NAS, use reclaim_search.py (FTS5)
    instead -- it covers most "find my data" needs with zero dependencies.
  - Only TEXT records are embedded (searches, video titles, activity). Pure numeric
    location data is skipped by design -- embedding coordinates is meaningless.
  - Query loads the stored vectors into RAM (bge-small = 384 dims = ~1.5 KB/record;
    100k text records ≈ 150 MB). Fine for text data; location is excluded anyway.

Usage:
  python3 reclaim_semantic.py build --db reclaim.db
  python3 reclaim_semantic.py query --db reclaim.db "feeling anxious" --limit 10
"""

import argparse
import json
import os
import sqlite3
import sys

MODEL_NAME = "BAAI/bge-small-en-v1.5"  # 384-dim, small, local


def _need_deps():
    try:
        import numpy  # noqa
        from fastembed import TextEmbedding  # noqa
    except ImportError as e:
        print(f"Error: missing dependency ({e}). Install with: pip install fastembed numpy", file=sys.stderr)
        print("If this won't run on your hardware, use reclaim_search.py (FTS5, zero deps) instead.", file=sys.stderr)
        sys.exit(1)


def collect_text(value, out, budget=2000):
    if sum(len(s) for s in out) > budget:
        return
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            collect_text(v, out, budget)
    elif isinstance(value, list):
        for v in value:
            collect_text(v, out, budget)


def build(db_path, quiet=False):
    _need_deps()
    import numpy as np
    from fastembed import TextEmbedding

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM records")
    except sqlite3.OperationalError:
        print("Error: no 'records' table. Run reclaim_indexer.py first.", file=sys.stderr)
        sys.exit(1)

    cur.execute("DROP TABLE IF EXISTS embeddings;")
    cur.execute("""
        CREATE TABLE embeddings (
            rec_id    INTEGER PRIMARY KEY,
            source    TEXT,
            data_type TEXT,
            text      TEXT,
            vec       BLOB
        );
    """)

    ids, sources, dtypes, texts = [], [], [], []
    for rec_id, source, data_type, record in cur.execute(
        "SELECT id, source, data_type, record FROM records"
    ).fetchall():
        try:
            obj = json.loads(record)
        except Exception:
            obj = record
        parts = []
        collect_text(obj, parts)
        text = " ".join(parts).strip()
        if not text:
            continue
        ids.append(rec_id); sources.append(source); dtypes.append(data_type); texts.append(text)

    if not texts:
        print("No text records to embed.")
        return

    if not quiet:
        print(f"Embedding {len(texts)} text records with {MODEL_NAME} (first run downloads the model)...")
    model = TextEmbedding(model_name=MODEL_NAME)

    rows = []
    BATCH = 256
    done = 0
    for start in range(0, len(texts), BATCH):
        chunk = texts[start:start + BATCH]
        vecs = list(model.embed(chunk))
        for j, v in enumerate(vecs):
            k = start + j
            rows.append((ids[k], sources[k], dtypes[k], texts[k],
                         np.asarray(v, dtype=np.float32).tobytes()))
        done += len(chunk)
        if not quiet and done % 1024 == 0:
            print(f"  embedded {done}/{len(texts)}")
    conn.executemany(
        "INSERT OR REPLACE INTO embeddings(rec_id,source,data_type,text,vec) VALUES (?,?,?,?,?)", rows
    )
    conn.commit()
    conn.close()
    if not quiet:
        print(f"Done. Embedded {len(rows)} records into 'embeddings'.")


def query(db_path, q, limit=10, data_type=None):
    _need_deps()
    import numpy as np
    from fastembed import TextEmbedding

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        if data_type:
            rows = cur.execute(
                "SELECT source, data_type, text, vec FROM embeddings WHERE data_type=?", (data_type,)
            ).fetchall()
        else:
            rows = cur.execute("SELECT source, data_type, text, vec FROM embeddings").fetchall()
    except sqlite3.OperationalError:
        print("Error: no embeddings. Run: reclaim_semantic.py build --db <db>", file=sys.stderr)
        sys.exit(1)
    conn.close()

    if not rows:
        print("No embeddings found (nothing to search).")
        return

    mat = np.frombuffer(b"".join(r[3] for r in rows), dtype=np.float32).reshape(len(rows), -1)
    model = TextEmbedding(model_name=MODEL_NAME)
    qv = np.asarray(list(model.embed([q]))[0], dtype=np.float32)

    mat_n = mat / (np.linalg.norm(mat, axis=1, keepdims=True) + 1e-9)
    qn = qv / (np.linalg.norm(qv) + 1e-9)
    sims = mat_n @ qn
    top = np.argsort(-sims)[:limit]
    for i in top:
        src, dtype, text, _ = rows[int(i)]
        snippet = text[:120].replace("\n", " ")
        print(f"{sims[int(i)]:.3f}  [{dtype}] {os.path.basename(src)}")
        print(f"        {snippet}")


def main():
    ap = argparse.ArgumentParser(description="Optional local semantic search over Takeout text (fastembed).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("--db", default="reclaim.db"); b.add_argument("--quiet", action="store_true")
    q = sub.add_parser("query"); q.add_argument("--db", default="reclaim.db")
    q.add_argument("terms"); q.add_argument("--limit", type=int, default=10)
    q.add_argument("--type", dest="data_type", default=None)
    args, _unknown = ap.parse_known_args()
    if args.cmd == "build":
        build(args.db, quiet=args.quiet)
    else:
        query(args.db, args.terms, limit=args.limit, data_type=args.data_type)


if __name__ == "__main__":
    main()
