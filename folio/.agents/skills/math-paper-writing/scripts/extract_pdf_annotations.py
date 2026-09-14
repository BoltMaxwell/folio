#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "pdfplumber>=0.11,<0.12",
#   "pypdf>=6,<7",
# ]
# ///
"""Extract PDF annotations and the page text under markup geometry as JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

try:
    import pdfplumber
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject
except ImportError as exc:  # pragma: no cover - exercised only without deps
    raise SystemExit(
        "missing dependency; run with `uv run extract_pdf_annotations.py PDF`"
    ) from exc


MARKUP_SUBTYPES = {"/Highlight", "/Underline", "/StrikeOut", "/Squiggly"}
IGNORED_SUBTYPES = {"/Link", "/Popup", "/Widget"}


def dereference(value: Any) -> Any:
    return value.get_object() if isinstance(value, IndirectObject) else value


def object_id(value: Any) -> str | None:
    if isinstance(value, IndirectObject):
        return f"{value.idnum} {value.generation}"
    return None


def plain(value: Any) -> Any:
    value = dereference(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, list):
        return [plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in value.items()}
    return str(value)


def annotation_boxes(annotation: Any) -> list[tuple[float, float, float, float]]:
    quads = annotation.get("/QuadPoints")
    if quads:
        values = [float(value) for value in quads]
        boxes = []
        for start in range(0, len(values), 8):
            quad = values[start : start + 8]
            if len(quad) != 8:
                continue
            xs = quad[0::2]
            ys = quad[1::2]
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
        return boxes

    rect = annotation.get("/Rect")
    if rect and len(rect) == 4:
        x0, y0, x1, y1 = (float(value) for value in rect)
        return [(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))]
    return []


def intersects(word: dict[str, Any], box: tuple[float, float, float, float]) -> bool:
    tolerance = 0.75
    x0, y0, x1, y1 = box
    return not (
        float(word["x1"]) < x0 - tolerance
        or float(word["x0"]) > x1 + tolerance
        or float(word["pdf_y1"]) < y0 - tolerance
        or float(word["pdf_y0"]) > y1 + tolerance
    )


def marked_text(plumber_page: Any, boxes: list[tuple[float, float, float, float]]) -> str:
    if not boxes:
        return ""

    words = plumber_page.extract_words(
        use_text_flow=False,
        keep_blank_chars=False,
        x_tolerance=2,
        y_tolerance=2,
    )
    selected: list[dict[str, Any]] = []
    for word in words:
        converted = dict(word)
        converted["pdf_y0"] = float(plumber_page.height) - float(word["bottom"])
        converted["pdf_y1"] = float(plumber_page.height) - float(word["top"])
        if any(intersects(converted, box) for box in boxes):
            selected.append(word)

    selected.sort(key=lambda word: (round(float(word["top"]), 1), float(word["x0"])))
    lines: list[str] = []
    current: list[dict[str, Any]] = []
    current_top: float | None = None
    for word in selected:
        top = float(word["top"])
        if current_top is None or abs(top - current_top) <= 3:
            current.append(word)
            current_top = top if current_top is None else current_top
        else:
            lines.append(" ".join(item["text"] for item in current))
            current = [word]
            current_top = top
    if current:
        lines.append(" ".join(item["text"] for item in current))
    return "\n".join(lines)


def geometry_warning(page: Any) -> str | None:
    rotation = int(page.get("/Rotate") or 0) % 360
    crop_x, crop_y = (float(value) for value in page.cropbox.lower_left)
    if rotation or abs(crop_x) > 1e-9 or abs(crop_y) > 1e-9:
        return (
            "marked-text extraction skipped because the page is rotated or has "
            "a nonzero CropBox origin; inspect the rendered page"
        )
    return None


def extract(pdf_path: Path, include_all: bool = False) -> list[dict[str, Any]]:
    reader = PdfReader(pdf_path)
    records: list[dict[str, Any]] = []
    with pdfplumber.open(pdf_path) as plumber_pdf:
        for page_number, page in enumerate(reader.pages, start=1):
            page_geometry_warning = geometry_warning(page)
            annotations = dereference(page.get("/Annots") or [])
            for index, annotation_ref in enumerate(annotations, start=1):
                annotation = dereference(annotation_ref)
                subtype = str(annotation.get("/Subtype") or "")
                if not include_all and subtype in IGNORED_SUBTYPES:
                    continue
                boxes = annotation_boxes(annotation)
                include_marked_text = bool(annotation.get("/QuadPoints")) or (
                    subtype in MARKUP_SUBTYPES
                )
                records.append(
                    {
                        "page": page_number,
                        "index": index,
                        "object": object_id(annotation_ref),
                        "subtype": plain(annotation.get("/Subtype")),
                        "author": plain(annotation.get("/T")),
                        "contents": plain(annotation.get("/Contents")),
                        "subject": plain(annotation.get("/Subj")),
                        "modified": plain(annotation.get("/M")),
                        "name": plain(annotation.get("/NM")),
                        "reply_to": object_id(annotation.get("/IRT")),
                        "reply_type": plain(annotation.get("/RT")),
                        "state": plain(annotation.get("/State")),
                        "state_model": plain(annotation.get("/StateModel")),
                        "flags": plain(annotation.get("/F")),
                        "rect": plain(annotation.get("/Rect")),
                        "quad_points": plain(annotation.get("/QuadPoints")),
                        "geometry_warning": page_geometry_warning,
                        "marked_text": (
                            marked_text(plumber_pdf.pages[page_number - 1], boxes)
                            if include_marked_text and page_geometry_warning is None
                            else ""
                        ),
                    }
                )
    return records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="annotated PDF")
    parser.add_argument("-o", "--output", type=Path, help="write JSON to this file")
    parser.add_argument("--compact", action="store_true", help="emit compact JSON")
    parser.add_argument(
        "--include-all",
        action="store_true",
        help="include hyperlinks, popups, and form widgets",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    pdf = args.pdf.expanduser().resolve()
    if not pdf.is_file():
        raise SystemExit(f"PDF not found: {pdf}")
    records = extract(pdf, include_all=args.include_all)
    payload = json.dumps(
        records,
        ensure_ascii=False,
        indent=None if args.compact else 2,
    )
    if args.output:
        output = args.output.expanduser().resolve()
        if output == pdf or output.suffix.lower() == ".pdf":
            raise SystemExit("refusing to write annotation JSON to a PDF path")
        if output.exists():
            raise SystemExit(f"refusing to overwrite existing output: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as stream:
            stream.write(payload + "\n")
        print(f"wrote {len(records)} annotations to {output}", file=sys.stderr)
    else:
        print(payload)
    if not records:
        print(
            "no review annotations found; the PDF may be clean, flattened, or image-only",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
