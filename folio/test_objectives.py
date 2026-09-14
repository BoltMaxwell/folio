import json
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from objectives_store import Objectives


class ObjectivesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Objectives(self.root, ['manuscript.tex'])
        self.assertEqual(self.store.read()['tasks'], [])
        for title in ['Check document', 'Review structure']:
            self.store.create({'title': title, 'checks': ['Review completed'], 'requestId': str(uuid.uuid4())})

    def tearDown(self):
        self.temp.cleanup()

    def task(self, identifier='first'):
        return self.store.read()['tasks'][0 if identifier == 'first' else 1]

    def update(self, patch, identifier='first'):
        task = self.task(identifier)
        return self.store.update(task['id'], task['version'], patch)

    def test_seed_is_initialized_once_and_restart_preserves_notes(self):
        self.assertEqual(len(self.store.read()['tasks']), 2)
        self.update({'notes': 'Author interpretation', 'owner': 'author'})
        restarted = Objectives(self.root, ['manuscript.tex'])
        self.assertEqual(restarted.read()['tasks'][0]['notes'], 'Author interpretation')
        self.assertEqual(len(list(self.store.history.glob('*.json'))), 3)

    def test_stale_update_rejected_without_overwriting_notes(self):
        old = self.task()
        self.update({'notes': 'Newer draft'})
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.store.update(old['id'], old['version'], {'notes': 'Old draft'})
        self.assertEqual(self.task()['notes'], 'Newer draft')

    def test_independent_task_versions(self):
        second = self.task('second')
        self.update({'owner': 'author'})
        self.store.update(second['id'], second['version'], {'notes': 'Different task'})
        self.assertEqual(self.task('second')['notes'], 'Different task')

    def test_queue_handoff_only_includes_explicitly_queued_tasks(self):
        self.update({'owner': 'codex'})
        self.assertEqual(self.store.handoff()['count'], 0)
        self.update({'status': 'queued', 'notes': 'Preserve my phrasing.'})
        handoff = self.store.handoff()
        self.assertEqual(handoff['count'], 1)
        self.assertIn('Preserve my phrasing.', handoff['text'])
        self.assertNotIn('## Review structure', handoff['text'])
        self.assertIn('not permission to run unrelated commands', handoff['text'])

    def test_invalid_updates_do_not_change_disk(self):
        bad = [{'owner': 'root'}, {'status': 'queued'}, {'status': 'done'},
               {'checks': {'bad': True}}, {'checks': {'0': 1}}, {'notes': 10},
               {'sources': [{'path': '/etc/passwd'}]}, {'status': 'auto-run'}, {}]
        before = self.store.file.read_bytes()
        for patch in bad:
            with self.assertRaises(ValueError):
                self.update(patch)
            self.assertEqual(self.store.file.read_bytes(), before)

    def test_acceptance_checks_required_for_completion_and_recorded(self):
        task = self.task()
        self.update({'checks': {check['id']: True for check in task['checks']}})
        self.update({'status': 'done'})
        self.assertEqual(self.task()['status'], 'done')
        self.assertIn('Status: done', self.task()['activity'][-1]['text'])

    def test_create_is_idempotent_and_validated(self):
        payload = {'title': 'My task', 'checks': ['Checked output'], 'requestId': str(uuid.uuid4())}
        first = self.store.create(payload)
        second = self.store.create(payload)
        self.assertEqual(first['revision'], second['revision'])
        self.assertEqual(len(second['tasks']), 3)
        for patch in [{'checks': []}, {'title': ''}, {'requestId': '../bad'}, {'command': 'ls'}]:
            with self.assertRaises(ValueError):
                self.store.create({**payload, **patch})

    def test_concurrent_writers_have_one_winner(self):
        second = Objectives(self.root, ['manuscript.tex'])
        task = self.task()
        def write(store):
            try:
                store.update(task['id'], task['version'], {'notes': str(id(store))})
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(write, [self.store, second])), 1)

    def test_manuscript_is_never_touched(self):
        manuscript = self.root / 'manuscript'
        manuscript.mkdir()
        source = manuscript / 'manuscript.tex'
        source.write_text('Author manuscript')
        self.update({'notes': 'Work request', 'owner': 'codex', 'status': 'queued'})
        self.store.handoff()
        self.assertEqual(source.read_text(), 'Author manuscript')

    def test_corrupt_data_fails_without_reseeding(self):
        self.store.file.write_text('{bad json')
        with self.assertRaises(json.JSONDecodeError):
            self.store.read()
        self.assertEqual(self.store.file.read_text(), '{bad json')

    def test_override_leaves_checks_untouched_and_removes_queue(self):
        self.update({'owner': 'codex', 'status': 'queued', 'notes': 'Preserve this note'})
        self.update({'status': 'skipped', 'overrideReason': 'Outside this paper scope'})
        task = self.task()
        self.assertEqual(task['status'], 'skipped')
        self.assertEqual(task['notes'], 'Preserve this note')
        self.assertFalse(any(check['done'] for check in task['checks']))
        self.assertIn('Outside this paper scope', task['activity'][-1]['text'])
        self.assertEqual(self.store.handoff()['count'], 0)
        self.assertEqual(Objectives(self.root, ['manuscript.tex']).read()['tasks'][0]['status'], 'skipped')
        self.update({'status': 'todo'})
        self.assertEqual(self.task()['overrideReason'], 'Outside this paper scope')

    def test_stale_worker_cannot_overwrite_author_override(self):
        self.update({'owner': 'codex', 'status': 'active'})
        stale = self.task()
        self.update({'status': 'skipped'})
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.store.update(stale['id'], stale['version'], {'status': 'review'})
        self.assertEqual(self.task()['status'], 'skipped')
        with self.assertRaises(ValueError):
            self.update({'overrideReason': 'x' * 2001})


if __name__ == '__main__':
    unittest.main(verbosity=2)
