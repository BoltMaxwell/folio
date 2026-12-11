"""Export allowlisted app source and neutral starter, never a live workspace."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = '''THIRD_PARTY.md .gitignore
.oxfmtrc.json .oxlintrc.json components.json package.json package-lock.json
tsconfig.json next-env.d.ts next.config.ts vite.config.ts requirements.txt
requirements-connector.txt folio_config.py latex_server.py objectives_store.py launch_latex_studio.py
assistant_store.py refine_store.py line_edits.py connector_store.py folio_mcp.py paper_projects.py paper_versions.py deck.py
test_latex_server.py test_objectives.py test_objectives_http.py
test_assistant.py test_connector.py test_paper_projects.py test_package.py test_refine.py test_line_edits.py
test_deck.py test_deck_builds.py test_deck_projects.py test_deck_starter.py test_deck_draft_script.py
lib/utils.ts lib/manual-navigation.ts lib/paper-project.ts lib/refine.ts lib/refine.test.ts lib/deck.ts lib/deck.test.ts public/favicon.svg
lib/notes.ts lib/notes.test.ts lib/present.ts lib/present.test.ts lib/line-edits.ts lib/line-edits.test.ts
scripts/build_synctex.py scripts/prime_tex_cache.py scripts/prepare_solution_manual.py
scripts/check_native.py scripts/package_clean.py scripts/connect_chatgpt.py scripts/deck_draft.py
scripts/setup.py scripts/check_portable.mjs scripts/check_present.mjs'''.split()
DOCS = ('README.md', 'AGENTS.md', 'PERSONAL_CONNECTIONS.md', 'CHATGPT_CONNECTOR.md', 'VERIFICATION.md')
EDITABLE = ['main.tex', 'manuscript.tex', 'materials_and_methods.tex',
            'results_body.tex', 'references.bib', 'methods_references.bib']


def build_payload(root=ROOT):
    selected = [root / p for p in FILES]
    selected += [root / name for name in ('Open Folio.command', 'Connect ChatGPT.command', 'Setup Folio.command')]
    selected += [root / 'docs/share' / name for name in DOCS]
    for folder in ['app', 'components', 'hooks', '.agents/skills/math-paper-writing']:
        if not (root / folder).is_dir():
            raise FileNotFoundError(f'Required source directory: {folder}')
        selected += [p for p in (root / folder).rglob('*')
                     if p.is_file() and p.suffix in {'.ts', '.tsx', '.css', '.md', '.py', '.yaml'}
                     and '__pycache__' not in p.parts]
    for pattern in ['*.c', '*.h', 'LICENSE', 'synctex_parser_version.txt']:
        selected += list((root / 'vendor/synctex').glob(pattern))
    payload = {}
    for path in sorted(set(selected)):
        if any(p.is_symlink() for p in [path, *path.parents] if p.is_relative_to(root)):
            raise ValueError(f'Refusing source symlink: {path.relative_to(root)}')
        payload[path.relative_to(root).as_posix()] = path.read_bytes()
    for name in DOCS:
        payload[name] = payload['docs/share/' + name]
    for name in EDITABLE:
        source = root / 'starter/manuscript' / name
        if any(p.is_symlink() for p in [source, *source.parents] if p.is_relative_to(root)):
            raise ValueError('Refusing starter symlink.')
        raw = source.read_bytes()
        payload['starter/manuscript/' + name] = raw
        payload['workspace/manuscript/' + name] = raw
    for source in sorted((root / 'starter/deck').rglob('*')):
        if any(p.is_symlink() for p in [source, *source.parents] if p.is_relative_to(root)):
            raise ValueError('Refusing starter symlink.')
        if source.is_file():
            payload[source.relative_to(root).as_posix()] = source.read_bytes()
    # Per-paper override: keeps both bibliographies editable before main.tex cites them.
    override = (root / 'starter/manuscript/.folio.json').read_bytes()
    payload['starter/manuscript/.folio.json'] = override
    payload['workspace/manuscript/.folio.json'] = override
    payload['folio.json'] = (json.dumps({'workspace': 'workspace', 'papers_directory': 'papers',
                                       'initial_project': {'id': 'my-paper', 'name': 'My Paper', 'journal': 'Not specified'},
                                       'initial_file': 'main.tex',
                                       'editable': EDITABLE}, indent=2) + '\n').encode()
    payload['.gitignore'] += b'\n# Private user data in a personal installation\nworkspace/\npapers/\n'
    payload['objectives_seed.json'] = b'[]\n'
    payload['lib/solution-manual.json'] = (json.dumps({
        'id': 'no-reference-document', 'revision': 'empty', 'builtAt': '', 'seconds': 0,
        'pages': [], 'pdfUrl': '', 'pageBaseUrl': '', 'title': 'Solution manual', 'objectives': {},
    }, indent=2) + '\n').encode()
    validate_payload(payload)
    return payload


def validate_payload(payload):
    # Review prose manually too; no automatic scan can identify all private content.
    private = re.compile(rb'/Users/|/Volumes/|/scratch/|-----BEGIN .*PRIVATE KEY-----|'
                         rb'\b(?:sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|tunnel_[a-z0-9]{20,})', re.I)
    for name, raw in payload.items():
        parts = Path(name).parts
        if Path(name).is_absolute() or '..' in parts or any(part in {'.git', '.folio', '.venv', 'node_modules', 'reviews', 'conversations'} for part in parts):
            raise ValueError(f'Forbidden archive path: {name}')
        if any(part.startswith('._') or part == '.DS_Store' for part in parts):
            raise ValueError(f'Platform metadata: {name}')
        if name.endswith(('.pdf', '.png', '.jpg', '.gz', '.log', '.synctex', '.pyc')):
            raise ValueError(f'Unexpected document/cache asset: {name}')
        if not name.startswith('vendor/') and name != 'scripts/package_clean.py' and private.search(raw):
            raise ValueError(f'Possible private project content in {name}; review before sharing.')


def package(output, root=ROOT):
    output = output.resolve()
    if output.exists() or output.is_relative_to(root.resolve()):
        raise ValueError('Choose a new output directory outside the app; nothing was overwritten.')
    payload = build_payload(root)
    checksums = ''.join(f'{hashlib.sha256(raw).hexdigest()}  {name}\n'
                        for name, raw in sorted(payload.items()))
    payload['SHA256SUMS'] = checksums.encode()
    app = output / 'folio'
    for name, raw in sorted(payload.items()):
        path = app / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        path.chmod(0o755 if name.endswith('.command') else 0o644)
    archive = output / 'folio-app.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
        # Construct from payload, not a directory walk: some volumes synthesize
        # AppleDouble sidecars immediately after writes/chmod.
        for name, raw in sorted(payload.items()):
            info = zipfile.ZipInfo('folio/' + name)
            info.create_system = 3
            info.external_attr = (0o100755 if name.endswith('.command') else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            bundle.writestr(info, raw)
    with zipfile.ZipFile(archive) as bundle:
        validate_payload({name.removeprefix('folio/'): bundle.read(name) for name in bundle.namelist()})
        assert set(bundle.namelist()) == {'folio/' + name for name in payload}
        for name, raw in payload.items():
            assert bundle.read('folio/' + name) == raw
            assert (app / name).read_bytes() == raw
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / 'folio-app.zip.sha256').write_text(f'{sha}  folio-app.zip\n')
    return {'archive': str(archive), 'files': len(payload),
                      'bytes': archive.stat().st_size, 'sha256': sha,
                      'live_workspace_excluded': True, 'archive_verified': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='A new output directory, outside the app')
    args = parser.parse_args()
    print(json.dumps(package(args.output), indent=2))


if __name__ == '__main__':
    main()
