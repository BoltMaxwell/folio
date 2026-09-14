"""Build the included upstream SyncTeX source for the current computer."""
import os
import shutil
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'vendor/synctex'
compiler = os.environ.get('CC') or shutil.which('clang') or shutil.which('cc')
if not compiler:
    raise SystemExit('Install a C compiler (Xcode Command Line Tools on macOS).')
subprocess.run([compiler, '-O2', '-I.', '-D__SYNCTEX_WORK__', 'synctex_main.c',
                'synctex_parser.c', 'synctex_parser_utils.c', '-lz', '-lm',
                '-o', 'synctex'], cwd=root, check=True)
print(f'Built {root / "synctex"}')
