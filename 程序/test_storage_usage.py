import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from storage_usage import workspace_usage


class WorkspaceUsageTests(unittest.TestCase):
    def test_counts_owned_files_and_folder_breakdown(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '产品数据').mkdir()
            (root / '导出文件' / 'PDF').mkdir(parents=True)
            (root / 'readme.txt').write_bytes(b'abc')
            (root / '产品数据' / 'library').write_bytes(b'1234567')
            (root / '导出文件' / 'PDF' / 'label').write_bytes(b'12345')
            usage = workspace_usage(root)
            self.assertEqual((usage['bytes'], usage['files']), (15, 3))
            self.assertEqual(usage['breakdown']['产品数据']['bytes'], 7)
            self.assertEqual(usage['breakdown']['导出文件']['files'], 1)
            self.assertEqual(usage['breakdown']['.']['bytes'], 3)
            self.assertEqual(usage['diskBytes'], sum(
                value['diskBytes'] for value in usage['breakdown'].values()))
            expected = sum(path.lstat().st_blocks * 512 for path in
                           [root, *root.rglob('*')])
            self.assertEqual(usage['diskBytes'], expected)
            self.assertTrue(usage['complete'])
            self.assertEqual(usage['errors'], [])
            self.assertTrue(usage['measuredAt'])

    def test_external_and_internal_symlinks_never_followed(self):
        with TemporaryDirectory() as directory, TemporaryDirectory() as outside:
            root = Path(directory)
            owned = root / 'owned'
            owned.mkdir()
            (owned / 'file').write_bytes(b'abc')
            (Path(outside) / 'large').write_bytes(b'x' * 100000)
            external = root / 'shared-runtime'
            external.symlink_to(outside, target_is_directory=True)
            alias = root / 'alias'
            alias.symlink_to(owned, target_is_directory=True)
            loop = owned / 'loop'
            loop.symlink_to(root, target_is_directory=True)
            usage = workspace_usage(root)
            self.assertEqual(usage['files'], 4)
            self.assertEqual(usage['bytes'], 3 + sum(
                link.lstat().st_size for link in (external, alias, loop)))
            self.assertNotIn('shared-runtime', usage['breakdown'])
            self.assertTrue(usage['complete'])

    def test_hardlinks_are_counted_once(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a').mkdir()
            (root / 'b').mkdir()
            original = root / 'a' / 'file'
            original.write_bytes(b'123456789')
            os.link(original, root / 'b' / 'second')
            usage = workspace_usage(root)
            self.assertEqual((usage['bytes'], usage['files']), (9, 1))
            self.assertEqual(usage['breakdown']['a']['files'], 1)
            self.assertEqual(usage['breakdown']['b']['files'], 0)

    def test_cache_refresh_and_independent_return_value(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'file').write_bytes(b'a')
            first = workspace_usage(root)
            first['bytes'] = 900
            first['breakdown']['.']['files'] = 900
            (root / 'file').write_bytes(b'abcdef')
            cached = workspace_usage(root)
            self.assertEqual((cached['bytes'], cached['files']), (1, 1))
            self.assertEqual(cached['breakdown']['.']['files'], 1)
            self.assertEqual(workspace_usage(root, refresh=True)['bytes'], 6)

    def test_missing_workspace_reports_incomplete(self):
        with TemporaryDirectory() as directory:
            usage = workspace_usage(Path(directory) / 'missing')
            self.assertFalse(usage['complete'])
            self.assertEqual(usage['files'], 0)
            self.assertEqual(usage['errors'][0]['path'], '.')

    def test_changed_file_does_not_abort_measurement(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'gone').write_bytes(b'x')
            (root / 'kept').write_bytes(b'abc')
            original_stat = os.stat

            def changing_stat(path, *args, **kwargs):
                if path == 'gone' and kwargs.get('dir_fd') is not None:
                    raise FileNotFoundError('File changed during measurement')
                return original_stat(path, *args, **kwargs)

            with patch('storage_usage.os.stat', side_effect=changing_stat):
                usage = workspace_usage(root, refresh=True)
            self.assertFalse(usage['complete'])
            self.assertEqual((usage['bytes'], usage['files']), (3, 1))
            self.assertEqual(usage['errors'][0]['path'], 'gone')


if __name__ == '__main__':
    unittest.main()
