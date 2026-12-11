"""Local-only LaTeX editing, immutable builds, and genuine SyncTeX navigation."""

import argparse
import difflib
import hashlib
import io
import json
import math
import mimetypes
import os
import re
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from pypdf import PdfReader
from objectives_store import Objectives
from assistant_store import Assistant
from refine_store import Refiner
from line_edits import LineEdits
from deck import frame_table
from folio_config import ROOT, WORKSPACE, DEFAULT_EDITABLE, INITIAL_FILE, FRONTEND_PORT, API_PORT, executable

RUNTIME = ROOT / '.folio' / hashlib.sha256(str(WORKSPACE).encode()).hexdigest()[:16]
ORIGINS = {f'http://127.0.0.1:{FRONTEND_PORT}', f'http://localhost:{FRONTEND_PORT}'}


def digest(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.saving-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


SOURCE_SUFFIXES = {'.tex', '.bib'}
NOTES_FILE = 'notes.md'  # Speaker notes: editable in a deck project only, never a compile source.
NOTES_LABEL = 'Speaker notes'
NOTES_TEMPLATE = '''Speaker notes for this deck. Text above the first heading is ignored, except
a line such as "time: 20", which sets a 20-minute limit for the pace clock.

Each "## " heading names a slide: its title, or the label in
\\begin{frame}[label=...]. The text under it shows while that slide is up.

## Title of a slide
What to say on this slide.
'''
REFERENCE = re.compile(r'\\(input|include|bibliography|addbibresource)\s*\{([^{}]*)\}')
HEADINGS = [re.compile(r'\\' + level + r'\*?\s*(?:\[[^\]]*\])?\s*\{') for level in ('(?:chapter|section)', 'subsection')]
MAIN_FILE = 'main.tex'
PRIMING_HINT = ('A package this deck uses is not in the offline TeX cache, or its name is misspelt. To fetch it, compile once '
                'online: run `tectonic --untrusted main.tex` in a copy of the deck\'s manuscript folder. '
                'scripts/prime_tex_cache.py restores only the starter\'s packages.\n')
# Tectonic 0.17 under --only-cached reports a package missing from its cache exactly like LaTeX reports any missing file.
MISSING_PACKAGE = re.compile(r"File `([^`']+\.(?:sty|cls|clo|def|fd|cfg|ldf))' not found")
PAGE_WIDTHS = {320, 1600, 2400}


def strip_comments(text):
    """Drop everything after an unescaped % on each line."""
    lines = []
    for line in text.splitlines():
        cut, index = len(line), 0
        while index < len(line):
            if line[index] == '\\':
                index += 2
                continue
            if line[index] == '%':
                cut = index
                break
            index += 1
        lines.append(line[:cut])
    return '\n'.join(lines)


def source_problem(project, name, kind='paper'):
    """Why `name` may not be an editable source of `project`, or None."""
    path = Path(name)
    notes = kind == 'deck' and name == NOTES_FILE
    if not name or path.is_absolute() or '..' in path.parts or (path.suffix not in SOURCE_SUFFIXES and not notes):
        return 'must be a relative .tex or .bib path inside the project'
    full = Path(project) / name
    if not full.resolve().is_relative_to(Path(project).resolve()) or any(
            p.is_symlink() for p in [full, *full.parents] if p.is_relative_to(project)):
        return 'is outside this isolated project or crosses a symlink'
    return None


def discover_sources(project, main=MAIN_FILE):
    """Walk \\input/\\include from the main file in document order, then append bibliographies.

    Returns (candidates, warnings). Candidates pass the path rules but may not exist yet.
    """
    project = Path(project)
    tex, bibs, warnings, seen = [], [], [], set()

    def visit(name):
        if name in seen:
            return
        seen.add(name)
        tex.append(name)
        path = project / name
        if not path.is_file():
            return
        for command, argument in REFERENCE.findall(strip_comments(path.read_text(errors='replace'))):
            bibliography = command in {'bibliography', 'addbibresource'}
            for target in (argument.split(',') if command == 'bibliography' else [argument]):
                target = target.strip()
                if not target:
                    continue
                if not Path(target).suffix:
                    target += '.bib' if bibliography else '.tex'
                problem = source_problem(project, target)
                if problem:
                    warnings.append(f'{name}: skipped \\{command}{{{target}}}; it {problem}.')
                elif bibliography:
                    if target not in bibs:
                        bibs.append(target)
                elif target.endswith('.tex'):
                    visit(target)
                else:
                    warnings.append(f'{name}: skipped \\{command}{{{target}}}; only .tex files are followed.')

    visit(main)
    return tex + [b for b in bibs if b not in seen], warnings


def plain_title(markup, limit=40):
    """Strip TeX markup from a heading and shorten it for the file menu."""
    text = re.sub(r'\\[a-zA-Z@]+\*?\s*(\[[^\]]*\])?', ' ', markup)
    text = re.sub(r'\\.', lambda m: m[0][1:], text)
    text = re.sub(r'[{}$^_]', '', text).replace('~', ' ')
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def source_label(name, text):
    """Menu label: Main, Bibliography, or the first chapter/section (else subsection) title."""
    if name == MAIN_FILE:
        return 'Main'
    if name.endswith('.bib'):
        return 'Bibliography'
    text = strip_comments(text)
    if match := next(filter(None, (h.search(text) for h in HEADINGS)), None):
        depth, index = 1, match.end()
        while index < len(text) and depth:
            depth += {'{': 1, '}': -1}.get(text[index], 0)
            index += 1
        if title := plain_title(text[match.end():index - 1]):
            return title
    return name


def project_revision(sources):
    return digest(json.dumps({key: digest(value) for key, value in sorted(sources.items())}, sort_keys=True))


def mapped_line(before, after, line):
    """Keep SyncTeX useful when edits shifted lines since the last build."""
    old, new = before.splitlines(), after.splitlines()
    index = max(0, min(len(old) - 1, line - 1))
    for tag, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if a <= index < b:
            target = c + index - a if tag == 'equal' else c + min(index - a, max(0, d - c - 1))
            return min(max(1, len(new)), target + 1), tag == 'equal'
    return min(max(1, len(new)), line), False


class Workspace:
    def __init__(self, root=WORKSPACE, runtime=RUNTIME, overrides=None):
        self.root, self.runtime = Path(root).resolve(), Path(runtime).resolve()
        self.project = self.root / 'manuscript'
        self.history = self.root / 'history'
        self.history.mkdir(parents=True, exist_ok=True)
        self.cache = self.runtime / 'latex-cache'
        self.cache.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.latest_file = self.cache / 'latest.json'
        self.latest = json.loads(self.latest_file.read_text()) if self.latest_file.exists() else None
        self.building = False
        self.last_error = ''
        self.last_log = ''
        self.started_at = None
        self.render_locks = {}
        self.render_limit = threading.Semaphore(3)
        self.overrides = overrides or {}
        self.kind = 'paper'
        self.files, self.labels, self.warnings = (MAIN_FILE,), {}, []
        self.discover()
        try:
            self.revision = project_revision(self.sources())
        except OSError:
            self.revision = ''  # Reported when the paper is opened, not as a server crash.
        self.objectives = Objectives(self.root, lambda: self.files)
        self.versions = None

    def discover(self):
        """Recompute the editable files from the main file plus any per-paper override."""
        override = dict(self.overrides)
        local = self.project / '.folio.json'
        warnings = []
        if local.is_file() and not local.is_symlink():
            try:
                override = {**json.loads(local.read_text()), **override}
            except ValueError as error:
                warnings.append(f'.folio.json ignored: {error}')
        candidates, found = discover_sources(self.project)
        warnings += found
        if len(candidates) == 1 and self.kind != 'deck':
            candidates = list(DEFAULT_EDITABLE)  # The main file inputs nothing.
        extras = override.get('extra_files', [])
        candidates += [name for name in (extras if isinstance(extras, list) else []) if name not in candidates]
        files = []
        for name in candidates:
            if name == NOTES_FILE:
                continue  # Added last for a deck; never a compile source or a paper file.
            problem = source_problem(self.project, name, self.kind) if isinstance(name, str) else 'is not a path'
            if problem:
                warnings.append(f'Skipped {name}; it {problem}.')
            elif not (self.project / name).is_file():
                if name != MAIN_FILE:
                    warnings.append(f'Skipped {name}; the file does not exist.')
            else:
                files.append(name)
        if MAIN_FILE not in files:
            files.insert(0, MAIN_FILE)  # Missing main is a per-request error, not a startup crash.
        if self.kind == 'deck':
            files.append(NOTES_FILE)  # Listed even before it exists; the first save creates it.
        names = override.get('labels', {}) if isinstance(override.get('labels'), dict) else {}
        labels = {}
        for name in files:
            if name == NOTES_FILE:
                labels[name] = NOTES_LABEL
                continue
            try:
                text = (self.project / name).read_text(errors='replace')
            except OSError:
                text = ''
            labels[name] = str(names.get(name) or source_label(name, text))
        bibs = [name for name in files if name.endswith('.bib') and name not in names]
        if len(bibs) > 1:
            for name in bibs:
                labels[name] = 'Bibliography: ' + Path(name).stem
        with self.lock:
            self.files, self.labels, self.warnings = tuple(files), labels, warnings
        return self.files

    def path(self, name):
        if name not in self.files:
            raise ValueError('This file is not an editable manuscript source.')
        if source_problem(self.project, name, self.kind):
            raise ValueError('Source path is outside this isolated project.')
        return self.project / name

    def sources(self):
        return {name: self.path(name).read_text() for name in self.files if name != NOTES_FILE}

    def file(self, name):
        with self.lock:
            path = self.path(name)
            if name == NOTES_FILE and not path.exists():
                # `missing` tells the notes view the deck has no notes, so the template's example heading is not
                # reported as matching no slide.
                return {'path': name, 'content': NOTES_TEMPLATE, 'version': digest(NOTES_TEMPLATE), 'missing': True}
            text = path.read_text()
            return {'path': name, 'content': text, 'version': digest(text)}

    def save(self, name, content, version, message='Edit manuscript'):
        if not isinstance(content, str) or len(content) > 1_000_000:
            raise ValueError('Source text is too large or invalid.')
        with self.lock:
            old = self.file(name)
            if old['version'] != version:
                raise ValueError('Another window changed this file. Your text was not overwritten. Recover or reload before saving.')
            if old['content'] != content:
                if self.versions:
                    self.versions.snapshot('Before ' + message)
                identifier = uuid.uuid4().hex
                atomic(self.history / (identifier + '.json'), json.dumps({**old, 'id': identifier, 'savedAt': now()}))
                atomic(self.path(name), content)
                if self.versions:
                    try:
                        self.versions.snapshot(message)
                    except Exception:
                        atomic(self.path(name), old['content'])
                        raise
                if name == MAIN_FILE:
                    self.discover()
                self.revision = project_revision(self.sources())
            return {**self.file(name), 'projectRevision': self.revision, 'files': self.file_list()}

    def file_list(self):
        return [{'path': name, 'label': self.labels.get(name, name)} for name in self.files]

    def status(self):
        with self.lock:
            notes = ''.join(f'Folio: {warning}\n' for warning in self.warnings)
            return {'building': self.building, 'startedAt': self.started_at, 'error': self.last_error,
                    'log': notes + self.last_log[-16000:], 'latest': self.latest,
                    'projectRevision': self.revision,
                    'files': self.file_list(),
                    'path': str(self.project),
                    'initialFile': INITIAL_FILE if INITIAL_FILE in self.files else MAIN_FILE}

    def compile(self):
        with self.lock:
            if self.building:
                return self.status()
            self.discover()  # Pick up \input edits made outside the editor.
            sources = self.sources()
            self.revision = project_revision(sources)
            self.building, self.last_error, self.started_at = True, '', now()
            threading.Thread(target=self._compile, args=(sources, self.revision), daemon=True).start()
            return self.status()

    def _build(self, sources, revision, *, draft=False, grid=False):
        """Copy the project, overlay `sources`, run Tectonic and write the build's metadata; raises on failure."""
        identifier = uuid.uuid4().hex
        build = self.cache / 'builds' / identifier
        source = build / 'source'
        output = build / 'output'
        started = time.perf_counter()
        try:
            if any(p.is_symlink() for p in self.project.rglob('*')):
                raise ValueError('Project symlinks are not supported. Copy assets into the project.')
            shutil.copytree(self.project, source, ignore=shutil.ignore_patterns('._*', '.DS_Store', '.git', '__pycache__'))
            output.mkdir()
            for name, text in sources.items():
                atomic(source / name, text)
            if grid:
                (source / 'folio-grid.on').write_text('')
            elif self.kind == 'deck':
                (source / 'folio-grid.on').unlink(missing_ok=True)  # Only a draft that asks draws the grid.
            command = [executable('tectonic'), '--only-cached', '--untrusted', '--synctex',
                       '--keep-logs', '--keep-intermediates', '--reruns', '2', '--outdir', str(output), 'main.tex']
            result = subprocess.run(command, cwd=source, capture_output=True, text=True, timeout=180)
            log = result.stdout + '\n' + result.stderr
            atomic(build / 'compiler.log', log)
            if result.returncode or not (output / 'main.pdf').exists():
                if self.kind == 'deck' and any(not (source / name).exists() for name in MISSING_PACKAGE.findall(log)):
                    raise RuntimeError(PRIMING_HINT + log[-(14000 - len(PRIMING_HINT)):])
                raise RuntimeError(log[-14000:] or 'Compilation failed. The last successful PDF is retained.')
            if not (output / 'main.synctex.gz').exists():
                raise RuntimeError('The PDF compiled but SyncTeX mapping is missing. The last mapped PDF is retained.')
            pdf = PdfReader(output / 'main.pdf')
            metadata = {'id': identifier, 'builtAt': now(), 'revision': revision,
                        'seconds': round(time.perf_counter() - started, 1),
                        'pages': [{'width': float(page.mediabox.width), 'height': float(page.mediabox.height)} for page in pdf.pages],
                        'pdfHash': digest((output / 'main.pdf').read_bytes())}
            if self.kind == 'deck':
                read = lambda name: (output / name).read_text(errors='replace') if (output / name).is_file() else ''
                metadata.update(frame_table(read('main.nav'), read('main.log'), sources, list(sources), len(pdf.pages)))
            if draft:
                metadata['draft'] = True
            atomic(build / 'metadata.json', json.dumps(metadata))
            return metadata, log
        except BaseException:
            if draft:
                shutil.rmtree(build, ignore_errors=True)  # A failed draft has no metadata, so pruning could never find it.
            raise

    def _compile(self, sources, revision):
        try:
            metadata, log = self._build(sources, revision)
            atomic(self.latest_file, json.dumps(metadata))
            with self.lock:
                self.latest, self.last_error, self.last_log = metadata, '', log
            threading.Thread(target=self.prewarm, args=(metadata['id'], len(metadata['pages'])), daemon=True).start()
        except Exception as error:
            with self.lock:
                self.last_error = str(error)[-14000:]
                self.last_log = self.last_error
        finally:
            with self.lock:
                self.building = False

    def draft(self, files, grid=False):
        """Build `files` overlaid on the saved sources; never writes the project, latest or the building flag."""
        if self.kind != 'deck':
            raise ValueError('Drafts are for deck projects.')
        if not isinstance(files, dict) or not isinstance(grid, bool):
            raise ValueError('Invalid draft.')
        for name, text in files.items():
            if name == NOTES_FILE:
                raise ValueError('notes.md is not a compile source.')
            self.path(name)
            if not isinstance(text, str) or len(text) > 1_000_000:
                raise ValueError('Source text is too large or invalid.')
        with self.lock:
            sources = {**self.sources(), **files}
        try:
            metadata, log = self._build(sources, project_revision(sources), draft=True, grid=grid)
        except Exception as error:
            return {'error': str(error), 'log': str(error)}
        drafts = []
        for path in (self.cache / 'builds').glob('*/metadata.json'):
            try:
                built = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            if built.get('draft') is True:
                drafts.append((built.get('builtAt', ''), path.parent))
        for _, build in sorted(drafts, reverse=True)[5:]:
            shutil.rmtree(build, ignore_errors=True)
        return {'build': metadata, 'log': log[-16000:]}

    def build(self, identifier):
        if not re.fullmatch(r'[a-f0-9]{32}', identifier):
            raise ValueError('Invalid build.')
        build = self.cache / 'builds' / identifier
        if not (build / 'metadata.json').exists():
            raise ValueError('This build is not available.')
        return build

    def page(self, identifier, number, width=2400):
        if width not in PAGE_WIDTHS:
            raise ValueError('Invalid width.')
        build = self.build(identifier)
        metadata = json.loads((build / 'metadata.json').read_text())
        if not 1 <= number <= len(metadata['pages']):
            raise ValueError('Invalid PDF page.')
        suffix = '' if width == 2400 else f'-w{width}'
        output = build / f'page-{number}{suffix}.png'
        if output.exists():
            return output
        with self.lock:
            lock = self.render_locks.setdefault((identifier, number, width), threading.Lock())
        with lock:
            if not output.exists():
                prefix = build / f'rendering-{number}{suffix}'
                with self.render_limit:
                    subprocess.run([executable('pdftoppm'), '-f', str(number), '-l', str(number),
                                    '-singlefile', '-scale-to', str(width), '-png', str(build / 'output/main.pdf'), str(prefix)],
                                   capture_output=True, check=True, timeout=60)
                os.replace(prefix.with_suffix('.png'), output)
        return output

    def prewarm(self, identifier, count):
        for page in range(1, count + 1):
            try:
                self.page(identifier, page)
            except (OSError, subprocess.SubprocessError, ValueError):
                pass

    def synctex(self, args, build):
        environment = {key: value for key, value in os.environ.items() if key not in {'SYNCTEX_EDITOR', 'SYNCTEX_VIEWER'}}
        result = subprocess.run([executable('synctex'), *args], cwd=build / 'source',
                                capture_output=True, text=True, timeout=10, env=environment)
        records, current = [], {}
        for line in result.stdout.splitlines():
            key, separator, value = line.partition(':')
            if not separator:
                continue
            if key in current and key in {'Input', 'Output'}:
                records.append(current)
                current = {}
            current[key] = value
        if current:
            records.append(current)
        return records

    def inverse(self, identifier, page, x, y):
        build = self.build(identifier)
        metadata = json.loads((build / 'metadata.json').read_text())
        if not 1 <= page <= len(metadata['pages']) or not all(math.isfinite(a) and 0 <= a <= 1 for a in (x, y)):
            raise ValueError('Invalid PDF location.')
        dimensions = metadata['pages'][page - 1]
        query = f"{page}:{x * dimensions['width']}:{y * dimensions['height']}:{build / 'output/main.pdf'}"
        for record in self.synctex(['edit', '-o', query], build):
            input_path = Path(record.get('Input', ''))
            if not input_path.is_absolute():
                input_path = build / 'source' / input_path
            if not input_path.resolve().is_relative_to((build / 'source').resolve()):
                continue
            name = input_path.resolve().relative_to((build / 'source').resolve()).as_posix()
            if name in self.files and 'Line' in record:
                before = (build / 'source' / name).read_text()
                after = self.file(name)['content']
                line, exact = mapped_line(before, after, max(1, int(record['Line'])))
                return {'path': name, 'line': line, 'compiledLine': int(record['Line']),
                        'exact': exact, 'stale': digest(before) != digest(after)}
        raise ValueError('No editable source at that location. Try clicking the paragraph or caption, not a page margin or the interior of a figure.')

    def forward(self, identifier, name, line):
        self.path(name)
        build = self.build(identifier)
        current = self.file(name)['content']
        compiled = (build / 'source' / name).read_text()
        mapped, exact = mapped_line(current, compiled, line)
        query = f'{mapped}:1:{build / "source" / name}'
        for record in self.synctex(['view', '-i', query, '-o', str(build / 'output/main.pdf')], build):
            if 'Page' in record:
                return {'page': int(record['Page']), 'x': float(record.get('x', record.get('h', 0))),
                        'y': float(record.get('y', record.get('v', 0))), 'exact': exact,
                        'stale': digest(current) != digest(compiled)}
        raise ValueError('This line has no printed content. Select a paragraph, equation, or caption and try again.')

    def export(self):
        buffer = io.BytesIO()
        with self.lock, zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in self.project.rglob('*'):
                if path.is_file() and not path.is_symlink() and not path.name.startswith(('._', '.')):
                    archive.write(path, path.relative_to(self.project).as_posix())
        return buffer.getvalue()


class LocalHTTPServer(ThreadingHTTPServer):
    def server_bind(self):
        # Avoid reverse DNS delays on a loopback-only editing server.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = 'localhost', self.server_address[1]


def pdf_filename(name):
    """A paper's name as a filename that is safe inside a Content-Disposition header."""
    return (re.sub(r'[^A-Za-z0-9._-]+', '-', str(name)).strip('-.') or 'manuscript') + '.pdf'


def handler(workspace):
    assistant = Assistant(workspace)
    refiner = Refiner(workspace, assistant)
    line_edits = LineEdits(workspace, assistant)
    from connector_store import Connector
    connector = Connector(workspace, assistant)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send(self, raw, mime='application/json', status=200, cache=False, download=None):
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'private, max-age=31536000, immutable' if cache else 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if download:
                self.send_header('Content-Disposition', f'attachment; filename="{download}"')
            self.end_headers()
            self.wfile.write(raw)

        def json(self, value, status=200):
            self.send(json.dumps(value).encode(), status=status)

        def do_GET(self):
            parsed = urlparse(self.path)
            path, query = parsed.path, parse_qs(parsed.query)
            try:
                if path == '/latex-api/status':
                    self.json({**workspace.status(), 'projectId': getattr(workspace, 'project_id', ''),
                               'projectName': getattr(workspace, 'project_name', 'Manuscript')})
                elif path == '/latex-api/history':
                    workspace.path(query['path'][0])
                    self.json(workspace.versions.history(query['path'][0]) if workspace.versions else [])
                elif path == '/latex-api/assistant/account':
                    self.json(assistant.account())
                elif path == '/latex-api/assistant/jobs':
                    self.json(assistant.jobs())
                elif path == '/latex-api/refine/latest':
                    self.json(refiner.latest())
                elif path == '/latex-api/line-edits':
                    self.json(line_edits.session(query['path'][0]))
                elif path == '/latex-api/assistant/transcript':
                    self.send(assistant.transcript(query['conversation'][0]), 'text/markdown; charset=utf-8')
                elif path == '/latex-api/connector/status':
                    self.json(connector.status())
                elif path == '/latex-api/figures':
                    self.json(assistant.figures())
                elif path == '/latex-api/figure':
                    figure = assistant.asset(query['path'][0])
                    self.send(figure.read_bytes(), mimetypes.guess_type(str(figure))[0] or 'application/octet-stream')
                elif path == '/latex-api/objectives':
                    self.json(workspace.objectives.read())
                elif path == '/latex-api/objectives/handoff':
                    self.json(workspace.objectives.handoff())
                elif path == '/latex-api/file':
                    self.json(workspace.file(query['path'][0]))
                elif path == '/latex-api/inverse':
                    self.json(workspace.inverse(query['build'][0], int(query['page'][0]), float(query['x'][0]), float(query['y'][0])))
                elif path == '/latex-api/forward':
                    self.json(workspace.forward(query['build'][0], query['path'][0], int(query['line'][0])))
                elif path == '/latex-api/export':
                    self.send(workspace.export(), 'application/zip', download='manuscript-latex-editing-copy.zip')
                elif match := re.fullmatch(r'/latex-api/build/([a-f0-9]{32})/page/(\d+)\.png', path):
                    width = int(query['w'][0]) if 'w' in query else 2400
                    self.send(workspace.page(match[1], int(match[2]), width).read_bytes(), 'image/png', cache=True)
                elif match := re.fullmatch(r'/latex-api/build/([a-f0-9]{32})/manuscript\.pdf', path):
                    self.send((workspace.build(match[1]) / 'output/main.pdf').read_bytes(), 'application/pdf', cache=True,
                              download=pdf_filename(getattr(workspace, 'project_name', 'manuscript')) if 'download' in query else None)
                else:
                    self.json({'error': 'Not found.'}, 404)
            except (ValueError, KeyError, IndexError) as error:
                self.json({'error': str(error)}, 400)
            except (OSError, subprocess.SubprocessError) as error:
                self.json({'error': 'The local project is unavailable. Your unsaved browser text is retained. ' + str(error)}, 503)

        def do_POST(self):
            origin = self.headers.get('Origin')
            if self.headers.get('X-Folio-Write') != '1' or (origin and origin not in ORIGINS):
                self.json({'error': 'This is a local-only editor.'}, 403)
                return
            try:
                length = int(self.headers.get('Content-Length', 0))
                maximum = 21_000_000 if self.path == '/latex-api/figures/upload' else 2_000_000
                if not 0 < length <= maximum:
                    raise ValueError('Invalid request size.')
                body = json.loads(self.rfile.read(length))
                if self.path == '/latex-api/file':
                    self.json(workspace.save(body['path'], body['content'], body['version']))
                elif self.path == '/latex-api/history/restore':
                    workspace.path(body['path'])
                    if not workspace.versions:
                        raise ValueError('No Git history for this paper.')
                    self.json(workspace.save(body['path'], workspace.versions.content(body['commit'], body['path']),
                                             body['version'], message='Restore ' + body['path'] + ' from ' + body['commit'][:12]))
                elif self.path == '/latex-api/assistant/start':
                    self.json(assistant.start(body))
                elif self.path == '/latex-api/assistant/cancel':
                    self.json(assistant.cancel(body['id']))
                elif self.path == '/latex-api/refine/start':
                    self.json(refiner.start(body))
                elif self.path == '/latex-api/refine/cancel':
                    self.json(refiner.cancel())
                elif self.path.startswith('/latex-api/line-edits/') and \
                        (action := self.path.rsplit('/', 1)[1]) in ('start', 'cancel', 'decide', 'submit', 'discard'):
                    self.json(getattr(line_edits, action)(body))
                elif self.path == '/latex-api/connector/configure':
                    self.json(connector.configure(body['enabled']))
                elif self.path == '/latex-api/connector/editor':
                    self.json(connector.publish_editor(body))
                elif self.path == '/latex-api/connector/invoke':
                    self.json(connector.invoke(body['name'], body.get('arguments', {})))
                elif self.path == '/latex-api/connector/dismiss':
                    self.json(connector.dismiss(body['id']))
                elif self.path == '/latex-api/connector/accept':
                    self.json(connector.accept(body['id']))
                elif self.path == '/latex-api/figures/upload':
                    self.json(assistant.upload(body))
                elif self.path == '/latex-api/figures/format':
                    self.json(assistant.format_figure(body))
                elif self.path == '/latex-api/references/doi':
                    self.json(assistant.doi(body))
                elif self.path == '/latex-api/compile':
                    self.json(workspace.compile())
                elif self.path == '/latex-api/draft':
                    try:
                        drafted = workspace.draft(body['files'], body.get('grid', False))
                    except (ValueError, KeyError, TypeError) as error:
                        self.json({'error': str(error)}, 400)  # Bad draft input; compile failures come back as 200.
                    else:
                        self.json(drafted)
                elif self.path == '/latex-api/objectives/update':
                    self.json(workspace.objectives.update(body['id'], body['version'], body['patch']))
                elif self.path == '/latex-api/objectives/create':
                    self.json(workspace.objectives.create(body))
                else:
                    self.json({'error': 'Not found.'}, 404)
            except (ValueError, KeyError, TypeError) as error:
                self.json({'error': str(error)}, 409)
            except OSError as error:
                self.json({'error': 'Could not save to the working directory. ' + str(error)}, 503)
    return Handler


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=API_PORT)
    args = parser.parse_args()
    workspace = Workspace()
    from paper_projects import Projects, project_handler
    projects = Projects(workspace)
    server = LocalHTTPServer(('127.0.0.1', args.port), project_handler(projects))
    if not workspace.latest:
        workspace.compile()
    print(f'LaTeX project API: http://127.0.0.1:{args.port}', flush=True)
    print(f'Editing only: {workspace.project}', flush=True)
    server.serve_forever()
