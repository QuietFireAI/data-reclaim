#!/usr/bin/env python3
"""
reclaim_search.py - local full-text search over your indexed Takeout data.

Runs on top of the SQLite database produced by reclaim_indexer.py. Uses SQLite's
built-in FTS5 full-text engine with BM25 relevance ranking. ZERO third-party
dependencies -- it runs anywhere Python does, including a NAS.

Honest scope note:
  This searches the TEXT in your records (search queries, video titles, activity
  descriptions, etc.). It deliberately does little for pure numeric telemetry like
  raw location coordinates -- there is no meaningful text to match there, and that
  is the correct behavior. For "what did I search / watch / do about X", this is
  the right tool. For fuzzy semantic matching ("anxiety" finding "panic attack"),
  see the optional embeddings layer in references/semantic_search.md -- NOT built
  into this file because it requires a heavy model dependency.

Usage:
  python3 reclaim_search.py build  --db reclaim.db
  python3 reclaim_search.py query  --db reclaim.db "panic attack" --limit 20
  python3 reclaim_search.py query  --db reclaim.db "python OR rust" --type "My Activity"
"""

import argparse
import json
import sqlite3
import sys


def collect_text(value, out, budget=4000):
    """Recursively gather string values from a record into one text blob."""
    if len(out) and sum(len(s) for s in out) > budget:
        return
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            collect_text(v, out, budget)
    elif isinstance(value, list):
        for v in value:
            collect_text(v, out, budget)
    # numbers/bools/null contribute no searchable text (correct for location data)


def build_index(db_path, quiet=False):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    # Verify the indexer ran
    try:
        total = cur.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    except sqlite3.OperationalError:
        print("Error: no 'records' table. Run reclaim_indexer.py first.", file=sys.stderr)
        sys.exit(1)

    cur.execute("DROP TABLE IF EXISTS search;")
    cur.execute("""
        CREATE VIRTUAL TABLE search USING fts5(
            text,
            rec_id UNINDEXED,
            source UNINDEXED,
            data_type UNINDEXED
        );
    """)

    inserted = 0
    batch = []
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
            continue  # nothing searchable (e.g. pure location coordinates)
        batch.append((text, rec_id, source, data_type))
        if len(batch) >= 5000:
            conn.executemany("INSERT INTO search(text,rec_id,source,data_type) VALUES (?,?,?,?)", batch)
            inserted += len(batch); batch = []
    if batch:
        conn.executemany("INSERT INTO search(text,rec_id,source,data_type) VALUES (?,?,?,?)", batch)
        inserted += len(batch)
    conn.commit()
    conn.close()
    if not quiet:
        skipped = total - inserted
        print(f"Indexed {inserted} text records for search ({skipped} had no searchable text, e.g. location).")


def query_index(db_path, query, limit=20, data_type=None, quiet=False):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        if data_type:
            sql = ("SELECT data_type, source, snippet(search,0,'[',']','…',12), bm25(search) "
                   "FROM search WHERE search MATCH ? AND data_type=? ORDER BY bm25(search) LIMIT ?")
            rows = cur.execute(sql, (query, data_type, limit)).fetchall()
        else:
            sql = ("SELECT data_type, source, snippet(search,0,'[',']','…',12), bm25(search) "
                   "FROM search WHERE search MATCH ? ORDER BY bm25(search) LIMIT ?")
            rows = cur.execute(sql, (query, limit)).fetchall()
    except sqlite3.OperationalError as e:
        if "no such table: search" in str(e):
            print("Error: search index not built. Run: reclaim_search.py build --db <db>", file=sys.stderr)
            sys.exit(1)
        print(f"Query error (check FTS5 syntax): {e}", file=sys.stderr)
        sys.exit(1)
    conn.close()

    if not rows:
        print("No matches.")
        return
    for dtype, source, snip, score in rows:
        import os
        print(f"[{dtype}] {os.path.basename(source)}")
        print(f"    {snip}")


def main():
    ap = argparse.ArgumentParser(description="Full-text search over indexed Takeout data (local, FTS5).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="Build/rebuild the search index from reclaim.db")
    b.add_argument("--db", default="reclaim.db")
    b.add_argument("--quiet", action="store_true")

    q = sub.add_parser("query", help="Search the index")
    q.add_argument("--db", default="reclaim.db")
    q.add_argument("terms", help="FTS5 query (supports AND/OR/NOT, \"phrases\", prefix*)")
    q.add_argument("--limit", type=int, default=20)
    q.add_argument("--type", dest="data_type", default=None, help="Restrict to a data_type (e.g. 'My Activity').")

    args, _unknown = ap.parse_known_args()
    if args.cmd == "build":
        build_index(args.db, quiet=args.quiet)
    else:
        query_index(args.db, args.terms, limit=args.limit, data_type=args.data_type)


if __name__ == "__main__":
    main()
