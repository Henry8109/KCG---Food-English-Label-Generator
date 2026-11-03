import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone

from backup_service import BackupService
from schema import InputError


class BackupServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / '产品数据'
        self.data.mkdir()
        self.database = self.data / 'products.sqlite3'
        connection = sqlite3.connect(self.database)
        connection.executescript('''
            CREATE TABLE products(id TEXT PRIMARY KEY,sku TEXT,payload TEXT,revision INTEGER,updated TEXT);
            CREATE TABLE revisions(id TEXT,revision INTEGER,payload TEXT,updated TEXT);
            CREATE TABLE product_trash(id TEXT PRIMARY KEY,deleted TEXT);
            INSERT INTO products VALUES('saved-id','SKU-1','{"futureField":"保留"}',7,'saved-time');
            INSERT INTO revisions VALUES('saved-id',6,'{"history":"old"}','old-time');
            INSERT INTO revisions VALUES('saved-id',7,'{"futureField":"保留"}','saved-time');
            INSERT INTO product_trash VALUES('saved-id','deleted-time');
        ''')
        connection.commit()
        connection.close()
        self.service = BackupService(self.root, self.data)

    @staticmethod
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def backup_rows(self, status, table):
        path = Path(status['latestPath']) / 'products.sqlite3'
        connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        try:
            return connection.execute('SELECT * FROM ' + table).fetchall()
        finally:
            connection.close()

    def test_complete_backup_preserves_ids_raw_payload_revisions_and_trash(self):
        original = self.digest(self.database)
        status = self.service.ensure_backup(reason='startup')
        self.assertTrue(status['healthy'])
        self.assertTrue(status['created'])
        self.assertEqual(status['count'], 1)
        self.assertEqual(self.digest(self.database), original)
        self.assertEqual(self.backup_rows(status, 'products'), [
            ('saved-id', 'SKU-1', '{"futureField":"保留"}', 7, 'saved-time')])
        self.assertEqual(len(self.backup_rows(status, 'revisions')), 2)
        self.assertEqual(self.backup_rows(status, 'product_trash'), [('saved-id', 'deleted-time')])
        manifest = json.loads((Path(status['latestPath']) / 'manifest.json').read_text())
        self.assertTrue(manifest['complete'])
        self.assertEqual(manifest['reason'], 'startup')
        self.assertEqual(manifest['databaseSha256'], self.digest(Path(status['latestPath']) / 'products.sqlite3'))

    def test_unchanged_logical_content_skips_snapshot_even_after_vacuum(self):
        first = self.service.ensure_backup()
        connection = sqlite3.connect(self.database)
        connection.execute('VACUUM')
        connection.close()
        self.database.touch()
        second = self.service.ensure_backup(reason='periodic')
        self.assertFalse(second['created'])
        self.assertEqual(second['latestPath'], first['latestPath'])
        self.assertEqual(second['count'], 1)

    def test_saved_and_deleted_changes_create_new_snapshots_without_overwrite(self):
        first = self.service.ensure_backup()
        connection = sqlite3.connect(self.database)
        connection.execute("UPDATE products SET revision=8,payload='new payload' WHERE id='saved-id'")
        connection.execute("INSERT INTO revisions VALUES('saved-id',8,'new payload','next-time')")
        connection.execute("DELETE FROM product_trash WHERE id='saved-id'")
        connection.commit()
        connection.close()
        second = self.service.ensure_backup(reason='save')
        self.assertEqual(second['count'], 2)
        self.assertEqual(self.backup_rows(first, 'products')[0][3], 7)
        self.assertEqual(self.backup_rows(second, 'products')[0][3], 8)
        self.assertEqual(self.backup_rows(second, 'product_trash'), [])

    def test_work_state_changes_are_saved_and_removed_files_alter_fingerprint(self):
        state = self.root / '工作状态'
        state.mkdir()
        session = state / 'session-state.json'
        session.write_text('{"draft":"第一版","layout":240}', encoding='utf-8')
        nested = state / 'documents' / 'extra.json'
        nested.parent.mkdir()
        nested.write_text('{"state":true}', encoding='utf-8')
        first = self.service.ensure_backup()
        copied = Path(first['latestPath']) / '工作状态' / 'session-state.json'
        self.assertEqual(copied.read_bytes(), session.read_bytes())
        self.assertTrue((Path(first['latestPath']) / '工作状态' / 'documents' / 'extra.json').is_file())
        session.write_text('{"draft":"第二版"}', encoding='utf-8')
        second = self.service.ensure_backup()
        self.assertEqual(second['count'], 2)
        self.assertIn('第一版', copied.read_text(encoding='utf-8'))
        session.unlink()
        third = self.service.ensure_backup()
        self.assertEqual(third['count'], 3)
        self.assertFalse((Path(third['latestPath']) / '工作状态' / 'session-state.json').exists())

    def test_symlinked_state_is_not_copied(self):
        state = self.root / '工作状态'
        state.mkdir()
        secret = self.root / 'outside.json'
        secret.write_text('do not copy')
        (state / 'external.json').symlink_to(secret)
        (state / 'external-folder').symlink_to(self.data, target_is_directory=True)
        status = self.service.ensure_backup()
        self.assertTrue(status['healthy'])
        self.assertFalse((Path(status['latestPath']) / '工作状态').exists())

    def test_manual_backups_and_preexisting_migration_backups_are_never_removed(self):
        old = self.root / '备份' / '迁移备份'
        old.mkdir(parents=True)
        (old / 'important.txt').write_text('keep')
        unmarked = self.root / '备份' / '自动备份' / 'kcg-auto-user-created'
        unmarked.mkdir(parents=True)
        (unmarked / 'important.txt').write_text('keep this too')
        first = self.service.ensure_backup()
        second = self.service.ensure_backup(force=True, reason='manual')
        self.assertEqual(second['count'], 2)
        self.assertNotEqual(first['latestPath'], second['latestPath'])
        self.assertTrue((old / 'important.txt').is_file())
        self.assertTrue((unmarked / 'important.txt').is_file())

    def test_corrupt_source_reports_error_and_keeps_good_backup(self):
        first = self.service.ensure_backup()
        self.database.write_bytes(b'not a database')
        second = self.service.ensure_backup()
        self.assertFalse(second['healthy'])
        self.assertFalse(second['created'])
        self.assertIn('自动备份失败', second['error'])
        self.assertEqual(second['count'], 1)
        self.assertEqual(second['latestPath'], first['latestPath'])
        self.assertEqual(len(self.backup_rows(second, 'revisions')), 2)
        self.assertFalse(any(path.name.endswith('.pending') for path in self.service.backup_dir.iterdir()))

    def test_uncheckpointed_wal_records_are_included(self):
        connection = sqlite3.connect(self.database)
        try:
            self.assertEqual(connection.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            connection.execute("INSERT INTO products VALUES('wal-id','SKU-WAL','pending WAL',1,'wal-time')")
            connection.commit()
            status = self.service.ensure_backup()
            self.assertTrue(status['healthy'])
            self.assertEqual(len(self.backup_rows(status, 'products')), 2)
            self.assertIn('wal-id', [row[0] for row in self.backup_rows(status, 'products')])
        finally:
            connection.close()

    def test_concurrent_checks_publish_only_one_unchanged_snapshot(self):
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.service.ensure_backup())) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(len(results), 4)
        self.assertEqual(sum(result['created'] for result in results), 1)
        self.assertEqual(self.service.status()['count'], 1)

    def use_clock(self, moment):
        self.clock_time = moment
        self.service._clock = lambda: self.clock_time

    def snapshot_at(self, moment, reason='automatic'):
        self.use_clock(moment)
        status = self.service.ensure_backup(force=True, reason=reason)
        self.assertTrue(status['healthy'], status['error'])
        return Path(status['latestPath'])

    def write_manifest(self, directory, **patch):
        path = directory / 'manifest.json'
        manifest = json.loads(path.read_text(encoding='utf-8'))
        manifest.update(patch)
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')

    def test_retention_boundary_keeps_exactly_30_days_and_prunes_older_after_success(self):
        now = datetime(2026, 10, 12, 8, tzinfo=timezone.utc)
        expired = self.snapshot_at(now - timedelta(days=30, microseconds=1))
        boundary = self.snapshot_at(now - timedelta(days=30))
        current = self.snapshot_at(now)
        self.assertFalse(expired.exists())
        self.assertTrue(boundary.is_dir())
        self.assertTrue(current.is_dir())
        self.assertEqual(self.service.status()['retentionDays'], 30)
        self.assertEqual(len(self.service.list_backups()), 2)

    def test_unchanged_current_snapshot_is_verified_then_kept_even_if_older_than_30_days(self):
        now = datetime(2026, 10, 12, 8, tzinfo=timezone.utc)
        older = self.snapshot_at(now - timedelta(days=45))
        latest = self.snapshot_at(now - timedelta(days=40))
        self.use_clock(now)
        status = self.service.ensure_backup()
        self.assertFalse(status['created'])
        self.assertTrue(status['healthy'])
        self.assertFalse(older.exists())
        self.assertTrue(latest.is_dir())
        self.assertEqual(status['latestPath'], str(latest))

    def test_failed_new_backup_never_prunes_expired_good_snapshot(self):
        now = datetime(2026, 10, 12, 8, tzinfo=timezone.utc)
        old = self.snapshot_at(now - timedelta(days=40))
        self.database.write_bytes(b'not a database')
        self.use_clock(now)
        status = self.service.ensure_backup()
        self.assertFalse(status['created'])
        self.assertFalse(status['healthy'])
        self.assertTrue(old.is_dir())

    def test_retention_preserves_manual_unmarked_invalid_tampered_and_linked_copies(self):
        now = datetime(2026, 10, 12, 8, tzinfo=timezone.utc)
        valid = self.snapshot_at(now - timedelta(days=40))
        manual = self.snapshot_at(now - timedelta(days=39), reason='manual')
        copies = []
        for suffix in ('unmarked', 'invalid-date', 'incomplete', 'tampered', 'extra-file', 'file-link'):
            copied = self.service.backup_dir / ('kcg-auto-' + suffix)
            shutil.copytree(valid, copied)
            copies.append(copied)
        self.write_manifest(copies[0], automaticBackup=False)
        self.write_manifest(copies[1], createdAt='not-a-date')
        self.write_manifest(copies[2], complete=False)
        with (copies[3] / 'products.sqlite3').open('ab') as stream:
            stream.write(b'changed')
        (copies[4] / 'personal-note.txt').write_text('keep')
        outside = self.root / 'outside-snapshot'
        shutil.copytree(valid, outside)
        (copies[5] / 'products.sqlite3').unlink()
        (copies[5] / 'products.sqlite3').symlink_to(outside / 'products.sqlite3')
        link = self.service.backup_dir / 'kcg-auto-directory-link'
        link.symlink_to(outside, target_is_directory=True)
        self.snapshot_at(now)
        self.assertFalse(valid.exists())
        self.assertTrue(manual.is_dir())
        self.assertTrue(all(path.is_dir() for path in copies))
        self.assertTrue(link.is_symlink())
        self.assertTrue(outside.is_dir())
        self.assertEqual(len(self.service.list_backups()), 2)

    def test_changed_matching_snapshot_is_replaced_before_pruning(self):
        now = datetime(2026, 10, 12, 8, tzinfo=timezone.utc)
        old = self.snapshot_at(now - timedelta(days=40))
        with (old / 'products.sqlite3').open('ab') as stream:
            stream.write(b'tampered')
        self.use_clock(now)
        status = self.service.ensure_backup()
        self.assertTrue(status['healthy'])
        self.assertTrue(status['created'])
        self.assertTrue(old.is_dir())
        self.assertNotEqual(status['latestPath'], str(old))
        self.assertEqual(len(self.service.list_backups()), 1)

    def test_list_and_read_preserve_raw_products_metadata_and_state_without_writes(self):
        connection = sqlite3.connect(self.database)
        connection.execute('DELETE FROM product_trash')
        connection.commit()
        connection.close()
        state = {'draft': {'products': [{'futureDraft': {'x': [1, '中文']}}]},
                 'preferences': {'futurePreference': True}, 'unknownState': [2]}
        state_path = self.root / '工作状态' / 'session-state.json'
        state_path.parent.mkdir()
        state_path.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
        status = self.service.ensure_backup(reason='save')
        directory = Path(status['latestPath'])
        original_live = self.digest(self.database)
        original_backup = self.digest(directory / 'products.sqlite3')
        original_files = sorted(path.relative_to(directory).as_posix()
                                for path in directory.rglob('*'))
        self.assertEqual(self.service.list_backups(), [
            {'id': directory.name, 'createdAt': status['latestAt'],
             'reason': 'save', 'productCount': 1}])
        restored = self.service.read_backup(directory.name)
        self.assertEqual(restored, {
            'id': directory.name, 'createdAt': status['latestAt'],
            'products': [{'futureField': '保留', '_savedId': 'saved-id',
                          '_savedRevision': 7, '_savedAt': 'saved-time'}],
            'workspaceState': state})
        self.assertEqual(self.digest(self.database), original_live)
        self.assertEqual(self.digest(directory / 'products.sqlite3'), original_backup)
        self.assertEqual(sorted(path.relative_to(directory).as_posix()
                                for path in directory.rglob('*')), original_files)

    def test_read_and_count_exclude_recycled_products(self):
        status = self.service.ensure_backup()
        backup_id = Path(status['latestPath']).name
        self.assertEqual(self.service.list_backups()[0]['productCount'], 0)
        self.assertEqual(self.service.read_backup(backup_id)['products'], [])
        self.assertIsNone(self.service.read_backup(backup_id)['workspaceState'])
        self.assertEqual(len(self.backup_rows(status, 'products')), 1)

    def test_read_rejects_path_traversal_unknown_manifest_and_missing_backup(self):
        status = self.service.ensure_backup()
        directory = Path(status['latestPath'])
        for backup_id in (None, 1, '../' + directory.name, directory.name + '/products.sqlite3',
                          directory.name + '\\manifest.json', str(directory), 'kcg-auto-missing'):
            with self.subTest(backup_id=backup_id), self.assertRaises(InputError):
                self.service.read_backup(backup_id)
        self.write_manifest(directory, schemaVersion=True)
        with self.assertRaises(InputError):
            self.service.read_backup(directory.name)
        self.assertEqual(self.service.list_backups(), [])

    def test_read_rejects_database_checksum_and_integrity_failures(self):
        status = self.service.ensure_backup()
        directory = Path(status['latestPath'])
        database = directory / 'products.sqlite3'
        database.write_bytes(b'not a database')
        with self.assertRaisesRegex(InputError, '数据库校验失败'):
            self.service.read_backup(directory.name)
        self.write_manifest(directory, databaseSha256=self.digest(database))
        with self.assertRaises(InputError):
            self.service.read_backup(directory.name)
        self.assertEqual(self.service.list_backups(), [])

    def test_read_rejects_state_checksum_and_unsafe_manifest_paths(self):
        state_path = self.root / '工作状态' / 'session-state.json'
        state_path.parent.mkdir()
        state_path.write_text('{"draft":null}', encoding='utf-8')
        status = self.service.ensure_backup()
        directory = Path(status['latestPath'])
        copied = directory / '工作状态' / 'session-state.json'
        copied.write_text('{"draft":"changed"}', encoding='utf-8')
        with self.assertRaisesRegex(InputError, '工作状态校验失败'):
            self.service.read_backup(directory.name)
        for path in ('../outside.json', '/tmp/outside.json', 'nested/../../outside.json',
                     'nested\\outside.json', './session-state.json'):
            self.write_manifest(directory, workState=[{'path': path, 'sha256': self.digest(copied)}])
            with self.subTest(path=path), self.assertRaises(InputError):
                self.service.read_backup(directory.name)

    def test_symlinked_backup_parent_is_never_followed(self):
        external = self.root / 'external-backups'
        external.mkdir()
        protected = external / 'keep.txt'
        protected.write_text('keep')
        (self.root / '备份').symlink_to(external, target_is_directory=True)
        status = self.service.ensure_backup()
        self.assertFalse(status['healthy'])
        self.assertFalse(status['created'])
        with self.assertRaises(InputError):
            self.service.list_backups()
        self.assertEqual(protected.read_text(), 'keep')
        self.assertEqual([path.name for path in external.iterdir()], ['keep.txt'])


if __name__ == '__main__':
    unittest.main()
