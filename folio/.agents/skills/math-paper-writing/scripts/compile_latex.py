#!/usr/bin/env python3
"""Compile one LaTeX entry point with latexmk and audit its final log."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from pathlib import Path


WARNING_PREFIX = re.compile(
    r"^(?:LaTeX(?: Font)?|Package .+?|Class .+?|pdfTeX)\s+[Ww]arning\b"
)
FILE_LINE_ERROR = re.compile(
    r"^.+\.tex:\d+:\s+(?:.*\bError\b|Undefined control sequence|Emergency stop)"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path, help="LaTeX entry point, such as paper/main.tex")
    parser.add_argument("--strict", action="store_true", help="fail when diagnostics remain")
    parser.add_argument("--clean-first", action="store_true", help="run latexmk -C before compiling")
    return parser.parse_args()


def pdf_pages(pdf: Path) -> int | None:
    if not pdf.is_file() or shutil.which("pdfinfo") is None:
        return None
    result = subprocess.run(
        ["pdfinfo", str(pdf)],
        check=False,
        capture_output=True,
        text=True,
    )
    match = re.search(r"^Pages:\s+(\d+)\s*$", result.stdout, re.MULTILINE)
    return int(match.group(1)) if match else None


def audit_log(log_text: str) -> dict[str, list[str]]:
    diagnostics: dict[str, list[str]] = {
        "errors": [],
        "warnings": [],
        "undefined references or citations": [],
        "duplicate labels": [],
        "overfull boxes": [],
        "underfull boxes": [],
    }
    for raw_line in log_text.splitlines():
        line = raw_line.strip()
        lower = line.lower()
        if line.startswith("!") or FILE_LINE_ERROR.match(line):
            diagnostics["errors"].append(line)
        if WARNING_PREFIX.match(line):
            diagnostics["warnings"].append(line)
        if "undefined reference" in lower or (
            "citation" in lower and "undefined" in lower
        ):
            diagnostics["undefined references or citations"].append(line)
        if "multiply defined" in lower:
            diagnostics["duplicate labels"].append(line)
        if line.startswith("Overfull \\hbox") or line.startswith("Overfull \\vbox"):
            diagnostics["overfull boxes"].append(line)
        if line.startswith("Underfull \\hbox") or line.startswith("Underfull \\vbox"):
            diagnostics["underfull boxes"].append(line)

    return {
        label: list(dict.fromkeys(messages))
        for label, messages in diagnostics.items()
        if messages
    }


def print_diagnostics(diagnostics: dict[str, list[str]]) -> None:
    for label, messages in diagnostics.items():
        print(f"\n{label} ({len(messages)}):")
        for message in messages:
            print(f"  {message}")


def main() -> int:
    args = parse_args()
    entry = args.entry.expanduser().resolve()
    if not entry.is_file():
        raise SystemExit(f"LaTeX entry point not found: {entry}")
    if shutil.which("latexmk") is None:
        raise SystemExit("latexmk is required but was not found on PATH")

    if args.clean_first:
        clean = subprocess.run(["latexmk", "-C", entry.name], cwd=entry.parent)
        if clean.returncode:
            return clean.returncode

    command = [
        "latexmk",
        "-pdf",
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-file-line-error",
        "-quiet",
        entry.name,
    ]
    result = subprocess.run(command, cwd=entry.parent)

    log = entry.with_suffix(".log")
    log_text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    diagnostics = audit_log(log_text)
    print_diagnostics(diagnostics)

    pdf = entry.with_suffix(".pdf")
    if result.returncode:
        print(f"compilation failed with exit code {result.returncode}")
        return result.returncode
    if not pdf.is_file():
        print(f"compilation reported success but the expected PDF is missing: {pdf}")
        return 3

    pages = pdf_pages(pdf)
    summary = f"compiled {pdf}"
    if pages is not None:
        summary += f" ({pages} pages)"
    print(summary)
    if not diagnostics:
        print("log audit: clean")
    return 2 if args.strict and diagnostics else 0


if __name__ == "__main__":
    raise SystemExit(main())
