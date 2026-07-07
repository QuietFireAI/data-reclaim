#!/usr/bin/env python3
"""
book_compiler v2.0 - merge many DOCX files into master "book" volume(s).

Fixes over v1:
  1. sectPr corruption: v1 appended each source document's trailing <w:sectPr>
     into the middle of the master body, producing structurally invalid documents
     (multiple mid-body section breaks). v2 deep-copies content elements and skips
     the trailing sectPr, leaving exactly one section marker (the master's).
  2. "Argument list too long": v1 relied on passing every path on the command line
     (nargs='+'). A real Takeout yields tens of thousands of DOCX files, exceeding
     the OS ARG_MAX limit. v2 accepts --input-dir (recursive) or --manifest (a file
     listing one path per line) so the file list never touches the command line.
  3. Unopenable monolith: merging everything into one file recreates the size problem.
     v2 caps each book volume at --max-elements and rolls into numbered volumes.

Local-only. Reads DOCX from disk, writes DOCX to disk.
Original concept: Jeff Phillips, 2025. v2 rewrite for correctness + scale.
"""

import argparse
import copy
import os
import re
import sys
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn

DEFAULT_MAX_ELEMENTS = 25000


def natural_key(path):
    """Sort so file2 < file10 and .part002 orders correctly."""
    name = os.path.basename(path)
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', name)]


def gather_inputs(args):
    files = []
    if args.input_dir:
        for root, _dirs, names in os.walk(args.input_dir):
            for n in names:
                if n.lower().endswith('.docx') and not n.startswith('~$'):
                    files.append(os.path.join(root, n))
    if args.manifest:
        with open(args.manifest, 'r', encoding='utf-8') as f:
            for line in f:
                p = line.strip()
                if p:
                    files.append(p)
    if args.input_files:
        files.extend(args.input_files)
    # de-dupe while preserving; then natural sort for stable book order
    seen = set()
    uniq = [f for f in files if not (f in seen or seen.add(f))]
    uniq.sort(key=natural_key)
    return uniq


def iter_body_content(sub_doc):
    """Yield deep copies of every body child EXCEPT the trailing sectPr."""
    body = sub_doc.element.body
    for child in list(body):
        if child.tag == qn('w:sectPr'):
            continue  # section properties belong to the source doc only
        yield copy.deepcopy(child)


class BookWriter:
    def __init__(self, output_path, max_elements, quiet=False):
        base, ext = os.path.splitext(output_path)
        self.base, self.ext = base, ext or ".docx"
        self.max_elements = max_elements
        self.quiet = quiet
        self.volume = 0
        self.count = 0
        self.paths = []
        self.doc = None
        self._new_volume()

    def _log(self, m):
        if not self.quiet:
            print(m)

    def _path(self):
        return f"{self.base}{self.ext}" if self.volume == 1 else f"{self.base}.part{self.volume:03d}{self.ext}"

    def _new_volume(self):
        if self.doc is not None:
            self._save()
        self.volume += 1
        self.count = 0
        self.doc = Document()
        f = self.doc.styles['Normal'].font
        f.name = 'Calibri'
        f.size = Pt(11)

    def _save(self):
        p = self._path()
        self.doc.save(p)
        self.paths.append(p)
        self._log(f"  wrote {os.path.basename(p)}")

    def roll_if_needed(self):
        if self.count >= self.max_elements:
            self._new_volume()

    def _append_block(self, el):
        # A fresh python-docx body already ends with a <w:sectPr>. Raw append()
        # would place content AFTER it (invalid). Insert before it instead so the
        # section marker stays the last child.
        body = self.doc.element.body
        sectPr = body.find(qn('w:sectPr'))
        if sectPr is not None:
            sectPr.addprevious(el)
        else:
            body.append(el)

    def add_chapter(self, title, elements):
        self.doc.add_heading(title, level=2)
        self.count += 1
        for el in elements:
            self._append_block(el)
            self.count += 1
        self.doc.add_page_break()
        self.count += 1

    def add_error(self, path, err):
        self.doc.add_paragraph(f"--- Error importing content from: {path} ---")
        self.doc.add_paragraph(f"Error details: {err}")
        self.doc.add_page_break()
        self.count += 3

    def finalize(self):
        self._save()
        return self.paths


def compile_book(output_path, input_files, max_elements=DEFAULT_MAX_ELEMENTS, quiet=False):
    if not input_files:
        raise ValueError("No input DOCX files found. Check --input-dir / --manifest / --input-files.")
    writer = BookWriter(output_path, max_elements, quiet=quiet)
    total = len(input_files)
    for i, path in enumerate(input_files, 1):
        if not os.path.exists(path):
            if not quiet:
                print(f"Warning: missing, skipping: {path}", file=sys.stderr)
            continue
        if not quiet and (i == 1 or i % 250 == 0 or i == total):
            print(f"  processing {i}/{total}")
        # chapter title from last two path parts, extension stripped
        parts = os.path.normpath(path).split(os.sep)
        title = ' / '.join(parts[-2:]).replace('.docx', '')
        try:
            elements = list(iter_body_content(Document(path)))
            writer.roll_if_needed()
            writer.add_chapter(title, elements)
        except Exception as e:
            writer.add_error(path, e)
    return writer.finalize()


def main():
    ap = argparse.ArgumentParser(description="Compile many DOCX files into master book volume(s).")
    ap.add_argument('--output', required=True, help="Path for the output book DOCX (splits into .partNNN if large).")
    ap.add_argument('--input-dir', help="Directory to scan recursively for *.docx.")
    ap.add_argument('--manifest', help="Text file with one DOCX path per line (avoids command-line length limits).")
    ap.add_argument('--input-files', nargs='+', help="Explicit list of DOCX files (small jobs only).")
    ap.add_argument('--max-elements', type=int, default=DEFAULT_MAX_ELEMENTS,
                    help=f"Max elements per book volume before splitting (default {DEFAULT_MAX_ELEMENTS}).")
    ap.add_argument('--quiet', action='store_true')
    args, _unknown = ap.parse_known_args()

    if not (args.input_dir or args.manifest or args.input_files):
        print("Error: provide --input-dir, --manifest, or --input-files.", file=sys.stderr)
        sys.exit(2)

    try:
        files = gather_inputs(args)
        paths = compile_book(args.output, files, args.max_elements, quiet=args.quiet)
    except Exception as e:
        print(f"Compilation failed: {e}", file=sys.stderr)
        sys.exit(1)

    if not args.quiet:
        print(f"Compiled {len(files)} document(s) into {len(paths)} book volume(s).")


if __name__ == "__main__":
    main()
