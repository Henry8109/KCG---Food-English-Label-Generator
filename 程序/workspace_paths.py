"""Shared workspace location and lossless archives for generated downloads."""
import os
import stat
import tempfile
from pathlib import Path
from threading import Lock


WORKSPACE_NAME = 'KCG食品英文标签生成器'


def configured_workspace_root(source_file=None, environ=None, home=None):
    """Resolve configuration without creating any directories.

    A program copied into the workspace's 程序 folder remains portable. Other
    checkouts use the dedicated Desktop workspace unless explicitly configured.
    """
    environ = os.environ if environ is None else environ
    override = environ.get('FOOD_LABEL_WORKSPACE_DIR', '').strip()
    if override:
        return Path(override).expanduser().resolve()
    source = Path(__file__ if source_file is None else source_file).resolve()
    if source.parent.name == '程序':
        return source.parent.parent
    user_home = Path.home() if home is None else Path(home)
    return (user_home / 'Desktop' / WORKSPACE_NAME).resolve()


WORKSPACE_ROOT = configured_workspace_root()
DEFAULT_DATA_DIR = WORKSPACE_ROOT / '产品数据'
_ARCHIVE_LOCK = Lock()
_EXCEL_EXTENSIONS = {'.xlsx', '.xls', '.csv', '.tsv'}
_RESERVED_NAMES = {'CON', 'PRN', 'AUX', 'NUL', *(
    f'{prefix}{number}' for prefix in ('COM', 'LPT') for number in range(1, 10)
)}


def _safe_filename(filename):
    value = os.fspath(filename)
    if not isinstance(value, str):
        raise TypeError('文件名必须为文字')
    if (not value or value in ('.', '..') or value != value.strip()
            or value.endswith('.') or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in value)
            or value.split('.', 1)[0].upper() in _RESERVED_NAMES):
        raise ValueError('导出文件名包含不安全的字符')
    if len(value.encode('utf-8')) > 240:
        raise ValueError('导出文件名过长')
    return value


def _numbered_name(filename, number):
    if number == 1:
        return filename
    suffix = Path(filename).suffix
    stem = filename[:-len(suffix)] if suffix else filename
    tail = f' ({number}){suffix}'
    budget = 240 - len(tail.encode('utf-8'))
    while len(stem.encode('utf-8')) > budget:
        stem = stem[:-1]
    return f"{stem.rstrip('. ') or 'export'}{tail}"


def _matches(path, data):
    """Do not follow a preexisting filename that links outside the workspace."""
    try:
        initial = path.lstat()
        if not stat.S_ISREG(initial.st_mode):
            return False
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(descriptor, 'rb') as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (initial.st_dev, initial.st_ino):
                return False
            return opened.st_size == len(data) and stream.read() == data
    except FileNotFoundError:
        return False


def archive_generated(data, filename, template=False, *, imported=False, root=None):
    """Atomically keep a generated download without overwriting older bytes.

    Identical content reuses its previous name. A changed export gets a numbered
    suffix. The process lock coordinates request threads; exclusive temporary
    creation and atomic, no-replacement publication also protect concurrent
    processes from overwriting a download.
    """
    if template and imported:
        raise ValueError('模板与导入资料不能同时归档')
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError('导出内容必须为二进制数据')
    data = bytes(data)
    filename = _safe_filename(filename)
    extension = Path(filename).suffix.lower()
    if imported and extension not in {'.xlsx', '.csv'}:
        raise ValueError('导入资料只支持 XLSX 或 CSV 文件')
    if extension != '.pdf' and extension not in _EXCEL_EXTENSIONS:
        raise ValueError('只支持归档 PDF 或 Excel 文件')
    workspace = WORKSPACE_ROOT if root is None else Path(root).expanduser().resolve()
    directory = (workspace / '导入资料' if imported else
                 workspace / '模板与示例' if template else
                 workspace / '导出文件' / ('PDF' if extension == '.pdf' else 'Excel'))
    with _ARCHIVE_LOCK:
        directory.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            number = 1
            while True:
                destination = directory / _numbered_name(filename, number)
                if _matches(destination, data):
                    return destination
                if destination.exists() or destination.is_symlink():
                    number += 1
                    continue
                if temporary is None:
                    # mkstemp uses O_EXCL, and the file is on the same volume as
                    # the final path. Readers never encounter a partial export.
                    descriptor, name = tempfile.mkstemp(prefix='.export-', suffix='.tmp', dir=directory)
                    temporary = Path(name)
                    with os.fdopen(descriptor, 'wb') as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                try:
                    # Unlike replace(), link() publishes exclusively: an export
                    # created by another process cannot be replaced by this one.
                    os.link(temporary, destination)
                    return destination
                except FileExistsError:
                    # Recheck the same candidate, including content equality.
                    continue
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
