"""Start only this copy's loopback servers. Ctrl-C stops only its children."""
import argparse
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

from folio_config import ROOT, API_PORT, FRONTEND_PORT, executable


def available(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(('127.0.0.1', port))
        except OSError:
            raise SystemExit(f'Port {port} is occupied. No existing service was changed.') from None


def ready(url):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if API_PORT == FRONTEND_PORT:
        raise SystemExit('Frontend and API ports must differ.')
    available(API_PORT)
    available(FRONTEND_PORT)
    cli = ROOT / 'node_modules/vinext/dist/cli.js'
    if not cli.is_file():
        raise SystemExit('Run npm ci first; see README.md.')
    env = {**os.environ, 'NEXT_TELEMETRY_DISABLED': '1', 'WRANGLER_SEND_METRICS': 'false'}
    processes = []
    logs = ROOT / '.folio/logs'
    logs.mkdir(parents=True, exist_ok=True)
    streams = []
    try:
        for name, command in [('api', [sys.executable, str(ROOT / 'latex_server.py')]),
                              ('interface', [executable('node'), str(cli), 'dev'])]:
            output = (logs / f'{name}.log').open('a')
            streams.append(output)
            processes.append(subprocess.Popen(command, cwd=ROOT, env=env, stdout=output,
                                               stderr=output, start_new_session=True))
        url = f'http://127.0.0.1:{FRONTEND_PORT}/'
        for _ in range(90):
            if any(p.poll() is not None for p in processes):
                raise RuntimeError(f'A service exited; see {logs}')
            if ready(url) and ready(f'http://127.0.0.1:{API_PORT}/latex-api/status'):
                print(f'Folio: {url}\nKeep this terminal open. Ctrl-C stops this copy.', flush=True)
                if not args.no_browser:
                    webbrowser.open(url)
                break
            time.sleep(1)
        else:
            raise RuntimeError(f'Startup timed out; see {logs}')
        while all(p.poll() is None for p in processes):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for process in processes:
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        for stream in streams:
            stream.close()


if __name__ == '__main__':
    main()
