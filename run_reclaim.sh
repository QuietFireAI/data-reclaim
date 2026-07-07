#!/usr/bin/env bash
#
# run_reclaim.sh - end-to-end local pipeline for a Google Takeout archive.
#
#   1. Find every *.json under the Takeout tree
#   2. Convert each to a readable DOCX next to its source (auto-splits large files)
#   3. Write a manifest of all produced DOCX files
#   4. Compile the manifest into master book volume(s)
#
# Everything runs locally. No data leaves the machine.
#
# Usage:
#   ./run_reclaim.sh /path/to/Google-Takeout-Master/Takeout /path/to/output/book.docx
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TAKEOUT_DIR="${1:?Usage: run_reclaim.sh <takeout-dir> <output_book.docx>}"
BOOK_OUT="${2:?Usage: run_reclaim.sh <takeout-dir> <output_book.docx>}"
MANIFEST="$(dirname "$BOOK_OUT")/docx_manifest.txt"

echo "[1/4] Scanning for JSON files under: $TAKEOUT_DIR"
mapfile -t JSON_FILES < <(find "$TAKEOUT_DIR" -type f -name '*.json' | sort)
echo "      found ${#JSON_FILES[@]} JSON file(s)"

echo "[2/4] Converting JSON -> DOCX (this is the long step)"
converted=0; failed=0
for jf in "${JSON_FILES[@]}"; do
    out="${jf%.json}.docx"
    if python3 "$SCRIPT_DIR/fireconverter.py" --input "$jf" --output "$out" --quiet; then
        converted=$((converted+1))
    else
        echo "      WARN: conversion failed: $jf" >&2
        failed=$((failed+1))
    fi
done
echo "      converted=$converted failed=$failed"

echo "[3/4] Building DOCX manifest: $MANIFEST"
# Include split volumes (name.docx and name.partNNN.docx). Exclude the book itself.
find "$TAKEOUT_DIR" -type f -name '*.docx' | sort > "$MANIFEST"
echo "      $(wc -l < "$MANIFEST") DOCX file(s) listed"

echo "[4/4] Compiling master book: $BOOK_OUT"
python3 "$SCRIPT_DIR/book_compiler.py" --manifest "$MANIFEST" --output "$BOOK_OUT"

echo "Done."
