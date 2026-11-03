import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from latex_server import Workspace
from folio_config import DEFAULT_EDITABLE as EDITABLE
from assistant_store import Assistant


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
                self.assistant.start({'mode': 'review', 'path': 'main.tex'})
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

    def test_effort_defaults_high_and_accepts_valid_selection(self):
        with patch.object(self.assistant, 'account', return_value={'connected': True}), patch('assistant_store.threading.Thread'):
            for value in (None, 'low', 'medium', 'high', 'xhigh', 'ultra'):
                data = {'mode':'review', 'path':'main.tex'}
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
                self.assistant.start({'mode':'review', 'path':'main.tex', 'effort':'invalid'})

    def test_research_context_is_paper_scoped_and_reports_missing_link(self):
        root = self.workspace.project / 'research'
        root.mkdir()
        (root / 'INDEX.md').write_text('Read the accepted research sources.')
        (root / 'project_link.json').write_text('{"name":"PTV","project_id":"test-project","path":"/missing-ptv-test"}')
        result = self.assistant.research_context()
        self.assertIn('accepted', result['source_index'])
        self.assertFalse(result['linked_project']['available'])
        with patch.object(self.assistant, 'account', return_value={'connected': True}), patch('assistant_store.threading.Thread'):
            job = self.assistant.start({'mode':'review', 'path':'main.tex'})
            self.assertEqual(job['research'], result)
        (root / 'INDEX.md').unlink()
        (root / 'INDEX.md').symlink_to(self.workspace.project / 'main.tex')
        with self.assertRaisesRegex(ValueError, 'local file'):
            self.assistant.research_context()


if __name__ == '__main__':
    unittest.main()
