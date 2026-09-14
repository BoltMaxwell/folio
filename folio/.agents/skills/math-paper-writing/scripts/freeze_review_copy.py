#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pypdf>=6,<7"]
# ///
"""Freeze a clean PDF as a read-only numbered review copy and checksum."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path

try:
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject
except ImportError as exc:  # pragma: no cover - exercised only without deps
    raise SystemExit(
        "missing dependency; run with `uv run freeze_review_copy.py PDF`"
    ) from exc


# A popup duplicates the parent comment object; the parent remains auditable.
SAFE_ANNOTATION_SUBTYPES = {"/Link", "/Widget", "/Popup"}
PREFIX_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="clean PDF to freeze")
    parser.add_argument(
        "--directory", type=Path, help="review directory; defaults to PDF directory"
    )
    parser.add_argument("--prefix", default="main-review", help="review filename prefix")
    parser.add_argument("--number", type=int, help="explicit review number")
    parser.add_argument("--digits", type=int, default=2, help="zero-padding width")
    parser.add_argument("--dry-run", action="store_true", help="print paths without writing")
    parser.add_argument(
        "--allow-review-annotations",
        action="store_true",
        help="freeze even when comments or markup remain",
    )
    return parser.parse_args()


def next_number(directory: Path, prefix: str) -> int:
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)\.pdf$")
    numbers = []
    for path in directory.glob(f"{prefix}-*.pdf"):
        match = pattern.match(path.name)
        if match:
            numbers.append(int(match.group(1)))
    return max(numbers, default=0) + 1


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dereference(value):
    return value.get_object() if isinstance(value, IndirectObject) else value


def pdf_audit(path: Path) -> tuple[int, list[tuple[int, str]]]:
    reader = PdfReader(path)
    review_annotations: list[tuple[int, str]] = []
    for page_number, page in enumerate(reader.pages, start=1):
        annotations = dereference(page.get("/Annots") or [])
        for annotation_ref in annotations:
            annotation = dereference(annotation_ref)
            subtype = str(annotation.get("/Subtype") or "unknown")
            if subtype not in SAFE_ANNOTATION_SUBTYPES:
                review_annotations.append((page_number, subtype))
    return len(reader.pages), review_annotations


def make_temporary_copy(source: Path, directory: Path, prefix: str) -> Path:
    descriptor, temporary_name = tempfile.mkstemp(
        dir=directory, prefix=f".{prefix}-", suffix=".pdf.tmp"
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as output_stream, source.open("rb") as input_stream:
            shutil.copyfileobj(input_stream, output_stream)
            output_stream.flush()
            os.fsync(output_stream.fileno())
        shutil.copystat(source, temporary)
        temporary.chmod(0o444)
        return temporary
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def make_temporary_checksum(
    directory: Path, prefix: str, destination: Path, digest: str
) -> Path:
    descriptor, temporary_name = tempfile.mkstemp(
        dir=directory, prefix=f".{prefix}-", suffix=".sha256.tmp"
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(f"{digest}  {destination.name}\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(0o444)
        return temporary
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def main() -> int:
    args = parse_args()
    source = args.pdf.expanduser().resolve()
    if not source.is_file():
        raise SystemExit(f"PDF not found: {source}")
    if source.suffix.lower() != ".pdf":
        raise SystemExit(f"source is not a PDF: {source}")
    if not PREFIX_PATTERN.fullmatch(args.prefix) or args.prefix in {".", ".."}:
        raise SystemExit(
            "prefix must contain only letters, digits, periods, underscores, and hyphens"
        )
    if args.number is not None and args.number < 1:
        raise SystemExit("review number must be positive")
    if args.digits < 1:
        raise SystemExit("digits must be positive")

    pages, review_annotations = pdf_audit(source)
    if review_annotations and not args.allow_review_annotations:
        preview = ", ".join(
            f"page {page}: {subtype}" for page, subtype in review_annotations[:10]
        )
        more = "" if len(review_annotations) <= 10 else ", ..."
        raise SystemExit(
            "refusing to freeze a PDF with reviewer markup; "
            f"found {len(review_annotations)} annotation objects ({preview}{more})"
        )

    directory = (
        args.directory.expanduser().resolve() if args.directory else source.parent
    )
    number = args.number if args.number is not None else next_number(directory, args.prefix)
    destination = directory / f"{args.prefix}-{number:0{args.digits}d}.pdf"
    checksum = destination.with_suffix(destination.suffix + ".sha256")
    if destination == source:
        raise SystemExit("review destination must differ from the source PDF")
    if destination.exists() or checksum.exists():
        raise SystemExit(f"refusing to overwrite an existing review artifact: {destination}")

    if args.dry_run:
        print(destination)
        print(checksum)
        return 0

    directory.mkdir(parents=True, exist_ok=True)
    temporary_pdf = make_temporary_copy(source, directory, args.prefix)
    digest = sha256(temporary_pdf)
    temporary_checksum = make_temporary_checksum(
        directory, args.prefix, destination, digest
    )
    created_pdf = False
    created_checksum = False
    try:
        os.link(temporary_pdf, destination)
        created_pdf = True
        os.link(temporary_checksum, checksum)
        created_checksum = True
    except FileExistsError as exc:
        raise SystemExit(f"refusing to overwrite an existing review artifact: {exc.filename}") from exc
    except OSError as exc:
        raise SystemExit(f"failed to freeze review artifacts: {exc}") from exc
    finally:
        temporary_pdf.unlink(missing_ok=True)
        temporary_checksum.unlink(missing_ok=True)
        if created_pdf and not created_checksum:
            destination.unlink(missing_ok=True)

    print(destination)
    print(checksum)
    print(f"pages {pages}")
    print(f"sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
