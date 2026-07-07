# Data Reclaim — Install & Usage Guide

Data Reclaim reclaims a Google Takeout export and makes it usable **entirely on your
own machine** — no cloud, no telemetry, no third-party AI. There are two paths, for two
different goals:

| Goal | Tool | Output |
|------|------|--------|
| **Read** your data (browse it like a document) | `fireconverter.py` + `book_compiler.py` | DOCX files / a merged "book" |
| **Use / query** your data (ask questions, count, filter, feed an AI) | `reclaim_indexer.py` | SQLite database + JSONL |

If you only remember one thing: for the huge files (Location History, My Activity), use the
**query path**. A million rows in Word is unreadable; a million rows in SQLite answers a
question in milliseconds.

---

## Quick Start (5 minutes)

```bash
# 1. Get the code
git clone https://github.com/QuietFireAI/data-reclaim.git
cd data-reclaim

# 2. (Optional) install the DOCX reader dependency
pip install -r requirements.txt

# 3. Point it at your unzipped Takeout and build a queryable database
python3 reclaim_indexer.py --input-dir /path/to/Takeout --db reclaim.db

# 4. Ask a question — get cited, verbatim passages back
python3 reclaim_answer.py ask --db reclaim.db "what did I search about python?" --limit 10
```

No Takeout yet? Google it out at https://takeout.google.com , download the ZIPs, and unzip
them all into ONE folder (see "Get your data ready" below).

---

## 1. Requirements

- **Python 3.8+**
- For the read path only: `python-docx` (`pip install -r requirements.txt`)
- The query path (`reclaim_indexer.py`) has **no dependencies** — pure standard library.
- Optional, for convenient querying from the terminal: the `sqlite3` CLI (preinstalled on
  most Linux/macOS; on a Synology/QNAP NAS it's usually available or installable).

Check Python:
```bash
python3 --version
```

---

## 2. Install

```bash
git clone https://github.com/QuietFireAI/data-reclaim.git
cd fireconverter
pip install -r requirements.txt        # only needed for the DOCX (read) path
```

On a NAS, enable SSH, then run the same commands over SSH. If `pip` needs elevation, use
`pip3 install --user python-docx`.

---

## 3. Get your data ready (Takeout unpacking)

Google delivers large accounts as many numbered ZIPs (`takeout-…-001.zip` … `-574.zip`).
They are **parts of one archive**, not separate backups. Unzip them **all into one folder**
so the original structure is rebuilt:

```bash
mkdir -p /path/to/Google-Takeout-Master
find /path/to/zips -name '*.zip' -exec unzip -o {} -d /path/to/Google-Takeout-Master \;
```

You now have `/path/to/Google-Takeout-Master/Takeout/…` with one subfolder per Google
product. That `Takeout` folder is the input for everything below.

---

## 4. Query path (recommended) — `reclaim_indexer.py`

Ingest the whole tree into a local, queryable database:

```bash
python3 reclaim_indexer.py --input-dir /path/to/Google-Takeout-Master/Takeout --db reclaim.db
```

This is fast (tens of thousands of records per second) and handles files of any size. It
produces:

- **`reclaim.db`** — a SQLite database. One row per record in a `records` table, plus a
  `sources` table summarizing each file.
- **`<name>.jsonl`** next to each source JSON — one record per line, ready to stream to an AI
  model (local or otherwise) without uploading the whole archive.

Skip the JSONL files with `--no-jsonl` if you only want the database.

### Ask questions with SQL

The `records.record` column holds each record as JSON; use SQLite's built-in `json_extract`:

```bash
# How much did Google actually log? (your "how much data" point, quantified)
sqlite3 reclaim.db "SELECT data_type, SUM(n_records) FROM sources GROUP BY data_type ORDER BY 2 DESC;"

# Everything you watched on YouTube
sqlite3 reclaim.db "SELECT json_extract(record,'\$.title')
                    FROM records WHERE source LIKE '%watch-history%' LIMIT 50;"

# Every search you made
sqlite3 reclaim.db "SELECT json_extract(record,'\$.title'), json_extract(record,'\$.time')
                    FROM records WHERE data_type='My Activity' LIMIT 50;"

# Total number of location pings collected on you
sqlite3 reclaim.db "SELECT COUNT(*) FROM records WHERE data_type='Location History';"
```

### Feed it to an AI (locally, selectively)

Instead of shipping your whole archive to a cloud model (the expensive, privacy-destroying
approach), query for the slice you care about and hand *only that* to a model:

```bash
sqlite3 reclaim.db "SELECT record FROM records WHERE source LIKE '%watch-history%';" > watch.jsonl
# then feed watch.jsonl to a local model (e.g. via Ollama) or a targeted API call
```

---

## 5. Read path — `fireconverter.py` + `book_compiler.py`

Use this when you want human-readable Word documents (best for small/medium files).

### Convert one JSON file
```bash
python3 fireconverter.py --input data.json --output data.docx
```
Large files auto-split into `data.docx`, `data.part002.docx`, … Tune the split with
`--max-elements` (default 40000; lower = more, smaller, faster-to-open files).

### Merge many DOCX into a book
Do **not** pass thousands of paths on the command line (OS `ARG_MAX` limit). Use a directory
or a manifest:
```bash
python3 book_compiler.py --input-dir /path/to/Takeout --output book.docx
# or
find /path/to/Takeout -name '*.docx' | sort > manifest.txt
python3 book_compiler.py --manifest manifest.txt --output book.docx
```

### One-command Takeout → book
```bash
./run_reclaim.sh /path/to/Google-Takeout-Master/Takeout /path/to/output/book.docx
```

**Caveat (honest):** on giant single-array files this produces many DOCX volumes and a book
nobody will read end-to-end. For those, use the query path instead.

---

## 6. n8n automation

A corrected n8n blueprint (uses a manifest to avoid the `ARG_MAX` failure) is in
[`n8n/workflow_notes.md`](n8n/workflow_notes.md). To automate the query path instead, replace
the convert/compile nodes with a single Execute Command node running `reclaim_indexer.py`.

---

## 7. Exit codes (for scripting)

- `0` success
- `1` runtime error (bad input file, JSON decode failure, etc.)
- `2` bad invocation (missing required arguments)

---

## 8. Troubleshooting

- **`ModuleNotFoundError: docx`** → `pip install python-docx` (read path only).
- **`Argument list too long`** when compiling → you passed paths on the command line; use
  `--input-dir` or `--manifest`.
- **A DOCX won't open / is huge** → it was a giant file; re-run with a lower `--max-elements`,
  or switch to the query path.
- **`sqlite3: command not found`** → the database still works from Python
  (`import sqlite3`); the CLI is just a convenience.

---

## 9. Cited answers (anti-hallucination) — `reclaim_answer.py`

When you want an *answer* grounded in the record, not just a list, use this. It retrieves
the top matching records and returns each as a verbatim quoted passage tagged with a
stable `[id]`, source file, and type — and refuses when nothing matches instead of
guessing.

```bash
python3 reclaim_answer.py ask  --db reclaim.db "searches about anxiety" --limit 10
python3 reclaim_answer.py ask  --db reclaim.db "youtube python" --json     # for an AI agent
python3 reclaim_answer.py cite --db reclaim.db --id 12345                   # re-verify one record
```

Contract for any answer built on the output: cite every claim with its `[id]`, quote the
passage, and if the passages don't contain the answer, say so — no outside knowledge. The
`--json` output embeds this instruction; `cite --id` lets you (or a reviewer) re-check any
passage against the factual record. It auto-builds the search index on first use.


---

## Support

- Help / questions / bugs: **support@quietfireAI.com** or open a GitHub issue.
- Like it? Support development: **https://buymeacoffee.com/jeffphillips** ☕
