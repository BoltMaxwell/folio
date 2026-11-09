import base64
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from latex_server import Workspace
from folio_config import DEFAULT_EDITABLE as EDITABLE
from assistant_store import Assistant
from refine_store import MODELS


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / 'manuscript').mkdir()
        for name in EDITABLE:
            p = root / 'manuscript' / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('Neutral test source')
        self.workspace = Workspace(root, root / 'runtime')
        self.assistant = Assistant(self.workspace)

    def test_upload_and_format_preserve_original_and_sources(self):
        before = self.workspace.sources()
        image = io.BytesIO()
        Image.new('RGB', (160, 80), 'white').save(image, format='PNG')
        data = {'name': 'test.png', 'data': base64.b64encode(image.getvalue()).decode()}
        result = self.assistant.upload(data)
        original = self.assistant.asset(result['path']).read_bytes()
        formatted = self.assistant.format_figure({'path': result['path'], 'width': 84, 'dpi': 300})
        self.assertNotEqual(result['path'], formatted['path'])
        self.assertEqual(self.assistant.asset(result['path']).read_bytes(), original)
        self.assertEqual(self.workspace.sources(), before)
        with Image.open(self.assistant.asset(formatted['path'])) as im:
            self.assertEqual(im.width, 992)
        with self.assertRaises(FileExistsError):
            self.assistant.upload(data)

    def test_path_escape_and_symlink_are_rejected(self):
        for name in ('../test.png', 'figures/../../test.png', 'main.tex'):
            with self.assertRaises(ValueError):
                self.assistant.asset(name)
        (self.workspace.project / 'figures').symlink_to(Path(self.temp.name))
        with self.assertRaises(ValueError):
            self.assistant.asset('figures/test.png')

    def test_api_key_login_cannot_start_a_request(self):
        with patch.object(self.assistant, 'account', return_value={'connected': False}):
            with self.assertRaisesRegex(ValueError, 'ChatGPT'):
                self.assistant.start({'mode': 'flow', 'path': 'main.tex'})
        self.assertEqual(self.assistant.jobs(), [])

    def test_restart_marks_interrupted_review(self):
        self.assistant.store({'id': 'test', 'created': 1, 'status': 'running'})
        again = Assistant(self.workspace)
        self.assertEqual(again.jobs()[0]['status'], 'failed')

    def test_result_files_are_not_jobs(self):
        (self.assistant.directory / 'test.result.json').write_text('{"response":"hello"}')
        self.assertEqual(self.assistant.jobs(), [])

    def test_chat_carries_history_and_refreshes_project_sources(self):
        with patch.object(self.assistant, 'account', return_value={'connected': True}), patch('assistant_store.threading.Thread'):
            data = {'mode': 'chat', 'path': 'main.tex', 'document': 'First draft', 'instruction': 'Discuss the abstract', 'conversation': 'test-chat'}
            first = self.assistant.start(data)
            first.update(status='complete', response='Previous reply')
            self.assistant.store(first)
            (self.workspace.project / 'references.bib').write_text('Updated references')
            second = self.assistant.start({**data, 'document': 'Revised draft', 'instruction': 'Now improve it'})
            self.assertEqual(second['sources']['main.tex'], 'Revised draft')
            self.assertEqual(second['sources']['references.bib'], 'Updated references')
            self.assertEqual(second['history'][0]['assistant'], 'Previous reply')
            self.assertEqual(second['history'][0]['user'], 'Discuss the abstract')

    def test_chat_rejects_empty_message(self):
        with patch.object(self.assistant, 'account', return_value={'connected': True}):
            with self.assertRaisesRegex(ValueError, 'message'):
                self.assistant.start({'mode': 'chat', 'path': 'main.tex'})

    def test_persistent_chat_resume_and_transcript(self):
        session = '00000000-0000-4000-8000-000000000001'
        with patch.object(self.assistant, 'account', return_value={'connected': True}), patch('assistant_store.threading.Thread'):
            data = {'mode':'chat', 'path':'main.tex', 'document':'Private source snapshot', 'instruction':'First question', 'conversation':'alpha'}
            first = self.assistant.start(data)
            events = self.assistant.directory / (first['id'] + '.events.jsonl')
            events.write_text('invalid line\n' + json.dumps({'type':'thread.started', 'thread_id':session}) + '\n')
            self.assistant.capture_session(first)
            first.update(status='complete', response='First answer', replacement='Proposed text')
            self.assistant.store(first)
            second = self.assistant.start({**data, 'instruction':'Follow up'})
            self.assertEqual(second['resume_session_id'], session)
            with patch('assistant_store.subprocess.Popen', side_effect=RuntimeError('stub')) as process:
                self.assistant.run(second)
            command = process.call_args.args[0]
            self.assertNotIn('--ephemeral', command)
            self.assertIn('--json', command)
            self.assertEqual(command[command.index('resume') + 1], session)
            self.assertEqual(command[command.index('--sandbox') + 1], 'read-only')
            transcript = (self.workspace.root / 'conversations/alpha.md').read_text()
            for phrase in ('First question', 'First answer', 'Follow up', session, 'not necessarily applied'):
                self.assertIn(phrase, transcript)
            self.assertNotIn('Private source snapshot', transcript)
            self.assertEqual(self.assistant.transcript('alpha').decode(), transcript)
            with self.assertRaises(ValueError):
                self.assistant.transcript('../main')
            other = self.assistant.start({**data, 'conversation':'beta'})
            self.assertNotIn('resume_session_id', other)

    def test_restart_recovers_session_and_backfills_old_chats(self):
        session = '019f38dc-e551-78a2-bd6b-0f920f3f66f9'
        job = {'id':'test', 'mode':'chat', 'conversation':'old', 'path':'main.tex', 'instruction':'Old message', 'created':1, 'status':'running'}
        self.assistant.store(job)
        (self.assistant.directory / 'test.events.jsonl').write_text(json.dumps({'type':'thread.started', 'thread_id':session}) + '\n')
        again = Assistant(self.workspace)
        self.assertEqual(again.jobs()[0]['session_id'], session)
        self.assertIn('Old message', (self.workspace.root / 'conversations/old.md').read_text())
        self.assertIn('Interrupted', (self.workspace.root / 'conversations/old.md').read_text())

    def test_task_set_is_flow_edit_figure_and_chat(self):
        with patch.object(self.assistant, 'account', return_value={'connected': True}), patch('assistant_store.threading.Thread'):
            for mode in ('review', 'rate', 'literature'):
                with self.assertRaisesRegex(ValueError, 'Unknown review mode'):
                    self.assistant.start({'mode': mode, 'path': 'main.tex'})
            job = self.assistant.start({'mode': 'flow', 'path': 'main.tex', 'instruction': 'Check the discussion'})
        with patch('assistant_store.subprocess.Popen') as process:
            process.return_value.communicate.side_effect = RuntimeError('Test process stub')
            self.assistant.run(job)
        prompt = process.return_value.communicate.call_args.args[0]
        self.assertIn('Flow tasks comment on how the paragraphs connect', prompt)
        self.assertIn('Task: flow', prompt)
        self.assertNotIn('Ratings score', prompt)
        self.assertNotIn('Literature tasks', prompt)

    def test_effort_defaults_high_and_accepts_valid_selection(self):
        with patch.object(self.assistant, 'account', return_value={'connected': True}), patch('assistant_store.threading.Thread'):
            for value in (None, 'low', 'medium', 'high', 'xhigh', 'ultra'):
                data = {'mode':'flow', 'path':'main.tex'}
                if value is not None:
                    data['effort'] = value
                job = self.assistant.start(data)
                self.assertEqual(job['effort'], value or 'high')
                with patch('assistant_store.subprocess.Popen', side_effect=RuntimeError('Test process stub')) as process:
                    self.assistant.run(job)
                self.assertIn('model_reasoning_effort="' + (value or 'high') + '"', process.call_args.args[0])
                job['status'] = 'complete'
                self.assistant.store(job)
            with self.assertRaisesRegex(ValueError, 'reasoning effort'):
                self.assistant.start({'mode':'flow', 'path':'main.tex', 'effort':'invalid'})

    def test_research_context_is_paper_scoped_and_reports_missing_link(self):
        root = self.workspace.project / 'research'
        root.mkdir()
        (root / 'INDEX.md').write_text('Read the accepted research sources.')
        (root / 'project_link.json').write_text('{"name":"PTV","project_id":"test-project","path":"/missing-ptv-test"}')
        result = self.assistant.research_context()
        self.assertIn('accepted', result['source_index'])
        self.assertFalse(result['linked_project']['available'])
        with patch.object(self.assistant, 'account', return_value={'connected': True}), patch('assistant_store.threading.Thread'):
            job = self.assistant.start({'mode':'flow', 'path':'main.tex'})
            self.assertEqual(job['research'], result)
        (root / 'INDEX.md').unlink()
        (root / 'INDEX.md').symlink_to(self.workspace.project / 'main.tex')
        with self.assertRaisesRegex(ValueError, 'local file'):
            self.assistant.research_context()


FAKE_CLI = """#!{python}
import json, os, sys, time
kind = {kind!r}
args = sys.argv[1:]
stdin = sys.stdin.read()
with open(os.environ['FAKE_LOG'], 'a') as log:
    log.write(json.dumps({{'kind': kind, 'argv': args, 'stdin': stdin, 'cwd': os.getcwd(),
                          'key': os.environ.get('ANTHROPIC_API_KEY')}}) + chr(10))
behaviour = os.environ.get('FAKE_' + kind.upper(), 'ok')
if behaviour == 'sleep':
    time.sleep(60)
if behaviour == 'fail':
    sys.stderr.write(kind + ' broke')
    sys.exit(3)
out = {{'response': 'From ' + kind, 'replacement': 'Rewrite by ' + kind}}
if kind == 'codex':
    open(args[args.index('-o') + 1], 'w').write(json.dumps(out))
else:
    print(json.dumps({{'type': 'result', 'is_error': False, 'structured_output': out}}))
"""


class ModelChoiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / 'manuscript' / 'figures').mkdir(parents=True)
        for name in EDITABLE:
            p = root / 'manuscript' / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('Neutral test source')
        (root / 'manuscript' / 'figures' / 'a.png').write_bytes(b'png')
        bin_dir = root / 'bin'
        bin_dir.mkdir()
        for kind in ('codex', 'claude'):
            fake = bin_dir / kind
            fake.write_text(FAKE_CLI.format(python=sys.executable, kind=kind))
            fake.chmod(0o755)
        self.log = root / 'calls.jsonl'
        env = patch.dict(os.environ, {'FOLIO_CODEX': str(bin_dir / 'codex'), 'FOLIO_CLAUDE': str(bin_dir / 'claude'),
                                      'FAKE_LOG': str(self.log), 'ANTHROPIC_API_KEY': 'sk-ant-test'})
        env.start()
        self.addCleanup(env.stop)
        self.workspace = Workspace(root, root / 'runtime')
        self.assistant = Assistant(self.workspace)
        account = patch.object(Assistant, 'account', return_value={'connected': True})
        self.account = account.start()
        self.addCleanup(account.stop)
        self.path = EDITABLE[0] if isinstance(EDITABLE, (list, tuple)) else sorted(EDITABLE)[0]

    def request(self, **overrides):
        data = {'mode': 'flow', 'path': self.path, 'document': 'Whole file', 'selection': 'Some passage',
                'instruction': 'Check the flow', 'figure': '', 'models': ['sol', 'opus']}
        data.update(overrides)
        return data

    def settled(self, count):
        deadline = time.time() + 20
        while time.time() < deadline:
            jobs = self.assistant.jobs()
            if len(jobs) == count and all(j['status'] != 'running' for j in jobs):
                return {j.get('model'): j for j in jobs}
            time.sleep(0.05)
        self.fail('jobs did not finish: ' + json.dumps([j['status'] for j in self.assistant.jobs()]))

    def calls(self):
        return {c['kind']: c for c in map(json.loads, self.log.read_text().splitlines())}

    def test_invalid_model_choices_are_refused_and_start_nothing(self):
        for models in ([], ['gpt'], 'sol', [['sol']], ['sol', 'gpt'], None):
            with self.assertRaises(ValueError):
                self.assistant.start(self.request(models=models))
        self.assertEqual(self.assistant.jobs(), [])

    def test_both_runs_one_job_per_model_in_one_group(self):
        self.assistant.start(self.request())
        jobs = self.settled(2)
        self.assertEqual(jobs['sol']['group'], jobs['opus']['group'])
        self.assertNotEqual(jobs['sol']['id'], jobs['opus']['id'])
        self.assertEqual((jobs['sol']['response'], jobs['opus']['response']), ('From codex', 'From claude'))
        self.assertEqual(jobs['opus']['replacement'], 'Rewrite by claude')

    def test_duplicates_collapse_and_a_single_model_runs_alone(self):
        self.assistant.start(self.request(models=['opus', 'opus']))
        self.assertEqual(list(self.settled(1)), ['opus'])
        self.assertEqual(list(self.calls()), ['claude'])

    def test_requests_without_models_stay_on_sol(self):
        data = self.request()
        del data['models']
        self.assertEqual(self.assistant.chosen_models(data), ['sol'])

    def test_opus_is_read_only_signed_in_and_gets_the_prompt(self):
        with patch.object(Assistant, 'research_context', return_value={'linked_project': {'path': self.temp.name, 'available': True}}):
            self.assistant.start(self.request(models=['opus'], effort='ultra'))
        self.settled(1)
        call = self.calls()['claude']
        argv = call['argv']
        self.assertEqual(argv[argv.index('--tools') + 1], 'Read,Grep,Glob')
        self.assertEqual(argv[argv.index('--allowedTools') + 1], 'Read,Grep,Glob')
        self.assertEqual(argv[argv.index('--effort') + 1], 'max')
        self.assertEqual(argv[argv.index('--add-dir') + 1], self.temp.name)
        self.assertIn('response', json.loads(argv[argv.index('--json-schema') + 1])['properties'])
        self.assertIn('--no-session-persistence', argv)
        self.assertIsNone(call['key'])
        self.assertEqual(Path(call['cwd']).resolve(), Path(self.workspace.project).resolve())
        self.assertIn('Some passage', call['stdin'])
        self.assertIn('Whole file', call['stdin'])

    def test_edit_tasks_ask_for_the_rewrite_without_commentary(self):
        self.assistant.start(self.request(mode='edit'))
        self.settled(2)
        for call in self.calls().values():
            self.assertIn('return the rewrite in replacement and leave response empty', call['stdin'])

    def test_opus_is_told_where_the_figure_is_and_sol_gets_it_as_an_image(self):
        self.assistant.start(self.request(mode='figure', figure='figures/a.png'))
        self.settled(2)
        calls = self.calls()
        self.assertIn(str(self.assistant.asset('figures/a.png')), calls['claude']['stdin'])
        self.assertNotIn('--image', calls['claude']['argv'])
        self.assertIn('--image', calls['codex']['argv'])

    def test_sol_runs_the_configured_model_but_chat_keeps_its_session_default(self):
        self.assistant.start(self.request(models=['sol']))
        self.settled(1)
        argv = self.calls()['codex']['argv']
        self.assertEqual(argv[argv.index('-m') + 1], MODELS['sol'])
        self.assertLess(argv.index('-m'), argv.index('exec'))
        self.log.unlink()
        self.assistant.start(self.request(mode='chat', models=['opus']))
        self.settled(2)
        self.assertEqual(list(self.calls()), ['codex'])
        self.assertNotIn('-m', self.calls()['codex']['argv'])

    def test_codex_sign_in_is_only_needed_when_sol_is_chosen(self):
        self.account.return_value = {'connected': False}
        for models in (['sol'], ['sol', 'opus']):
            with self.assertRaisesRegex(ValueError, 'Sign in to Codex'):
                self.assistant.start(self.request(models=models))
        self.assertEqual(self.assistant.jobs(), [])
        self.assistant.start(self.request(models=['opus']))
        self.assertEqual(self.settled(1)['opus']['status'], 'complete')

    def test_one_model_failing_leaves_the_other_answer(self):
        with patch.dict(os.environ, {'FAKE_CLAUDE': 'fail'}):
            self.assistant.start(self.request())
            jobs = self.settled(2)
        self.assertEqual(jobs['sol']['status'], 'complete')
        self.assertEqual(jobs['opus']['status'], 'failed')
        self.assertIn('claude broke', jobs['opus']['error'])

    def test_missing_claude_fails_that_job_with_a_clear_message(self):
        with patch('assistant_store.executable', return_value='/nonexistent/claude'):
            self.assistant.start(self.request(models=['opus']))
            job = self.settled(1)['opus']
        self.assertEqual(job['status'], 'failed')
        self.assertIn('Claude CLI not found', job['error'])

    def test_a_running_group_blocks_new_requests_and_opus_can_be_cancelled(self):
        with patch.dict(os.environ, {'FAKE_CLAUDE': 'sleep'}):
            first = self.assistant.start(self.request(models=['opus']))
            with self.assertRaisesRegex(ValueError, 'A request is running'):
                self.assistant.start(self.request())
            deadline = time.time() + 10
            while not self.assistant.cancel(first['id'])['ok'] and time.time() < deadline:
                time.sleep(0.05)
            self.assertEqual(self.settled(1)['opus']['status'], 'failed')


if __name__ == '__main__':
    unittest.main()
