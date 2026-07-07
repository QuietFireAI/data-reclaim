#!/usr/bin/env python3
"""
reclaim_indexer.py - turn a Google Takeout archive into QUERYABLE local data.

This is the "use your data" path, as opposed to fireconverter's "read your data" path.
It ingests every JSON file under a Takeout tree and produces:

  1. A local SQLite database  (reclaim.db)
     - one row per record, shape-agnostic, queryable with SQLite's built-in JSON
       functions (json_extract). Works on any Takeout file shape without guessing
       a fixed schema.
     - a `sources` table summarizing each file (record count, detected shape).

  2. An AI-ready JSONL export  (<name>.jsonl next to each source)
     - one record per line. This is the "structured document an AI can analyze"
       form: stream a file (or a SQL query's rows) to any model, local or otherwise,
       WITHOUT uploading the whole archive.

Everything is local. No network calls. sqlite3 and json are Python standard library —
this tool has ZERO third-party dependencies.

Query examples (after indexing):
  sqlite3 reclaim.db "SELECT COUNT(*) FROM records;"
  sqlite3 reclaim.db "SELECT json_extract(record,'$.title')
                      FROM records WHERE source LIKE '%watch-history%' LIMIT 20;"
  sqlite3 reclaim.db "SELECT source, n_records FROM sources ORDER BY n_records DESC;"
"""

import argparse
import json
import os
import sqlite3
import sys


def extract_records(data):
    """
    Return (records_list, shape_label) for arbitrary Takeout JSON.

    Handled shapes:
      - top-level list                      -> the list itself
      - dict with exactly one list value    -> that list (e.g. {"locations":[...]})
      - dict with a single obvious array key -> that array
      - any other dict                      -> [dict] (one record)
    """
    if isinstance(data, list):
        return data, "list"
    if isinstance(data, dict):
        list_values = [(k, v) for k, v in data.items() if isinstance(v, list)]
        if len(list_values) == 1:
            k, v = list_values[0]
            return v, f"dict.{k}[]"
        # multiple or zero arrays: treat whole dict as a single record
        return [data], "dict"
    # scalar
    return [data], "scalar"


def init_db(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS records (
            id        INTEGER PRIMARY KEY,
            source    TEXT NOT NULL,
            data_type TEXT,
            idx       INTEGER,
            record    TEXT NOT NULL
        );
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sources (
            source    TEXT PRIMARY KEY,
            data_type TEXT,
            shape     TEXT,
            n_records INTEGER
        );
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_records_source ON records(source);")
    return conn


def guess_data_type(source):
    name = os.path.basename(source).lower()
    parent = os.path.basename(os.path.dirname(source)).lower()
    table = f"{parent} {name}"
    for key, label in [
        ("location", "Location History"),
        ("watch-history", "YouTube Watch History"),
        ("search-history", "YouTube Search History"),
        ("myactivity", "My Activity"),
        ("my activity", "My Activity"),
        ("timeline", "Semantic Location"),
        ("subscription", "Subscriptions"),
        ("bookmark", "Bookmarks"),
        ("contact", "Contacts"),
    ]:
        if key in table:
            return label
    return "Unknown"


def index_file(conn, json_path, write_jsonl=True, quiet=False):
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        if not quiet:
            print(f"  skip (bad JSON): {json_path} ({e})", file=sys.stderr)
        return 0

    records, shape = extract_records(data)
    data_type = guess_data_type(json_path)

    rows = []
    jsonl_lines = []
    for i, rec in enumerate(records):
        rec_json = json.dumps(rec, ensure_ascii=False, separators=(",", ":"))
        rows.append((json_path, data_type, i, rec_json))
        if write_jsonl:
            jsonl_lines.append(rec_json)

    conn.executemany(
        "INSERT INTO records(source, data_type, idx, record) VALUES (?,?,?,?)", rows
    )
    conn.execute(
        "INSERT OR REPLACE INTO sources(source, data_type, shape, n_records) VALUES (?,?,?,?)",
        (json_path, data_type, shape, len(records)),
    )

    if write_jsonl and jsonl_lines:
        with open(f"{os.path.splitext(json_path)[0]}.jsonl", "w", encoding="utf-8") as out:
            out.write("\n".join(jsonl_lines) + "\n")

    return len(records)


def main():
    ap = argparse.ArgumentParser(description="Index a Takeout tree into queryable SQLite + JSONL (fully local).")
    ap.add_argument("--input-dir", required=True, help="Directory to scan recursively for *.json.")
    ap.add_argument("--db", default="reclaim.db", help="Output SQLite database path (default reclaim.db).")
    ap.add_argument("--no-jsonl", action="store_true", help="Do not write per-file .jsonl exports.")
    ap.add_argument("--quiet", action="store_true")
    args, _unknown = ap.parse_known_args()

    if not os.path.isdir(args.input_dir):
        print(f"Error: not a directory: {args.input_dir}", file=sys.stderr)
        sys.exit(1)

    conn = init_db(args.db)
    json_files = []
    for root, _dirs, names in os.walk(args.input_dir):
        for n in names:
            if n.lower().endswith(".json"):
                json_files.append(os.path.join(root, n))
    json_files.sort()

    total_records = 0
    for i, jf in enumerate(json_files, 1):
        n = index_file(conn, jf, write_jsonl=not args.no_jsonl, quiet=args.quiet)
        total_records += n
        if not args.quiet and (i == 1 or i % 500 == 0 or i == len(json_files)):
            print(f"  indexed {i}/{len(json_files)} files, {total_records} records so far")
        if i % 1000 == 0:
            conn.commit()
    conn.commit()

    n_sources = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    conn.close()
    if not args.quiet:
        print(f"Done. {total_records} records from {n_sources} file(s) -> {args.db}")
        print(f"Try:  sqlite3 {args.db} \"SELECT source, n_records FROM sources ORDER BY n_records DESC LIMIT 10;\"")


if __name__ == "__main__":
    main()
