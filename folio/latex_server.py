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
from folio_config import ROOT, WORKSPACE, EDITABLE, INITIAL_FILE, FRONTEND_PORT, API_PORT, executable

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
    def __init__(self, root=WORKSPACE, runtime=RUNTIME):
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
        self.revision = project_revision(self.sources())
        self.objectives = Objectives(self.root, EDITABLE)
        self.versions = None

    def path(self, name):
        if name not in EDITABLE:
            raise ValueError('This file is not an editable manuscript source.')
        path = self.project / name
        if not path.resolve().is_relative_to(self.project.resolve()) or any(p.is_symlink() for p in [path, *path.parents] if p.is_relative_to(self.project)):
            raise ValueError('Source path is outside this isolated project.')
        return path

    def sources(self):
        return {name: self.path(name).read_text() for name in EDITABLE}

    def file(self, name):
        with self.lock:
            text = self.path(name).read_text()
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
                self.revision = project_revision(self.sources())
            return {**self.file(name), 'projectRevision': self.revision}

    def status(self):
        with self.lock:
            return {'building': self.building, 'startedAt': self.started_at, 'error': self.last_error,
                    'log': self.last_log[-16000:], 'latest': self.latest,
                    'projectRevision': self.revision, 'files': list(EDITABLE),
                    'path': str(self.project), 'initialFile': INITIAL_FILE}

    def compile(self):
        with self.lock:
            if self.building:
                return self.status()
            sources = self.sources()
            self.revision = project_revision(sources)
            self.building, self.last_error, self.started_at = True, '', now()
            threading.Thread(target=self._compile, args=(sources, self.revision), daemon=True).start()
            return self.status()

    def _compile(self, sources, revision):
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
            command = [executable('tectonic'), '--only-cached', '--untrusted', '--synctex',
                       '--keep-logs', '--keep-intermediates', '--reruns', '2', '--outdir', str(output), 'main.tex']
            result = subprocess.run(command, cwd=source, capture_output=True, text=True, timeout=180)
            log = result.stdout + '\n' + result.stderr
            atomic(build / 'compiler.log', log)
            if result.returncode or not (output / 'main.pdf').exists():
                raise RuntimeError(log[-14000:] or 'Compilation failed. The last successful PDF is retained.')
            if not (output / 'main.synctex.gz').exists():
                raise RuntimeError('The PDF compiled but SyncTeX mapping is missing. The last mapped PDF is retained.')
            pdf = PdfReader(output / 'main.pdf')
            metadata = {'id': identifier, 'builtAt': now(), 'revision': revision,
                        'seconds': round(time.perf_counter() - started, 1),
                        'pages': [{'width': float(page.mediabox.width), 'height': float(page.mediabox.height)} for page in pdf.pages],
                        'pdfHash': digest((output / 'main.pdf').read_bytes())}
            atomic(build / 'metadata.json', json.dumps(metadata))
            atomic(self.latest_file, json.dumps(metadata))
            with self.lock:
                self.latest, self.last_error, self.last_log = metadata, '', log
            threading.Thread(target=self.prewarm, args=(identifier, len(pdf.pages)), daemon=True).start()
        except Exception as error:
            with self.lock:
                self.last_error = str(error)[-14000:]
                self.last_log = self.last_error
        finally:
            with self.lock:
                self.building = False

    def build(self, identifier):
        if not re.fullmatch(r'[a-f0-9]{32}', identifier):
            raise ValueError('Invalid build.')
        build = self.cache / 'builds' / identifier
        if not (build / 'metadata.json').exists():
            raise ValueError('This build is not available.')
        return build

    def page(self, identifier, number):
        build = self.build(identifier)
        metadata = json.loads((build / 'metadata.json').read_text())
        if not 1 <= number <= len(metadata['pages']):
            raise ValueError('Invalid PDF page.')
        output = build / f'page-{number}.png'
        if output.exists():
            return output
        with self.lock:
            lock = self.render_locks.setdefault((identifier, number), threading.Lock())
        with lock:
            if not output.exists():
                prefix = build / f'rendering-{number}'
                with self.render_limit:
                    subprocess.run([executable('pdftoppm'), '-f', str(number), '-l', str(number),
                                    '-singlefile', '-scale-to', '2400', '-png', str(build / 'output/main.pdf'), str(prefix)],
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
            if name in EDITABLE and 'Line' in record:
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


def handler(workspace):
    assistant = Assistant(workspace)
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
                    self.send(workspace.page(match[1], int(match[2])).read_bytes(), 'image/png', cache=True)
                elif match := re.fullmatch(r'/latex-api/build/([a-f0-9]{32})/manuscript\.pdf', path):
                    self.send((workspace.build(match[1]) / 'output/main.pdf').read_bytes(), 'application/pdf', cache=True)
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
