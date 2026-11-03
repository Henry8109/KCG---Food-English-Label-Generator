import json
import math
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from schema import InputError
from workspace_state import WorkspaceState


class WorkspaceStateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.store = WorkspaceState(self.root)

    def draft(self):
        return {'products': [{'SKU': '', 'Ingredients': '', '_savedId': 'stable-id',
                              '_savedRevision': 5, 'futureField': {'任意': '保留'},
                              'Components': [{'newField': 9}], 'TextStyles': {'x': {'bold': True}}}],
                'current': 0, 'futureUi': {'x': 7}}

    def test_missing_get_does_not_create_file(self):
        self.assertEqual(self.store.get(), {'draft': None, 'trash': [], 'preferences': {},
                                          'revision': 0, 'updatedAt': None, 'exists': False})
        self.assertFalse(self.store.path.exists())

    def test_incomplete_draft_roundtrip_and_reload_preserve_unknown_fields(self):
        draft = self.draft()
        saved = self.store.update({'draft': draft, 'trash': [{'unsavedRow': {'SKU': ''}}]}, 0)
        self.assertEqual(saved['revision'], 1)
        self.assertEqual(saved['draft'], draft)
        self.assertEqual(WorkspaceState(self.root).get(), saved)
        draft['products'][0]['SKU'] = 'changed-after-call'
        self.assertEqual(self.store.get()['draft']['products'][0]['SKU'], '')

    def test_partial_preferences_merge_preserves_draft_and_existing_options(self):
        first = self.store.update({'draft': self.draft(), 'preferences': {'panel': 210, 'zoom': 2}}, 0)
        second = self.store.update({'preferences': {'zoom': 3, 'future': [1, 2]}}, first['revision'])
        self.assertEqual(second['preferences'], {'panel': 210, 'zoom': 3, 'future': [1, 2]})
        self.assertEqual(second['draft'], first['draft'])

    def test_unknown_existing_top_level_fields_survive_update(self):
        self.store.update({'draft': self.draft()}, 0)
        document = json.loads(self.store.path.read_text())
        document['futureVersion'] = {'keep': True}
        self.store.path.write_text(json.dumps(document))
        updated = self.store.update({'preferences': {'width': 320}}, 1)
        self.assertEqual(updated['futureVersion'], {'keep': True})

    def test_empty_initial_migration_is_persisted_and_unchanged_update_not_rewritten(self):
        first = self.store.update({'draft': None, 'trash': [], 'preferences': {}}, 0)
        self.assertTrue(first['exists'])
        raw = self.store.path.read_bytes()
        stat = self.store.path.stat()
        second = self.store.update({'draft': None, 'trash': [], 'preferences': {}}, 1)
        self.assertEqual(first, second)
        self.assertEqual(raw, self.store.path.read_bytes())
        self.assertEqual(stat.st_mtime_ns, self.store.path.stat().st_mtime_ns)
        with self.assertRaisesRegex(InputError, '其他窗口更新'):
            self.store.update({'draft': self.draft()}, 0)
        self.assertEqual(self.store.get(), first)

    def test_stale_revision_keeps_existing_bytes(self):
        first = self.store.update({'draft': self.draft()}, 0)
        before = self.store.path.read_bytes()
        with self.assertRaisesRegex(InputError, '保留当前草稿'):
            self.store.update({'draft': None}, 0)
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(self.store.get(), first)

    def test_two_threads_same_revision_only_one_can_commit(self):
        self.store.update({'draft': self.draft()}, 0)
        barrier = threading.Barrier(2)
        def save(index):
            store = WorkspaceState(self.root)
            barrier.wait()
            try:
                return store.update({'preferences': {'winner': index}}, 1)
            except InputError:
                return None
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(save, [1, 2]))
        winners = [result for result in results if result is not None]
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.store.get(), winners[0])
        self.assertEqual(self.store.get()['revision'], 2)

    def test_corrupt_file_never_silently_resets(self):
        self.store.path.parent.mkdir()
        for raw in (b'{broken', b'[]', b'{"draft":{},"revision":2}',
                    b'{"revision":true}', b'{"preferences":{"zoom":NaN}}'):
            with self.subTest(raw=raw):
                self.store.path.write_bytes(raw)
                with self.assertRaisesRegex(InputError, '损坏'):
                    self.store.get()
                with self.assertRaisesRegex(InputError, '损坏'):
                    self.store.update({'draft': None})
                self.assertEqual(self.store.path.read_bytes(), raw)

    def test_invalid_new_content_does_not_replace_state(self):
        initial = self.store.update({'draft': self.draft()}, 0)
        for payload in ({'draft': {'products': [], 'current': 1}},
                        {'draft': {'products': [{}], 'current': -1}},
                        {'draft': {'products': [{}], 'current': True}},
                        {'trash': {}}, {'preferences': []},
                        {'preferences': {'zoom': math.inf}}, {'unknownTop': 1}):
            with self.subTest(payload=payload):
                with self.assertRaises(InputError):
                    self.store.update(payload, 1)
                self.assertEqual(self.store.get(), initial)

    def test_empty_draft_and_clear_draft(self):
        saved = self.store.update({'draft': {'products': [], 'current': 0}}, 0)
        cleared = self.store.update({'draft': None}, saved['revision'])
        self.assertIsNone(cleared['draft'])

    def test_state_size_limit_leaves_existing_document(self):
        initial = self.store.update({'preferences': {'width': 200}}, 0)
        with patch('workspace_state.MAX_STATE_BYTES', 1024):
            with self.assertRaisesRegex(InputError, '过大'):
                self.store.update({'preferences': {'oversized': 'x' * 2048}}, 1)
        self.assertEqual(self.store.get(), initial)

    def test_atomic_write_failure_leaves_existing_file_and_no_temporary(self):
        initial = self.store.update({'draft': self.draft()}, 0)
        original = self.store.path.read_bytes()
        with patch('workspace_state.os.replace', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(InputError, '保存失败'):
                self.store.update({'preferences': {'width': 10}}, 1)
        self.assertEqual(self.store.path.read_bytes(), original)
        self.assertEqual(self.store.get(), initial)
        self.assertEqual(list(self.store.path.parent.glob('*.tmp')), [])


if __name__ == '__main__':
    unittest.main()
