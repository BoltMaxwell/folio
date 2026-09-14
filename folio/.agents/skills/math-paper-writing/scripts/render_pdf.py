#!/usr/bin/env python3
"""Render selected PDF pages to deterministically named PNG files with Poppler."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def page_count(pdf: Path) -> int:
    if shutil.which("pdfinfo") is None:
        raise SystemExit("pdfinfo is required but was not found on PATH")
    try:
        result = subprocess.run(
            ["pdfinfo", str(pdf)],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip() or exc.stdout.strip() or "unknown pdfinfo error"
        raise SystemExit(f"could not inspect {pdf}: {detail}") from exc
    match = re.search(r"^Pages:\s+(\d+)\s*$", result.stdout, re.MULTILINE)
    if not match:
        raise SystemExit(f"could not determine page count for {pdf}")
    return int(match.group(1))


def parse_pages(spec: str, total: int) -> list[int]:
    if spec.strip().lower() == "all":
        return list(range(1, total + 1))

    pages: set[int] = set()
    for part in spec.split(","):
        token = part.strip()
        if not token:
            continue
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", token)
        if not match:
            raise ValueError(f"invalid page token: {token!r}")
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < 1 or start > end or end > total:
            raise ValueError(f"page selection {token!r} is outside 1-{total}")
        pages.update(range(start, end + 1))
    if not pages:
        raise ValueError("page selection is empty")
    return sorted(pages)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="PDF to render")
    parser.add_argument("--pages", default="all", help="page list such as 1-3,8 or all")
    parser.add_argument("--output-dir", type=Path, help="PNG output directory")
    parser.add_argument("--dpi", type=int, default=150, help="rendering resolution")
    parser.add_argument(
        "--replace",
        action="store_true",
        help="replace all existing page-*.png files after a successful render",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    pdf = args.pdf.expanduser().resolve()
    if not pdf.is_file():
        raise SystemExit(f"PDF not found: {pdf}")
    if shutil.which("pdftoppm") is None:
        raise SystemExit("pdftoppm is required but was not found on PATH")
    if args.dpi < 36:
        raise SystemExit("DPI must be at least 36")

    total = page_count(pdf)
    try:
        pages = parse_pages(args.pages, total)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    output_dir = (
        args.output_dir.expanduser().resolve()
        if args.output_dir
        else pdf.with_name(f"{pdf.stem}-rendered")
    )
    existing = sorted(output_dir.glob("page-*.png")) if output_dir.is_dir() else []
    if existing and not args.replace:
        raise SystemExit(
            f"{output_dir} already contains rendered pages; use --replace or a new directory"
        )

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    width = max(3, len(str(total)))
    rendered: list[tuple[Path, Path]] = []
    with tempfile.TemporaryDirectory(
        prefix=".render-pdf-", dir=output_dir.parent
    ) as temporary:
        temporary_dir = Path(temporary)
        for page in pages:
            filename = f"page-{page:0{width}d}.png"
            temporary_stem = temporary_dir / Path(filename).stem
            try:
                subprocess.run(
                    [
                        "pdftoppm",
                        "-f",
                        str(page),
                        "-l",
                        str(page),
                        "-singlefile",
                        "-png",
                        "-r",
                        str(args.dpi),
                        str(pdf),
                        str(temporary_stem),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            except subprocess.CalledProcessError as exc:
                detail = exc.stderr.strip() or exc.stdout.strip() or "unknown pdftoppm error"
                raise SystemExit(f"failed to render page {page}: {detail}") from exc
            rendered.append((temporary_dir / filename, output_dir / filename))

        output_dir.mkdir(parents=True, exist_ok=True)
        if args.replace:
            for old_page in existing:
                old_page.unlink()
        for temporary_path, final_path in rendered:
            os.replace(temporary_path, final_path)
            print(final_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
