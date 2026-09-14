"""Check local prerequisites or explicitly install this copy's dependencies."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from folio_config import executable


def prerequisites():
    missing = []
    if os.name != 'posix':
        missing.append('macOS or Linux (native Windows is not supported)')
    if sys.version_info < (3, 10):
        missing.append('Python 3.10 or newer')
    for name in ('node', 'npm', 'git', 'tectonic', 'pdftoppm'):
        tool = executable(name)
        found = shutil.which(tool)
        print(f'{name}: {found or "MISSING"}')
        if not found:
            missing.append(name)
    node = shutil.which(executable('node'))
    if node:
        version = subprocess.check_output([node, '--version'], text=True).strip()
        match = re.fullmatch(r'v(\d+)\.(\d+)\.(\d+)', version)
        if not match or tuple(map(int, match.groups())) < (22, 13, 0):
            missing.append('Node.js 22.13 or newer')
    if not shutil.which(executable('synctex')) and not (shutil.which('cc') or shutil.which('clang') or os.environ.get('CC')):
        missing.append('SyncTeX or a C compiler with zlib headers')
    if missing:
        raise SystemExit('Install these prerequisites first: ' + ', '.join(missing) + '. See README.md.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true', help='Download dependencies and prime TeX resources')
    args = parser.parse_args()
    prerequisites()
    if not args.install:
        print('Prerequisites found. Run with --install for first-time setup. No accounts were accessed.')
        return
    print('Installing dependencies locally. No account login, Git push, or manuscript upload is performed.', flush=True)
    environment = ROOT / '.venv'
    if not environment.exists():
        venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / 'bin/python'
    if not python.is_file():
        raise SystemExit('Existing .venv is incomplete. Inspect it before trying again; nothing was deleted.')
    env = {**os.environ, 'NEXT_TELEMETRY_DISABLED': '1', 'WRANGLER_SEND_METRICS': 'false'}
    node = str(Path(shutil.which(executable('node'))).parent)
    env['PATH'] = node + os.pathsep + env.get('PATH', '')
    commands = [[str(python), '-m', 'pip', 'install', '--prefer-binary', '-r', 'requirements-connector.txt'],
                [executable('npm'), 'ci', '--no-audit', '--no-fund']]
    if not shutil.which(executable('synctex')):
        commands.append([str(python), 'scripts/build_synctex.py'])
    commands += [[str(python), 'scripts/prime_tex_cache.py'],
                 [str(python), 'scripts/check_native.py']]
    for command in commands:
        subprocess.run(command, cwd=ROOT, env=env, check=True)
    print('Setup verified. Open Folio.command starts the editor. See PERSONAL_CONNECTIONS.md for optional accounts.')


if __name__ == '__main__':
    main()
