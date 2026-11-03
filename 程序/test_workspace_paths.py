import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import workspace_paths
from workspace_paths import archive_generated, configured_workspace_root


class WorkspaceConfigurationTests(unittest.TestCase):
    def test_checkout_defaults_to_dedicated_desktop_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            result = configured_workspace_root(home / 'src' / 'workspace_paths.py', {}, home)
            self.assertEqual(result, home / 'Desktop' / 'KCG食品英文标签生成器')
            self.assertFalse(result.exists())

    def test_program_subfolder_keeps_workspace_portable(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory).resolve() / '移动后的位置'
            result = configured_workspace_root(workspace / '程序' / 'workspace_paths.py', {}, directory)
            self.assertEqual(result, workspace)
            self.assertFalse(result.exists())

    def test_workspace_override_takes_priority(self):
        with tempfile.TemporaryDirectory() as directory:
            configured = Path(directory).resolve() / '指定文件夹'
            result = configured_workspace_root(Path(directory) / '程序' / 'workspace_paths.py',
                                               {'FOOD_LABEL_WORKSPACE_DIR': str(configured)}, directory)
            self.assertEqual(result, configured)
            self.assertFalse(configured.exists())

    def test_data_override_is_not_a_workspace_override(self):
        with tempfile.TemporaryDirectory() as directory:
            result = configured_workspace_root(Path(directory) / 'src' / 'module.py',
                                               {'FOOD_LABEL_DATA_DIR': str(Path(directory) / '数据库')}, directory)
            self.assertEqual(result, Path(directory).resolve() / 'Desktop' / 'KCG食品英文标签生成器')


class GeneratedArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / '专属软件文件夹'

    def test_only_needed_pdf_directories_are_created(self):
        result = archive_generated(b'pdf test bytes', '桂圆 60g.pdf', root=self.root)
        self.assertEqual(result, self.root / '导出文件' / 'PDF' / '桂圆 60g.pdf')
        self.assertEqual(result.read_bytes(), b'pdf test bytes')
        self.assertFalse((self.root / '产品数据').exists())
        self.assertFalse((self.root / '模板与示例').exists())
        self.assertFalse((self.root / '导出文件' / 'Excel').exists())

    def test_excel_and_templates_use_separate_folders(self):
        for extension in ('xlsx', 'xls', 'csv', 'tsv'):
            result = archive_generated(b'example', f'编辑后.{extension}', root=self.root)
            self.assertEqual(result.parent, self.root / '导出文件' / 'Excel')
        result = archive_generated(b'current template', 'products-import-template.xlsx', template=True, root=self.root)
        self.assertEqual(result.parent, self.root / '模板与示例')
        self.assertEqual(result.read_bytes(), b'current template')

    def test_module_workspace_can_be_patched_without_disk_side_effects(self):
        with patch.object(workspace_paths, 'WORKSPACE_ROOT', self.root):
            result = archive_generated(b'pdf', '单张.pdf')
        self.assertTrue(result.is_relative_to(self.root))

    def test_successful_original_import_preserves_xlsx_and_csv_bytes(self):
        for filename, data in (('供应商产品.xlsx', b'original XLSX bytes'),
                               ('批量产品.csv', 'SKU,品名\n001,桂圆\n'.encode('utf-8'))):
            with self.subTest(filename=filename):
                result = archive_generated(data, filename, imported=True, root=self.root)
                self.assertEqual(result, self.root / '导入资料' / filename)
                self.assertEqual(result.read_bytes(), data)
                self.assertEqual(archive_generated(data, filename, imported=True, root=self.root), result)
        self.assertFalse((self.root / '导出文件').exists())

    def test_template_and_import_flags_cannot_be_combined(self):
        with self.assertRaisesRegex(ValueError, '不能同时'):
            archive_generated(b'data', 'template.xlsx', template=True, imported=True, root=self.root)
        with self.assertRaisesRegex(ValueError, 'XLSX 或 CSV'):
            archive_generated(b'pdf', 'label.pdf', imported=True, root=self.root)
        self.assertFalse(self.root.exists())

    def test_identical_downloads_reuse_existing_path(self):
        original = archive_generated(b'first', '组合.pdf', root=self.root)
        second = archive_generated(bytearray(b'first'), '组合.pdf', root=self.root)
        self.assertEqual(original, second)
        self.assertEqual(list(original.parent.iterdir()), [original])

    def test_changed_bytes_preserve_all_versions(self):
        first = archive_generated(b'first', 'products-import-template.xlsx', template=True, root=self.root)
        second = archive_generated(b'second', first.name, template=True, root=self.root)
        third = archive_generated(b'third', first.name, template=True, root=self.root)
        repeated = archive_generated(b'second', first.name, template=True, root=self.root)
        self.assertEqual(second.name, 'products-import-template (2).xlsx')
        self.assertEqual(third.name, 'products-import-template (3).xlsx')
        self.assertEqual(repeated, second)
        self.assertEqual([path.read_bytes() for path in (first, second, third)], [b'first', b'second', b'third'])

    def test_concurrent_requests_preserve_every_distinct_export(self):
        payloads = [f'version-{i}'.encode() * 1000 for i in range(12)]
        with ThreadPoolExecutor(max_workers=8) as executor:
            paths = list(executor.map(lambda data: archive_generated(data, 'labels-batch.pdf', root=self.root),
                                      payloads + payloads))
        self.assertEqual(len(set(paths)), len(payloads))
        self.assertEqual({path.read_bytes() for path in paths}, set(payloads))
        self.assertFalse(list((self.root / '导出文件' / 'PDF').glob('.export-*')))

    def test_unsafe_names_and_unrecognized_formats_create_nothing(self):
        unsafe = ('../escape.pdf', '/outside.pdf', r'folder\escape.pdf', '..', '', ' label.pdf',
                  'label.pdf ', 'bad\x00.pdf', 'bad\n.pdf', 'CON.pdf', 'LPT9.xlsx', 'label:1.pdf', 'label.',
                  'notes.txt', '字' * 100 + '.pdf')
        for name in unsafe:
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive_generated(b'data', name, root=self.root)
        self.assertFalse(self.root.exists())

    def test_collision_suffix_respects_multibyte_filename_length(self):
        name = '字' * 78 + '.pdf'
        first = archive_generated(b'old', name, root=self.root)
        second = archive_generated(b'new', name, root=self.root)
        self.assertLessEqual(len(second.name.encode('utf-8')), 240)
        self.assertTrue(second.name.endswith(' (2).pdf'))
        self.assertEqual(first.read_bytes(), b'old')
        self.assertEqual(second.read_bytes(), b'new')

    def test_symlink_filename_never_reads_or_replaces_outside_file(self):
        outside = Path(self.temp.name) / 'outside.pdf'
        outside.write_bytes(b'private')
        folder = self.root / '导出文件' / 'PDF'
        folder.mkdir(parents=True)
        (folder / 'label.pdf').symlink_to(outside)
        result = archive_generated(b'public', 'label.pdf', root=self.root)
        self.assertEqual(result.name, 'label (2).pdf')
        self.assertEqual(outside.read_bytes(), b'private')
        self.assertTrue((folder / 'label.pdf').is_symlink())

    def test_publication_failure_cleans_temporary_file(self):
        with patch.object(workspace_paths.os, 'link', side_effect=OSError('write failure')):
            with self.assertRaises(OSError):
                archive_generated(b'data', 'label.pdf', root=self.root)
        self.assertEqual(list((self.root / '导出文件' / 'PDF').iterdir()), [])

    def test_other_process_collision_is_rechecked_without_overwrite(self):
        original_link = os.link
        attempted = []

        def competing_link(source, destination):
            if not attempted:
                attempted.append(destination)
                Path(destination).write_bytes(b'other process')
                raise FileExistsError('already published')
            return original_link(source, destination)

        with patch.object(workspace_paths.os, 'link', side_effect=competing_link):
            result = archive_generated(b'our content', 'label.pdf', root=self.root)
        self.assertEqual(result.name, 'label (2).pdf')
        self.assertEqual(attempted[0].read_bytes(), b'other process')
        self.assertEqual(result.read_bytes(), b'our content')


if __name__ == '__main__':
    unittest.main()
