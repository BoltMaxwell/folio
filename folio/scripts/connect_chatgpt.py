"""Start a private OpenAI tunnel for this Folio copy; never stores the runtime key."""
import getpass
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from folio_config import API_PORT


def main():
    bundled = ROOT / '.folio/tools/tunnel-client-dist/tunnel-client'
    binary = os.environ.get('FOLIO_TUNNEL_CLIENT') or (str(bundled) if bundled.is_file() else shutil.which('tunnel-client'))
    if not binary or not os.access(binary, os.X_OK):
        raise SystemExit('Install the official tunnel-client on PATH, or set FOLIO_TUNNEL_CLIENT. See CHATGPT_CONNECTOR.md.')
    with urllib.request.urlopen(f'http://127.0.0.1:{API_PORT}/latex-api/connector/status', timeout=5) as r:
        json.load(r)
    print('Folio private ChatGPT connector\nKeep Open Folio.command running in its own terminal.')
    print('Create a tunnel at https://platform.openai.com/settings/organization/tunnels')
    tunnel = input('Tunnel ID: ').strip()
    if not re.fullmatch(r'tunnel_[A-Za-z0-9]+', tunnel):
        raise SystemExit('Invalid tunnel ID.')
    key = getpass.getpass('Tunnel runtime API key (hidden, not saved): ').strip()
    if not key:
        raise SystemExit('A tunnel runtime key is required. Your Safari cookies are not used.')
    command = shlex.join([sys.executable, str(ROOT / 'folio_mcp.py')])
    config = {'config_version': 1, 'control_plane': {'base_url': 'https://api.openai.com',
              'tunnel_id': tunnel, 'api_key': 'env:CONTROL_PLANE_API_KEY'},
              'health': {'listen_addr': '127.0.0.1:0'}, 'admin_ui': {'open_browser': True},
              'mcp': {'commands': [{'channel': 'main', 'command': command}]}}
    # Use a process-local key and an ephemeral configuration outside the synced project.
    with tempfile.TemporaryDirectory(prefix='folio-tunnel-') as tmp:
        path = Path(tmp) / 'config.yaml'
        path.write_text(json.dumps(config))
        path.chmod(0o600)
        env = {**os.environ, 'CONTROL_PLANE_API_KEY': key, 'FOLIO_API_PORT': str(API_PORT)}
        env.pop('OPENAI_API_KEY', None)
        env.pop('OPENAI_ADMIN_KEY', None)
        request = urllib.request.Request(f'http://127.0.0.1:{API_PORT}/latex-api/connector/configure',
            data=b'{"enabled":true}', headers={'Content-Type': 'application/json', 'X-Folio-Write': '1'})
        with urllib.request.urlopen(request, timeout=5):
            pass
        print('In ChatGPT Plugins: +, name Folio, Connection: Tunnel, ID: ' + tunnel)
        print('After connecting, add Folio to a chat and ask: Read my current manuscript and selection.')
        print('Keep this terminal open. Ctrl-C stops the tunnel. No manuscript is published publicly.')
        subprocess.run([str(binary), 'run', '--config', str(path)], env=env, cwd=ROOT, check=True)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nTunnel stopped.')
