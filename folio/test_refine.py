import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import refine_store
from assistant_store import Assistant
from folio_config import DEFAULT_EDITABLE as EDITABLE
from latex_server import LocalHTTPServer, Workspace, handler
from refine_store import MARK_CLOSE, MARK_OPEN, OUTPUT_SCHEMA, SYSTEM_PROMPT, Refiner, build_prompt, meaning_warnings


class GuardTests(unittest.TestCase):
    def test_identical_has_no_warnings(self):
        s = r'Trained on $N=10^4$ samples \citep{smith2024}, error is 2\% (Fig.~\ref{fig:a}).'
        self.assertEqual(meaning_warnings(s, s), [])

    def test_dropped_citation(self):
        self.assertIn('Dropped citation `smith2024`', meaning_warnings(r'x \citep{smith2024,lee}', r'x \citep{lee}'))

    def test_added_citation(self):
        self.assertIn('Added citation `new`', meaning_warnings(r'x \cite{a}', r'x \cite{a,new}'))

    def test_number_changed(self):
        self.assertIn('Number changed: `2` → `3`', meaning_warnings('an error of 2 percent', 'an error of 3 percent'))

    def test_number_dropped_and_added_separately(self):
        w = meaning_warnings('values 1 and 2', 'value 1')
        self.assertIn('Dropped number `2`', w)
        w = meaning_warnings('value 1', 'values 1 and 2')
        self.assertIn('Added number `2`', w)

    def test_label_dropped(self):
        self.assertIn('Dropped reference `eq:1`', meaning_warnings(r'see \eqref{eq:1}', 'see above'))

    def test_math_whitespace_is_ignored_but_change_is_not(self):
        self.assertEqual(meaning_warnings('$a + b$', '$a+b$'), [])
        self.assertIn('Maths changed', meaning_warnings('$a+b$', '$a-b$'))

    def test_math_digits_are_not_numbers(self):
        self.assertEqual(meaning_warnings('$x^2$ here', 'here $x^2$'), [])

    def test_reordered_citations_are_fine(self):
        self.assertEqual(meaning_warnings(r'\cite{a,b} x', r'x \cite{b, a}'), [])

    def test_digits_in_citation_and_label_keys_are_not_numbers(self):
        self.assertEqual(meaning_warnings(r'x \citep{smith2024}', 'x'), ['Dropped citation `smith2024`'])
        self.assertEqual(meaning_warnings(r'see Fig.~\ref{fig:2}', 'see the figure'), ['Dropped reference `fig:2`'])


class PromptTests(unittest.TestCase):
    def test_prompt_marks_sentence_once(self):
        p = build_prompt('One. Two here. Three.', 5, 'Two here.', 'tighter')
        self.assertIn('One. <<<SENTENCE>>>Two here.<<<END SENTENCE>>> Three.', p)
        self.assertIn('tighter', p)
        self.assertEqual(p.count(MARK_OPEN), 1)

    def test_empty_instruction_says_none(self):
        self.assertIn('none', build_prompt('A b.', 0, 'A b.', '  ').lower())

    def test_offset_mismatch_raises(self):
        with self.assertRaises(ValueError):
            build_prompt('One. Two here. Three.', 4, 'Two here.', '')

    def test_negative_offset_raises(self):
        with self.assertRaises(ValueError):
            build_prompt('Two here.', -1, '', '')

    def test_constants(self):
        self.assertEqual(OUTPUT_SCHEMA['required'], ['sentence', 'note'])
        self.assertIn(MARK_OPEN, SYSTEM_PROMPT)


FAKE = '''#!{python}
import json, os, signal, sys, time
KIND = {kind!r}
args = sys.argv[1:]
stdin = sys.stdin.read()
keys = ('ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'CODEX_API_KEY', 'CLAUDE_CODE_DISABLE_CLAUDE_MDS', 'CLAUDE_CODE_DISABLE_AUTO_MEMORY',
        'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX',
        'CLAUDE_CODE_USE_FOUNDRY', 'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CODE_SSE_PORT', 'OPENAI_BASE_URL',
        'FOLIO_KEEP_ME')
with open(os.environ['FAKE_LOG'], 'a') as log:
    log.write(json.dumps({{'kind': KIND, 'argv': args, 'stdin': stdin, 'cwd': os.getcwd(), 'entries': os.listdir('.'),
                          'env': {{k: os.environ.get(k) for k in keys}}}}) + '\\n')
mode = os.environ.get('MODE', 'ok')
if mode == 'stubborn':
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    time.sleep(60)
if mode == 'sleep':
    time.sleep(60)
if mode == 'fail':
    sys.stderr.write('boom')
    sys.exit(3)
sentence = os.environ.get('FAKE_SENTENCE', 'A better sentence.')
if mode == 'empty':
    sentence = '  '
if mode == 'marked':
    sentence = '<<<SENTENCE>>>' + sentence
out = {{'sentence': sentence, 'note': 'tightened'}}
items = os.environ.get('FAKE_ITEMS_' + KIND, os.environ.get('FAKE_ITEMS'))
if items is not None:
    out = {{'items': json.loads(items)}}
if KIND == 'codex':
    with open(args[args.index('-o') + 1], 'w') as f:
        f.write(json.dumps(out))
else:
    print(json.dumps({{'type': 'result', 'is_error': False, 'structured_output': out}}))
'''

PARAGRAPH = r'First sentence. Trained on 10 samples \citep{smith2024}. Last one.'
SENTENCE = r'Trained on 10 samples \citep{smith2024}.'
PARAGRAPH_START = 100


def request(**overrides):
    start = PARAGRAPH_START + PARAGRAPH.index(SENTENCE)
    data = {'path': 'main.tex', 'paragraph': PARAGRAPH, 'paragraph_start': PARAGRAPH_START, 'sentence': SENTENCE,
            'start': start, 'end': start + len(SENTENCE), 'instruction': 'tighter', 'models': ['sol', 'opus'],
            'effort': 'high'}
    data.update(overrides)
    return data


class RefinerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / 'manuscript').mkdir()
        for name in EDITABLE:
            p = root / 'manuscript' / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('Neutral test source')
        bin_dir = root / 'bin'
        bin_dir.mkdir()
        for kind in ('codex', 'claude'):
            fake = bin_dir / kind
            fake.write_text(FAKE.format(python=sys.executable, kind=kind))
            fake.chmod(0o755)
        self.log = root / 'calls.jsonl'
        env = patch.dict(os.environ, {'FOLIO_CODEX': str(bin_dir / 'codex'), 'FOLIO_CLAUDE': str(bin_dir / 'claude'),
                                      'FAKE_LOG': str(self.log), 'MODE': 'ok', 'ANTHROPIC_API_KEY': 'sk-ant-test',
                                      'OPENAI_API_KEY': 'sk-test'})
        env.start()
        self.addCleanup(env.stop)
        account = patch.object(Assistant, 'account', return_value={'connected': True, 'message': 'Using your ChatGPT sign-in'})
        account.start()
        self.addCleanup(account.stop)
        self.workspace = Workspace(root, root / 'runtime')
        self.assistant = Assistant(self.workspace)
        self.refiner = Refiner(self.workspace, self.assistant)
        self.addCleanup(self.stop, self.refiner)

    def stop(self, refiner):
        refiner.cancel()
        self.join(refiner)

    def join(self, refiner=None):
        for thread in list((refiner or self.refiner).threads):
            thread.join(timeout=20)
            self.assertFalse(thread.is_alive())

    def run_round(self, **overrides):
        started = self.refiner.start(request(**overrides))
        self.join()
        return started, self.refiner.latest()

    def calls(self, kind):
        return [c for c in map(json.loads, self.log.read_text().splitlines()) if c['kind'] == kind]

    def wait_for_process(self, refiner, count=1):
        deadline = time.monotonic() + 10
        while len(refiner.processes) < count:
            self.assertLess(time.monotonic(), deadline, 'fake CLI never started')
            time.sleep(0.01)
        return list(refiner.processes.values())

    def test_start_validates_inputs(self):
        bad = [dict(sentence=''), dict(models=[]), dict(models=['gpt']), dict(effort='huge'),
               dict(start=request()['start'] + 1), dict(path='../x.tex'), dict(sentence='x' * 4001),
               dict(paragraph='x' * 20001), dict(instruction='x' * 2001), dict(paragraph_start=10_000),
               dict(models='sol'), dict(start='1')]
        for overrides in bad:
            with self.subTest(overrides=list(overrides)):
                with self.assertRaises(ValueError):
                    self.refiner.start(request(**overrides))
        self.assertEqual(self.refiner.latest(), {})
        self.assertFalse(self.log.exists())

    def test_codex_command_flags(self):
        started, latest = self.run_round(models=['sol'])
        self.assertEqual(list(started['results']), ['sol'])
        self.assertEqual(latest['results']['sol']['status'], 'complete')
        self.assertEqual(latest['results']['sol']['model'], 'gpt-6.1-sol')
        [call] = self.calls('codex')
        argv = call['argv']
        for flag in ('-m', 'gpt-6.1-sol', '-a', 'never', '--sandbox', 'read-only', 'forced_login_method="chatgpt"',
                     'exec', '--skip-git-repo-check', '--output-schema'):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index('-m') + 1], 'gpt-6.1-sol')
        self.assertNotIn('--search', argv)
        self.assertIn(MARK_OPEN + SENTENCE + MARK_CLOSE, call['stdin'])
        self.assertIn('tighter', call['stdin'])
        self.assertNotEqual(Path(call['cwd']).resolve(), self.workspace.project.resolve())
        self.assertEqual(Path(argv[argv.index('-C') + 1]).resolve(), Path(call['cwd']).resolve())
        self.assertEqual(call['entries'], [])
        self.assertIsNone(call['env']['OPENAI_API_KEY'])
        self.assertIsNone(call['env']['ANTHROPIC_API_KEY'])
        self.assertEqual(self.calls('claude'), [])

    def test_claude_command_flags_and_isolation(self):
        overrides = {name: 'set-in-shell' for name in refine_store.STRIP_ENV}
        with patch.dict(os.environ, {**overrides, 'FOLIO_KEEP_ME': 'kept'}):
            _, latest = self.run_round(models=['opus'])
        self.assertEqual(latest['results']['opus']['status'], 'complete', latest)
        self.assertEqual(latest['results']['opus']['sentence'], 'A better sentence.')
        self.assertEqual(latest['results']['opus']['note'], 'tightened')
        [call] = self.calls('claude')
        argv = call['argv']
        for flag in ('-p', '--model', 'claude-opus-5-5', '--output-format', 'json', '--json-schema',
                     '--no-session-persistence', '--system-prompt'):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index('--model') + 1], 'claude-opus-5-5')
        self.assertEqual(argv[argv.index('--tools') + 1], '')
        self.assertEqual(argv[argv.index('--setting-sources') + 1], '')
        self.assertEqual(argv[argv.index('--system-prompt') + 1], SYSTEM_PROMPT)
        self.assertEqual(json.loads(argv[argv.index('--json-schema') + 1]), OUTPUT_SCHEMA)
        self.assertNotIn('--bare', argv)
        self.assertNotEqual(Path(call['cwd']).resolve(), self.workspace.project.resolve())
        self.assertFalse(Path(call['cwd']).resolve().is_relative_to(Path(self.temp.name).resolve()))
        self.assertEqual(call['entries'], [])
        self.assertIn(MARK_OPEN + SENTENCE + MARK_CLOSE, call['stdin'])
        self.assertNotIn(SENTENCE, ' '.join(argv))
        self.assertIsNone(call['env']['ANTHROPIC_API_KEY'])
        for name in ('ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX',
                     'CLAUDE_CODE_USE_FOUNDRY', 'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CODE_SSE_PORT',
                     'OPENAI_BASE_URL', 'OPENAI_API_KEY', 'CODEX_API_KEY'):
            self.assertIsNone(call['env'][name], name)
        self.assertEqual(call['env']['FOLIO_KEEP_ME'], 'kept')
        self.assertEqual(call['env']['CLAUDE_CODE_DISABLE_CLAUDE_MDS'], '1')
        self.assertEqual(call['env']['CLAUDE_CODE_DISABLE_AUTO_MEMORY'], '1')

    def test_effort_ultra_maps_to_max_for_claude_only(self):
        self.run_round(effort='ultra')
        claude = self.calls('claude')[0]['argv']
        codex = self.calls('codex')[0]['argv']
        self.assertEqual(claude[claude.index('--effort') + 1], 'max')
        self.assertIn('model_reasoning_effort="ultra"', codex)
        self.assertEqual(self.refiner.latest()['effort'], 'ultra')
        self.log.unlink()
        self.run_round(effort='medium')
        claude = self.calls('claude')[0]['argv']
        self.assertEqual(claude[claude.index('--effort') + 1], 'medium')
        self.assertIn('model_reasoning_effort="medium"', self.calls('codex')[0]['argv'])

    def test_results_carry_guard_warnings(self):
        with patch.dict(os.environ, {'FAKE_SENTENCE': 'Trained on 10 samples.'}):
            _, latest = self.run_round()
        for name in ('sol', 'opus'):
            self.assertEqual(latest['results'][name]['status'], 'complete')
            self.assertEqual(latest['results'][name]['warnings'], ['Dropped citation `smith2024`'])
        with patch.dict(os.environ, {'FAKE_SENTENCE': r'We trained on just 10 samples \citep{smith2024}.'}):
            _, latest = self.run_round(models=['opus'])
        self.assertEqual(latest['results']['opus']['warnings'], [])
        self.assertNotIn('sol', latest['results'])

    def test_round_shape(self):
        started, latest = self.run_round()
        self.assertEqual(started['id'], latest['id'])
        for key, value in request().items():
            if key != 'models':
                self.assertEqual(latest[key], value)
        self.assertIsInstance(latest['created'], float)
        self.assertEqual(set(latest['results']), {'sol', 'opus'})
        self.assertEqual(started['results']['sol']['status'], 'running')
        for entry in latest['results'].values():
            self.assertEqual(set(entry), {'status', 'model', 'sentence', 'note', 'warnings', 'error'})

    def test_latest_round_persists_and_reloads(self):
        _, latest = self.run_round()
        self.assertEqual(Refiner(self.workspace, self.assistant).latest(), latest)
        stored = self.assistant.directory / 'refine-latest.json'
        crashed = json.loads(stored.read_text())
        crashed['results']['opus']['status'] = 'running'
        stored.write_text(json.dumps(crashed))
        reloaded = Refiner(self.workspace, self.assistant).latest()
        self.assertEqual(reloaded['results']['opus']['status'], 'failed')
        self.assertEqual(reloaded['results']['opus']['error'], 'Interrupted by server restart.')
        self.assertEqual(reloaded['results']['sol']['status'], 'complete')
        self.assertEqual(json.loads(stored.read_text())['results']['opus']['status'], 'failed')

    def test_corrupt_round_file_means_no_round(self):
        stored = self.assistant.directory / 'refine-latest.json'
        for garbage in ('{not json', '[1, 2]', '{"id": "x", "results": {"opus": {}}}', '{"results": {"opus": 3}}', '\udcff'):
            with self.subTest(garbage=garbage):
                stored.write_bytes(garbage.encode('utf-8', 'surrogateescape'))
                refiner = Refiner(self.workspace, self.assistant)
                if garbage.startswith('{"id"'):
                    self.assertEqual(refiner.latest()['results']['opus'], {})
                else:
                    self.assertEqual(refiner.latest(), {})
                self.assertEqual(refiner.cancel(), {'ok': False})
        # The server still starts and answers for this paper.
        stored.write_text('{not json')
        handler(self.workspace)

    def test_round_file_is_not_a_review_job(self):
        self.run_round()
        self.assertEqual(self.assistant.jobs(), [])
        Assistant(self.workspace)

    def test_new_round_replaces_and_cancels_old(self):
        with patch.dict(os.environ, {'MODE': 'sleep'}):
            first = self.refiner.start(request(models=['sol']))
            [old] = self.wait_for_process(self.refiner)
            second = self.refiner.start(request(models=['opus']))
            self.assertIsNotNone(old.wait(timeout=10))
            self.assertEqual(self.refiner.latest()['id'], second['id'])
            self.assertNotEqual(first['id'], second['id'])
            self.assertEqual(list(self.refiner.latest()['results']), ['opus'])
            self.wait_for_process(self.refiner)
            self.assertEqual(self.refiner.cancel(), {'ok': True})
            self.join()
        latest = self.refiner.latest()
        self.assertEqual(latest['id'], second['id'])
        self.assertEqual(latest['results']['opus']['status'], 'cancelled')
        self.assertEqual(self.refiner.cancel(), {'ok': False})

    def test_stale_round_result_is_discarded(self):
        later = {}

        def call(round_id, name, current):
            later['round'] = self.refiner.start(request(models=['sol'], instruction='second'))
            return {'sentence': 'Stale.', 'note': ''}

        with patch.object(Refiner, 'spawn'), patch.object(Refiner, 'call', side_effect=call):
            first = self.refiner.start(request(models=['sol']))
            self.refiner.run_model(first['id'], 'sol')
        latest = self.refiner.latest()
        self.assertEqual(latest['id'], later['round']['id'])
        self.assertEqual(latest['results']['sol']['status'], 'running')
        self.assertEqual(latest['results']['sol']['sentence'], '')

    def test_missing_binary_fails_only_that_model(self):
        with patch.dict(os.environ, {'FOLIO_CLAUDE': '/nonexistent/claude'}):
            _, latest = self.run_round()
        self.assertEqual(latest['results']['opus']['status'], 'failed')
        self.assertIn('Claude CLI not found', latest['results']['opus']['error'])
        self.assertEqual(latest['results']['sol']['status'], 'complete')

    def test_codex_needs_sign_in(self):
        with patch.object(Assistant, 'account', return_value={'connected': False, 'message': 'Sign in to Codex with ChatGPT.'}):
            _, latest = self.run_round()
        self.assertEqual(latest['results']['sol']['status'], 'failed')
        self.assertIn('Sign in to Codex', latest['results']['sol']['error'])
        self.assertEqual(latest['results']['opus']['status'], 'complete')

    def test_empty_or_marked_output_is_rejected(self):
        for mode in ('empty', 'marked'):
            with self.subTest(mode=mode), patch.dict(os.environ, {'MODE': mode}):
                _, latest = self.run_round()
                for name in ('sol', 'opus'):
                    self.assertEqual(latest['results'][name]['status'], 'failed')
                    self.assertTrue(latest['results'][name]['error'])

    def test_nonzero_exit_reports_stderr(self):
        with patch.dict(os.environ, {'MODE': 'fail'}):
            _, latest = self.run_round()
        for name in ('sol', 'opus'):
            self.assertEqual(latest['results'][name]['status'], 'failed')
            self.assertIn('boom', latest['results'][name]['error'])

    def test_timeout_kills_and_fails(self):
        with patch.object(refine_store, 'TIMEOUT', 1), patch.dict(os.environ, {'MODE': 'sleep'}):
            _, latest = self.run_round()
        for name in ('sol', 'opus'):
            self.assertEqual(latest['results'][name]['status'], 'failed')
            self.assertIn('No answer within', latest['results'][name]['error'])
        self.assertEqual(self.refiner.processes, {})

    def test_timeout_kills_a_cli_that_ignores_sigterm(self):
        with patch.object(refine_store, 'TIMEOUT', 1), patch.object(refine_store, 'KILL_GRACE', 0.5), \
                patch.dict(os.environ, {'MODE': 'stubborn'}):
            began = time.monotonic()
            _, latest = self.run_round(models=['opus'])
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(latest['results']['opus']['status'], 'failed')
        self.assertIn('No answer within', latest['results']['opus']['error'])
        self.assertEqual(self.refiner.processes, {})

    def test_run_cli_timeout_parameter(self):
        os.environ['MODE'] = 'sleep'
        with self.assertRaises(ValueError) as caught:
            refine_store.run_cli(self.assistant, 'opus', 'claude-opus-5-5', 'high', 'S', 'P', OUTPUT_SCHEMA,
                                 lambda proc: None, timeout=1)
        self.assertIn('within 1 s', str(caught.exception))

    def test_refine_does_not_block_review_queue(self):
        self.assistant.store({'id': 'a' * 32, 'status': 'running', 'created': time.time(), 'mode': 'flow'})
        _, latest = self.run_round()
        self.assertEqual(latest['results']['sol']['status'], 'complete')
        self.assertEqual(self.assistant.jobs()[0]['status'], 'running')

    def test_http_routes(self):
        server = LocalHTTPServer(('127.0.0.1', 0), handler(self.workspace))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(timeout=10)
        self.addCleanup(stop)
        base = f'http://127.0.0.1:{server.server_address[1]}/latex-api/refine/'

        def post(route, body, write=True):
            headers = {'Content-Type': 'application/json', **({'X-Folio-Write': '1'} if write else {})}
            try:
                with urllib.request.urlopen(urllib.request.Request(base + route, json.dumps(body).encode(), headers), timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as error:
                with error:
                    return error.code, json.loads(error.read())

        self.assertEqual(post('start', request(), write=False)[0], 403)
        self.assertEqual(post('cancel', {}, write=False)[0], 403)
        with urllib.request.urlopen(base + 'latest', timeout=10) as r:
            self.assertEqual(json.loads(r.read()), {})
        self.assertEqual(post('start', request(models=[]))[0], 409)
        self.assertEqual(post('cancel', {}), (200, {'ok': False}))


if __name__ == '__main__':
    unittest.main()
