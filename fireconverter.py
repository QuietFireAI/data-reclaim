#!/usr/bin/env python3
"""
FireConverter v2.0 - JSON -> readable DOCX, built to survive real Google Takeout files.

Local-only. No cloud. No telemetry. Reads a file from disk, writes file(s) to disk.

Why v2 exists:
  v1.4 emitted one paragraph per data point into a single document. On a real
  Location History.json (1-2 million points) that means ~7M+ paragraphs in one
  DOCX -- a file Word cannot open -- and python-docx slows down super-linearly
  as the document grows, turning a single file into an hours-long job.

  v2 caps each output document at --max-elements and auto-splits into numbered
  volumes (name.docx, name.part002.docx, ...). Because each volume is a fresh,
  small document, it both stays openable AND stays in python-docx's fast regime.

Original concept & v1.x: Jeff Phillips, 2025. v2 rewrite for scale.
"""

import argparse
import json
import os
import sys
from docx import Document
from docx.shared import Pt

DEFAULT_MAX_ELEMENTS = 40000   # paragraphs per volume; keeps files openable & fast
INDENT_STEP_PT = 18


class VolumeWriter:
    """Writes content into DOCX volumes, rolling to a new file at the element cap."""

    def __init__(self, output_path, max_elements, quiet=False):
        base, ext = os.path.splitext(output_path)
        self.base = base
        self.ext = ext or ".docx"
        self.max_elements = max_elements
        self.quiet = quiet
        self.volume = 0
        self.count = 0
        self.paths = []
        self.doc = None
        self._new_volume()

    def _log(self, msg):
        if not self.quiet:
            print(msg)

    def _volume_path(self):
        if self.volume == 1:
            return f"{self.base}{self.ext}"
        return f"{self.base}.part{self.volume:03d}{self.ext}"

    def _new_volume(self):
        if self.doc is not None:
            self._save_current()
        self.volume += 1
        self.count = 0
        self.doc = Document()
        style = self.doc.styles['Normal'].font
        style.name = 'Courier New'
        style.size = Pt(10)
        title = 'JSON Data Export'
        if self.volume > 1:
            title += f' (part {self.volume})'
        self.doc.add_heading(title, level=1)

    def _save_current(self):
        path = self._volume_path()
        self.doc.save(path)
        self.paths.append(path)
        self._log(f"  wrote {os.path.basename(path)} ({self.count} elements)")

    def _roll_if_needed(self):
        # Roll only at a safe boundary (caller decides when to call this).
        if self.count >= self.max_elements:
            self._new_volume()

    def add_paragraph(self, text='', style=None, indent_level=0):
        p = self.doc.add_paragraph(text, style=style) if style else self.doc.add_paragraph(text)
        if indent_level > 0:
            p.paragraph_format.left_indent = Pt(INDENT_STEP_PT * indent_level)
        self.count += 1
        return p

    def add_kv(self, key, value_str, indent_level=0):
        p = self.doc.add_paragraph()
        if indent_level > 0:
            p.paragraph_format.left_indent = Pt(INDENT_STEP_PT * indent_level)
        run = p.add_run(f"{key}: ")
        run.bold = True
        p.add_run(value_str)
        self.count += 1
        return p

    def add_bold_line(self, text, indent_level=0):
        p = self.doc.add_paragraph()
        if indent_level > 0:
            p.paragraph_format.left_indent = Pt(INDENT_STEP_PT * indent_level)
        run = p.add_run(text)
        run.bold = True
        self.count += 1
        return p

    def finalize(self):
        self._save_current()
        return self.paths


def read_json_file(json_path):
    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        raise FileNotFoundError(f"The file was not found at path: {json_path}")
    except json.JSONDecodeError as e:
        raise ValueError(f"Failed to decode JSON in {json_path}: {e}")


def _fmt(value):
    return str(value) if value is not None else 'null'


def write_document(data, output_path, max_elements=DEFAULT_MAX_ELEMENTS, quiet=False):
    writer = VolumeWriter(output_path, max_elements, quiet=quiet)

    def add_content(item, level=0):
        if isinstance(item, dict):
            for key, value in item.items():
                if isinstance(value, (dict, list)):
                    writer.add_bold_line(f"{key}:", level)
                    add_content(value, level + 1)
                else:
                    writer.add_kv(key, _fmt(value), level)
        elif isinstance(item, list):
            for entry in item:
                # Roll to a new volume only between top-level-ish records,
                # never mid-record, so no record is split across files.
                if level <= 1:
                    writer._roll_if_needed()
                if isinstance(entry, (dict, list)):
                    add_content(entry, level)
                else:
                    writer.add_paragraph(_fmt(entry), style='List Bullet', indent_level=level)
        else:
            writer.add_paragraph(_fmt(item))

    add_content(data)
    return writer.finalize()


def main():
    parser = argparse.ArgumentParser(description="Convert a JSON file to readable DOCX (auto-splits large files into volumes).")
    parser.add_argument('--input', dest='input_json', required=True, help="Path to the input JSON file.")
    parser.add_argument('--output', dest='output_docx', required=True, help="Path for the output DOCX file.")
    parser.add_argument('--max-elements', type=int, default=DEFAULT_MAX_ELEMENTS,
                        help=f"Max paragraphs per volume before splitting (default {DEFAULT_MAX_ELEMENTS}).")
    parser.add_argument('--quiet', action='store_true', help="Suppress per-file progress output.")
    args, _unknown = parser.parse_known_args()

    if not os.path.isfile(args.input_json):
        print(f"Error: Input file '{args.input_json}' does not exist or is not a file.", file=sys.stderr)
        sys.exit(1)

    try:
        data = read_json_file(args.input_json)
        paths = write_document(data, args.output_docx, args.max_elements, quiet=args.quiet)
    except Exception as error:
        print(f"Conversion failed: {error}", file=sys.stderr)
        sys.exit(1)

    if not args.quiet:
        if len(paths) == 1:
            print(f"Successfully created DOCX: {paths[0]}")
        else:
            print(f"Successfully created {len(paths)} volumes for {os.path.basename(args.input_json)}")


if __name__ == "__main__":
    main()
