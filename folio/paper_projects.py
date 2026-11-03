"""Per-request project routing; switching one browser never switches another."""
import hashlib
import json
import re
import shutil
import threading
import uuid
from urllib.parse import urlparse

from folio_config import ROOT, CONFIG
from latex_server import Workspace, handler, atomic, discover_sources, ORIGINS
from paper_versions import PaperVersions


class Projects:
    def __init__(self, initial, registry=None, papers=None):
        self.lock = threading.RLock()
        self.registry = registry or ROOT / '.folio' / 'projects.json'
        self.papers = papers or (ROOT / CONFIG.get('papers_directory', '../../Papers')).resolve()
        self.papers.mkdir(parents=True, exist_ok=True)
        initial_project = CONFIG.get('initial_project', {
            'id': 'coupled-piv', 'name': 'Coupled PIV', 'journal': 'Experiments in Fluids'})
        if not re.fullmatch(r'[a-z0-9-]+', initial_project['id']):
            raise ValueError('Invalid initial project ID.')
        self.items = json.loads(self.registry.read_text()) if self.registry.exists() else [
            {**initial_project, 'root': str(initial.root)}]
        self.instances = {}
        self.handlers = {}
        self.initial = initial
        self.persist()
        self.get(self.items[0]['id'])

    def persist(self):
        atomic(self.registry, json.dumps(self.items, indent=2))

    def listing(self):
        return [{'id': p['id'], 'name': p['name']} for p in self.items]

    def get(self, identifier):
        with self.lock:
            item = next((p for p in self.items if p['id'] == identifier), None)
            if not item:
                raise ValueError('Unknown paper project.')
            if identifier not in self.instances:
                from pathlib import Path
                root = Path(item['root'])
                ws = self.initial if root == self.initial.root else Workspace(
                    root, self.initial.runtime.parent / ('paper-' + hashlib.sha256(str(root).encode()).hexdigest()[:16]),
                    overrides=item.get('folio'))
                if ws is self.initial and item.get('folio'):
                    ws.overrides = item['folio']
                    ws.discover()
                ws.project_id, ws.project_name, ws.auto_apply = identifier, item['name'], True
                ws.journal = item.get('journal', 'Experiments in Fluids' if identifier == 'coupled-piv' else 'Not specified')
                ws.versions = PaperVersions(ws.project)
                self.instances[identifier] = ws
                self.handlers[identifier] = handler(ws)
            return self.instances[identifier]

    def create(self, name):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError('Use a paper name of 1 to 80 characters.')
        with self.lock:
            identifier = uuid.uuid4().hex[:16]
            root = self.papers / identifier
            # Use the neutral starter, never another author's working manuscript.
            shutil.copytree(ROOT / 'starter' / 'manuscript', root / 'manuscript')
            for filename in discover_sources(root / 'manuscript')[0]:
                target = root / 'manuscript' / filename
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.touch()
            atomic(root / 'AGENTS.md',
                   '# Paper workspace\n\nThis paper is ' + name.strip() + ' (project ID ' + identifier + ').\n'
                   'Do not read or edit other papers. Preserve scientific meaning and do not invent evidence.\n'
                   'For writing, read ' + str(ROOT / '.agents/skills/math-paper-writing/SKILL.md') + '.\n'
                   'Folio review sessions are read-only; return proposals, never edit files directly.\n')
            self.items.append({'id': identifier, 'name': name.strip(), 'root': str(root)})
            self.persist()
            ws = self.get(identifier)
            ws.compile()
            return {'id': identifier, 'name': name.strip()}


def project_handler(projects):
    base = projects.handlers[projects.items[0]['id']]

    class Router(base):
        def route(self, method):
            parsed = urlparse(self.path)
            if parsed.path == '/latex-api/projects':
                if method == 'GET':
                    self.json({'projects': projects.listing(), 'defaultId': projects.items[0]['id']})
                else:
                    if self.headers.get('X-Folio-Write') != '1' or (self.headers.get('Origin') and self.headers['Origin'] not in ORIGINS):
                        self.json({'error': 'Local requests only.'}, 403)
                        return
                    length = int(self.headers.get('Content-Length', 0))
                    if not 0 < length <= 2048:
                        raise ValueError('Invalid request size.')
                    self.json(projects.create(json.loads(self.rfile.read(length))['name']))
                return
            identifier = projects.items[0]['id']
            if match := re.match(r'^/latex-api/p/([a-z0-9-]+)/(.+)$', self.path):
                identifier = match[1]
                self.path = '/latex-api/' + match[2]
            projects.get(identifier)
            getattr(projects.handlers[identifier], 'do_' + method)(self)

        def dispatch(self, method):
            try:
                self.route(method)
            except (ValueError, KeyError, TypeError) as error:
                self.json({'error': str(error)}, 400)
            except OSError as error:
                self.json({'error': 'Project unavailable: ' + str(error)}, 503)

        def do_GET(self):
            self.dispatch('GET')

        def do_POST(self):
            self.dispatch('POST')

    return Router
