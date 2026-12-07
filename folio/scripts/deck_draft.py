"""Build a private draft of a Folio deck and download slide images.

    deck_draft.py PROJECT --out DIR [--file NAME=PATH]... [--slides 3,5|all]
                  [--step last|all|N] [--grid] [--port N]
    deck_draft.py PROJECT --read NAME
"""
import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from folio_config import API_PORT

OFFLINE = 'Folio is offline. Start Open Folio.command on the laptop.'


class Exit(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def request(url, body=None):
    headers = {'Content-Type': 'application/json', 'X-Folio-Write': '1'} if body is not None else {}
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=300) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        try:
            message = json.loads(error.read()).get('error', '')
        except ValueError:
            message = ''
        raise Exit(2, message or f'Folio returned HTTP {error.code}.')
    except urllib.error.URLError as error:
        if isinstance(error.reason, ConnectionRefusedError):
            raise Exit(2, OFFLINE)
        raise Exit(2, f'Cannot reach Folio: {error.reason}')
    except ConnectionError:
        raise Exit(2, OFFLINE)


def parse_slides(text, count):
    if text == 'all':
        return list(range(1, count + 1))
    try:
        wanted = [int(part) for part in text.split(',')]
    except ValueError:
        raise Exit(2, f'--slides must be "all" or comma-separated frame numbers, got {text!r}.')
    bad = [n for n in wanted if not 1 <= n <= count]
    if bad:
        raise Exit(2, f'No frame {bad[0]}; this deck has frames 1-{count}.')
    return wanted


def pages_for(frame, number, step):
    steps = frame['last'] - frame['first'] + 1
    if step == 'last':
        chosen = [steps]
    elif step == 'all':
        chosen = list(range(1, steps + 1))
    else:
        if not 1 <= int(step) <= steps:
            raise Exit(2, f'Frame {number} has steps 1-{steps}; no step {step}.')
        chosen = [int(step)]
    return [(number, s, frame['first'] + s - 1) for s in chosen]


def run(args):
    base = f'http://127.0.0.1:{args.port}/latex-api/p/{args.project}'
    if args.read:
        raw = request(f'{base}/file?path={urllib.parse.quote(args.read)}')
        found = json.loads(raw)
        print(json.dumps({'version': found['version'], 'content': found['content']}))
        return 0
    if not args.out:
        raise Exit(2, '--out is required unless --read is used.')
    if args.step not in ('last', 'all') and not args.step.isdigit():
        raise Exit(2, '--step must be last, all, or a step number.')
    files = {}
    for item in args.file:
        name, sep, path = item.partition('=')
        if not sep or not name:
            raise Exit(2, f'--file expects NAME=PATH, got {item!r}.')
        try:
            files[name] = Path(path).read_text(encoding='utf-8')
        except OSError as error:
            raise Exit(2, f'Cannot read {path}: {error.strerror}.')
    result = json.loads(request(f'{base}/draft', {'files': files, 'grid': args.grid}))
    if 'error' in result:
        log = (result.get('log') or result['error']).splitlines()
        print('\n'.join(log[-60:]))
        print(result['error'].split('\n', 1)[0], file=sys.stderr)  # The log tail is already on stdout.
        return 1
    build = result['build']
    frames = build.get('frames') or []
    mapped = build.get('mapped', False)
    if not frames:  # metadata without frames: one entry per page
        frames = [{'first': p, 'last': p, 'file': None, 'line': None, 'title': ''}
                  for p in range(1, len(build['pages']) + 1)]
        mapped = False
    overflow = set(build.get('overflow') or [])
    print(f"draft {build['id']}")
    if not mapped:
        print('frames not mapped to source; one entry per page')
    for index, frame in enumerate(frames):
        where = f"{frame['file']}:{frame['line']}" if mapped and frame.get('file') else '-'
        line = (f"{index + 1:3d}  steps {frame['last'] - frame['first'] + 1}  {where}  "
                f"\"{frame.get('title') or ''}\"")
        print(line + ('  OVERFLOW' if index in overflow else ''))
    wanted = parse_slides(args.slides, len(frames))
    jobs = [job for n in wanted for job in pages_for(frames[n - 1], n, args.step)]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for number, step, page in jobs:
        png = request(f"{base}/build/{build['id']}/page/{page}.png?w=1600")
        target = out / f'slide-{number:02d}-step-{step:02d}.png'
        target.write_bytes(png)
        print(target)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('project')
    parser.add_argument('--out')
    parser.add_argument('--file', action='append', default=[], metavar='NAME=PATH')
    parser.add_argument('--slides', default='all')
    parser.add_argument('--step', default='last')
    parser.add_argument('--grid', action='store_true')
    parser.add_argument('--port', type=int, default=API_PORT)
    parser.add_argument('--read', metavar='NAME')
    try:
        return run(parser.parse_args(argv))
    except Exit as stop:
        print(stop, file=sys.stderr)
        return stop.code


if __name__ == '__main__':
    sys.exit(main())
