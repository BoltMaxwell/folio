"""Local per-paper Git history. No remote, credentials, or network operations."""
import re
import subprocess
from pathlib import Path


class PaperVersions:
    def __init__(self, project):
        self.project = Path(project).resolve()
        if not (self.project / '.git').exists():
            self.run('init', '-b', 'main')
        self.snapshot('Initial paper snapshot')

    def run(self, *args):
        result = subprocess.run(['git', '-c', 'user.name=Folio',
                                 '-c', 'user.email=folio@localhost',
                                 '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false',
                                 '-C', str(self.project), *args],
                                capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise ValueError('Paper Git operation failed: ' + result.stderr.strip())
        return result.stdout.strip()

    def snapshot(self, message):
        allowed = {'.tex', '.bib', '.cls', '.bst', '.sty', '.png', '.jpg', '.jpeg', '.pdf', '.eps', '.md'}
        paths = [p.relative_to(self.project).as_posix() for p in self.project.rglob('*')
                 if p.is_file() and not p.is_symlink() and p.suffix.lower() in allowed
                 and not any(part.startswith('.') for part in p.relative_to(self.project).parts)]
        if paths:
            self.run('add', '--', *paths)
        if self.run('diff', '--cached', '--name-only'):
            self.run('commit', '-m', message)
        return self.run('rev-parse', 'HEAD')

    def history(self, path):
        output = self.run('log', '-30', '--format=%H%x09%aI%x09%s', '--', path)
        return [dict(zip(('commit', 'time', 'message'), line.split('\t', 2)))
                for line in output.splitlines()]

    def content(self, commit, path):
        if not re.fullmatch('[a-f0-9]{40}', commit):
            raise ValueError('Invalid commit.')
        # Do not strip whitespace from manuscript text.
        result = subprocess.run(['git', '-C', str(self.project), 'show', f'{commit}:{path}'],
                                capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise ValueError('This version does not contain the selected file.')
        return result.stdout
