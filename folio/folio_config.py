"""Portable paths; settings belong to this copy, not another Folio instance."""
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / 'folio.json').read_text())
WORKSPACE = (ROOT / CONFIG.get('workspace', 'workspace')).resolve()
# Fallback only: each paper's list is derived from its main file (latex_server.discover_sources).
DEFAULT_EDITABLE = tuple(CONFIG['editable'])
INITIAL_FILE = CONFIG.get('initial_file', DEFAULT_EDITABLE[0])
FRONTEND_PORT = int(os.environ.get('FOLIO_FRONTEND_PORT', '4338'))
API_PORT = int(os.environ.get('FOLIO_API_PORT', '4339'))
if INITIAL_FILE not in DEFAULT_EDITABLE or 'main.tex' not in DEFAULT_EDITABLE:
    raise ValueError('editable must include main.tex and initial_file.')
for name in DEFAULT_EDITABLE:
    path = Path(name)
    if path.is_absolute() or '..' in path.parts or path.suffix not in {'.tex', '.bib'}:
        raise ValueError(f'Invalid editable source: {name}')


def executable(name):
    override = os.environ.get('FOLIO_' + name.upper())
    if override:
        return override
    local_paths = ROOT / '.folio' / 'tool_paths.json'
    if local_paths.exists():
        configured = json.loads(local_paths.read_text()).get(name)
        if configured:
            return configured
    if name == 'synctex' and (ROOT / 'vendor/synctex/synctex').is_file():
        return str(ROOT / 'vendor/synctex/synctex')
    return shutil.which(name) or name
