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

STARTERS = {'paper': ROOT / 'starter' / 'manuscript', 'deck': ROOT / 'starter' / 'deck'}
DECK_TEMPLATES = ROOT / 'starter' / 'decks'


def deck_templates():
    """The plain starter first, then each folder of starter/decks holding template.json and main.tex."""
    found = [{'id': 'plain', 'name': 'Plain'}]
    if DECK_TEMPLATES.is_dir():
        for folder in sorted(DECK_TEMPLATES.iterdir()):
            described = folder / 'template.json'
            if (re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}', folder.name) and folder.name != 'plain' and not folder.is_symlink()
                    and described.is_file() and (folder / 'main.tex').is_file()):
                found.append({'id': folder.name, 'name': str(json.loads(described.read_text())['name'])[:80]})
    return found
DECK_AGENTS = (
    'This is a slide deck compiled from Beamer (main.tex, foliodeck.sty). Do not read or edit other projects.\n'
    'Draft loop: read the file and its version, edit a scratch copy, run ' + str(ROOT / 'scripts' / 'deck_draft.py') + ' on it\n'
    '(add --grid when judging position), look at the PNGs, and repeat until nothing is clipped,\n'
    'overlapping or flagged. Then save once through POST /file with the version and trigger one compile;\n'
    'a deck compiling after an agent save is expected.\n'
    'Reveals: use \\pause, [<+->], \\onslide and \\uncover, which keep the hidden content\'s space; not \\only.\n'
    'Placement: \\place{x}{y}[width]{content}, x and y as fractions of the slide width and height from the top left.\n'
    'A \\place written after a \\pause needs its own overlay, such as \\place<3->, or it shows on the earlier steps.\n')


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
        return [{'id': p['id'], 'name': p['name'], **({'kind': 'deck'} if p.get('kind') == 'deck' else {})} for p in self.items]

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
                if item.get('kind') == 'deck':
                    ws.kind = 'deck'
                    ws.discover()
                ws.versions = PaperVersions(ws.project)
                self.instances[identifier] = ws
                self.handlers[identifier] = handler(ws)
            return self.instances[identifier]

    def create(self, name, kind='paper', template=None):
        if kind not in STARTERS:
            raise ValueError('Unknown project kind.')
        if template not in (None, 'plain') and (kind != 'deck' or template not in [t['id'] for t in deck_templates()]):
            raise ValueError('Unknown deck template.')
        starter = STARTERS[kind] if template in (None, 'plain') else DECK_TEMPLATES / template
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError('Use a paper name of 1 to 80 characters.')
        with self.lock:
            identifier = uuid.uuid4().hex[:16]
            root = self.papers / identifier
            # Use the neutral starter, never another author's working manuscript.
            shutil.copytree(starter, root / 'manuscript', ignore=shutil.ignore_patterns('template.json'))
            for filename in discover_sources(root / 'manuscript')[0]:
                target = root / 'manuscript' / filename
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.touch()
            if kind == 'deck':
                agents = '# Deck workspace\n\nThis deck is ' + name.strip() + ' (project ID ' + identifier + ').\n' + DECK_AGENTS
            else:
                agents = ('# Paper workspace\n\nThis paper is ' + name.strip() + ' (project ID ' + identifier + ').\n'
                          'Do not read or edit other papers. Preserve scientific meaning and do not invent evidence.\n'
                          'For writing, read ' + str(ROOT / '.agents/skills/math-paper-writing/SKILL.md') + '.\n'
                          'Folio review sessions are read-only; return proposals, never edit files directly.\n')
            atomic(root / 'AGENTS.md', agents)
            deck = {'kind': 'deck'} if kind == 'deck' else {}
            self.items.append({'id': identifier, 'name': name.strip(), 'root': str(root), **deck})
            self.persist()
            ws = self.get(identifier)
            ws.compile()
            return {'id': identifier, 'name': name.strip(), **deck}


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
                    self.json(projects.create((body := json.loads(self.rfile.read(length)))['name'], body.get('kind', 'paper'), body.get('template')))
                return
            if parsed.path == '/latex-api/deck-templates' and method == 'GET':
                self.json({'templates': deck_templates()})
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
