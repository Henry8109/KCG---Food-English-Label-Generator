import io
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import desktop_entry


class DesktopEntryTests(unittest.TestCase):
    def test_redirected_windows_cp1252_stream_supports_chinese(self):
        output=io.BytesIO();stream=io.TextIOWrapper(output,encoding='cp1252')
        with tempfile.TemporaryDirectory() as directory:
            app=SimpleNamespace(main=lambda:print('食品英文标签生成器'))
            with patch.dict(os.environ,{'FOOD_LABEL_WORKSPACE_DIR':directory}),patch.dict(sys.modules,{'app':app}),patch.object(sys,'argv',['KCG.exe','--serve']),patch.object(sys,'stdout',stream):
                self.assertEqual(desktop_entry.main(),0)
                stream.flush()
                self.assertIn('食品英文标签生成器',output.getvalue().decode('utf-8'))
            self.assertTrue((Path(directory)/'运行记录').is_dir())
        stream.close()
