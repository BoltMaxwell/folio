"""Import the user's chosen PDF, optionally linking objective IDs to bookmarks."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from folio_config import executable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('--links', type=Path, help='JSON mapping objective IDs to exact PDF bookmark titles')
    args = parser.parse_args()
    source = args.pdf.resolve(strict=True)
    raw = source.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    identifier = sha[:32]
    reader = PdfReader(source)
    if not reader.pages:
        raise SystemExit('The PDF is empty.')
    solutions = {}
    bookmarks = {}

    def visit(entries):
        for entry in entries:
            if isinstance(entry, list):
                visit(entry)
            else:
                bookmarks.setdefault(str(entry.title), []).append(entry)
    visit(reader.outline)
    links = json.loads(args.links.read_text()) if args.links else {}
    for number, (objective, title) in enumerate(links.items(), 1):
        matches = bookmarks.get(title, [])
        if len(matches) != 1:
            raise ValueError(f'Expected one bookmark with title {title!r}; found {len(matches)}.')
        entry = matches[0]
        index = reader.get_destination_page_number(entry)
        height = float(reader.pages[index].mediabox.height)
        y = max(0, min(height, height - float(entry.top))) if entry.top is not None else 0
        solutions[objective] = {'section': number, 'page': index + 1, 'y': y, 'title': title}

    destination = ROOT / 'public/readings' / identifier
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / 'solution-manual.pdf'
    if source != target.resolve():
        shutil.copyfile(source, target)
    if not all((destination / f'{i}.png').exists() for i in range(1, len(reader.pages) + 1)):
        subprocess.run([executable('pdftoppm'), '-scale-to', '2400', '-png', str(target),
                        str(destination / 'render')], check=True)
        for i, page in enumerate(sorted(destination.glob('render-*.png')), 1):
            page.replace(destination / f'{i}.png')
    manifest = {'id': identifier, 'revision': sha, 'seconds': 0,
                'builtAt': datetime.now(timezone.utc).isoformat(),
                'pages': [{'width': float(p.mediabox.width), 'height': float(p.mediabox.height)} for p in reader.pages],
                'pageBaseUrl': f'/readings/{identifier}',
                'pdfUrl': f'/readings/{identifier}/solution-manual.pdf',
                'title': 'Solution manual', 'objectives': solutions}
    (ROOT / 'lib/solution-manual.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'Imported {len(reader.pages)} pages and {len(solutions)} objective links. Reload Folio.')


if __name__ == '__main__':
    main()
