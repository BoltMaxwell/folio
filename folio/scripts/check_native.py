"""Exercise real TeX, rendering, and SyncTeX on a temporary generic document."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from latex_server import Workspace
from folio_config import DEFAULT_EDITABLE as EDITABLE

with tempfile.TemporaryDirectory(prefix='folio-check-') as directory:
    root = Path(directory)
    project = root / 'manuscript'
    project.mkdir()
    for name in EDITABLE:
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('')
    (project / 'main.tex').write_text(
        '\\documentclass{article}\n\\begin{document}\n\\input{manuscript}\n\\end{document}\n')
    (project / 'manuscript.tex').write_text(
        '\\section{Navigation}\nA neutral paragraph for source and PDF navigation.\n')
    workspace = Workspace(root, root / 'runtime')
    before = workspace.sources()
    with patch.object(workspace, 'prewarm'):
        workspace._compile(before, workspace.revision)
    assert not workspace.last_error, workspace.last_error
    build = workspace.latest
    point = workspace.forward(build['id'], 'manuscript.tex', 2)
    dimensions = build['pages'][point['page'] - 1]
    inverse = workspace.inverse(build['id'], point['page'],
                                point['x'] / dimensions['width'], point['y'] / dimensions['height'])
    assert inverse['path'] == 'manuscript.tex', inverse
    assert workspace.page(build['id'], 1).read_bytes().startswith(b'\x89PNG')
    assert workspace.sources() == before
    print(json.dumps({'compile': 'pass', 'render': 'pass', 'forward_synctex': point,
                      'inverse_synctex': inverse, 'source_unchanged': True}, indent=2))

with tempfile.TemporaryDirectory(prefix='folio-starter-check-') as directory:
    root = Path(directory)
    shutil.copytree(ROOT / 'starter/manuscript', root / 'manuscript')
    workspace = Workspace(root, root / 'runtime')
    before = workspace.sources()
    with patch.object(workspace, 'prewarm'):
        workspace._compile(before, workspace.revision)
    assert not workspace.last_error, workspace.last_error
    assert workspace.latest['pages']
    assert workspace.sources() == before
    print('PASS: packaged starter compiles from cached resources without modifying source.')
