"""Complete, immutable backups of the local library and browser work state.

SQLite's backup API reads the live database consistently without changing the
library. Only verified, marked automatic snapshots expire after 30 days;
manual, incomplete and damaged copies are left for the user to inspect.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
import uuid

from schema import InputError


BACKUP_FORMAT = 'KCG automatic backup'
RETENTION_DAYS = 30


def _timestamp(moment=None):
    return (moment or datetime.now(timezone.utc)).isoformat(timespec='microseconds')


def _created_at(value):
    if not isinstance(value, str):
        raise ValueError('备份日期格式不正确')
    moment = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError('备份日期缺少时区')
    return moment.astimezone(timezone.utc)


def _is_digest(value):
    return (isinstance(value, str) and len(value) == 64
            and all(character in '0123456789abcdef' for character in value))


def _reject_constant(value):
    raise ValueError('JSON 不能包含无穷大或 NaN：' + value)


def _quote_identifier(value):
    return '"' + value.replace('"', '""') + '"'


def _encode_sql_value(value):
    if isinstance(value, bytes):
        return {'blob': value.hex()}
    return value


def _logical_database_digest(connection):
    """Fingerprint content, not SQLite page allocation, mtime or WAL layout."""
    digest = hashlib.sha256()

    def append(value):
        encoded = json.dumps(value, ensure_ascii=False, separators=(',', ':'),
                             sort_keys=True).encode('utf-8')
        digest.update(len(encoded).to_bytes(8, 'big'))
        digest.update(encoded)

    append(['user_version', connection.execute('PRAGMA user_version').fetchone()[0]])
    append(['application_id', connection.execute('PRAGMA application_id').fetchone()[0]])
    schema = connection.execute(
        'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name'
    ).fetchall()
    append(schema)
    for kind, name, _, _ in schema:
        if kind != 'table':
            continue
        columns = connection.execute('PRAGMA table_info(' + _quote_identifier(name) + ')').fetchall()
        append(['table', name, columns])
        order = ','.join(_quote_identifier(column[1]) for column in columns)
        statement = 'SELECT * FROM ' + _quote_identifier(name)
        if order:
            statement += ' ORDER BY ' + order
        for row in connection.execute(statement):
            append([_encode_sql_value(value) for value in row])
    return digest.hexdigest()


def _write_synced(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def _sync_directory(path):
    # The snapshot still works on platforms that do not support directory fsync.
    if os.name == 'nt':
        return
    try:
        descriptor = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except OSError:
        pass


class BackupService:
    def __init__(self, workspace_root, data_dir, clock=None):
        self.workspace_root = Path(workspace_root).resolve()
        self.data_dir = Path(data_dir).resolve()
        self.database_path = self.data_dir / 'products.sqlite3'
        self.state_dir = self.workspace_root / '工作状态'
        self.backup_dir = self.workspace_root / '备份' / '自动备份'
        self._lock = threading.RLock()
        self._error = ''
        self._last_checked_at = None
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self):
        moment = self._clock()
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise ValueError('自动备份时钟缺少时区')
        return moment.astimezone(timezone.utc)

    def _safe_backup_root(self):
        for directory in (self.workspace_root / '备份', self.backup_dir):
            if directory.is_symlink():
                raise ValueError('自动备份目录不能是链接')
        if self.backup_dir.resolve() != self.backup_dir:
            raise ValueError('自动备份目录不在软件文件夹内')

    def _snapshot_directory(self, backup_id):
        if (not isinstance(backup_id, str) or not backup_id.startswith('kcg-auto-')
                or '/' in backup_id or '\\' in backup_id or '\x00' in backup_id
                or backup_id in ('.', '..') or Path(backup_id).name != backup_id):
            raise ValueError('备份编号不正确')
        self._safe_backup_root()
        directory = self.backup_dir / backup_id
        if (directory.is_symlink() or not directory.is_dir()
                or directory.resolve() != directory):
            raise ValueError('指定备份不存在或不是安全的自动备份')
        return directory

    def _manifest(self, directory):
        path = directory / 'manifest.json'
        if path.is_symlink() or not path.is_file():
            raise ValueError('备份缺少完整清单')
        manifest = json.loads(path.read_text(encoding='utf-8'), parse_constant=_reject_constant)
        if (not isinstance(manifest, dict) or manifest.get('format') != BACKUP_FORMAT
                or type(manifest.get('schemaVersion')) is not int
                or manifest['schemaVersion'] != 1
                or manifest.get('automaticBackup') is not True
                or manifest.get('complete') is not True
                or not isinstance(manifest.get('reason'), str)
                or not all(_is_digest(manifest.get(key)) for key in
                           ('fingerprint', 'databaseLogicalDigest', 'databaseSha256'))):
            raise ValueError('备份清单格式不正确或尚未完成')
        _created_at(manifest.get('createdAt'))
        states = manifest.get('workState')
        if not isinstance(states, list):
            raise ValueError('备份工作状态清单不正确')
        previous = None
        for entry in states:
            if not isinstance(entry, dict) or set(entry) != {'path', 'sha256'}:
                raise ValueError('备份工作状态清单不正确')
            relative = entry['path']
            if (not isinstance(relative, str) or not relative or '\\' in relative
                    or '\x00' in relative or PurePosixPath(relative).is_absolute()
                    or any(part in ('', '.', '..') for part in relative.split('/'))
                    or not _is_digest(entry['sha256'])
                    or (previous is not None and relative <= previous)):
                raise ValueError('备份工作状态文件路径或校验值不正确')
            previous = relative
        return manifest

    @staticmethod
    def _product_query(connection):
        columns = {row[1] for row in connection.execute('PRAGMA table_info(products)')}
        if 'payload' not in columns:
            raise ValueError('备份缺少产品资料表')
        query = 'SELECT * FROM products'
        if 'id' in columns and connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='product_trash'").fetchone():
            query += ' WHERE id NOT IN (SELECT id FROM product_trash)'
        order = [key for key in ('updated', 'sku', 'id') if key in columns]
        if order:
            query += ' ORDER BY ' + ','.join(
                _quote_identifier(key) + (' DESC' if key == 'updated' else '') for key in order)
        return query

    def _validate_snapshot(self, directory):
        """Check the complete managed tree without writing to its SQLite file."""
        directory = self._snapshot_directory(directory.name)
        # Read again rather than trusting metadata from an earlier directory
        # scan; inspection and deletion must use the copy that exists now.
        manifest = self._manifest(directory)
        expected_files = {'manifest.json', 'products.sqlite3'}
        expected_directories = set()
        for entry in manifest['workState']:
            relative = PurePosixPath('工作状态') / entry['path']
            expected_files.add(relative.as_posix())
            expected_directories.update(parent.as_posix() for parent in relative.parents
                                        if parent != PurePosixPath('.'))
        actual_files, actual_directories = set(), set()
        for current, subdirectories, filenames in os.walk(directory, followlinks=False):
            current = Path(current)
            for name in subdirectories + filenames:
                child = current / name
                if child.is_symlink() or not child.resolve().is_relative_to(directory):
                    raise ValueError('备份包含不安全的文件链接')
            actual_directories.update((current / name).relative_to(directory).as_posix()
                                      for name in subdirectories)
            for name in filenames:
                child = current / name
                if not child.is_file():
                    raise ValueError('备份包含不支持的文件')
                actual_files.add(child.relative_to(directory).as_posix())
        if actual_files != expected_files or actual_directories != expected_directories:
            raise ValueError('备份文件不完整或包含未登记的资料')
        database = directory / 'products.sqlite3'
        if hashlib.sha256(database.read_bytes()).hexdigest() != manifest['databaseSha256']:
            raise ValueError('备份数据库校验失败，文件可能已损坏或被更改')
        for entry in manifest['workState']:
            state = directory / '工作状态' / entry['path']
            if hashlib.sha256(state.read_bytes()).hexdigest() != entry['sha256']:
                raise ValueError('备份工作状态校验失败，文件可能已损坏或被更改')
        connection = sqlite3.connect(database.as_uri() + '?mode=ro&immutable=1', uri=True)
        try:
            if connection.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError('备份数据库完整性校验未通过')
            if _logical_database_digest(connection) != manifest['databaseLogicalDigest']:
                raise ValueError('备份数据库内容校验未通过')
            product_count = sum(1 for _ in connection.execute(self._product_query(connection)))
        finally:
            connection.close()
        fingerprint = hashlib.sha256(json.dumps(
            {'database': manifest['databaseLogicalDigest'], 'workState': manifest['workState']},
            ensure_ascii=False, sort_keys=True, separators=(',', ':')
        ).encode('utf-8')).hexdigest()
        if fingerprint != manifest['fingerprint']:
            raise ValueError('备份整体校验未通过')
        return manifest, product_count

    def _entries(self):
        result = []
        self._safe_backup_root()
        if not self.backup_dir.is_dir() or self.backup_dir.is_symlink():
            return result
        for directory in self.backup_dir.iterdir():
            if (not directory.name.startswith('kcg-auto-') or directory.is_symlink()
                    or not directory.is_dir()):
                continue
            manifest_path = directory / 'manifest.json'
            database_path = directory / 'products.sqlite3'
            if (manifest_path.is_symlink() or database_path.is_symlink()
                    or not manifest_path.is_file() or not database_path.is_file()):
                continue
            try:
                manifest = self._manifest(directory)
                result.append((directory, manifest))
            except (OSError, ValueError, TypeError):
                continue
        return sorted(result, key=lambda entry: (_created_at(entry[1]['createdAt']), entry[0].name))

    def list_backups(self):
        """Return verified snapshots, newest first; IDs never contain paths."""
        with self._lock:
            try:
                entries = self._entries()
            except (OSError, ValueError) as error:
                raise InputError('无法读取自动备份目录：' + str(error)) from error
            result = []
            for directory, manifest in reversed(entries):
                try:
                    manifest, count = self._validate_snapshot(directory)
                except (OSError, ValueError, sqlite3.Error):
                    continue
                result.append({'id': directory.name, 'createdAt': manifest['createdAt'],
                               'reason': manifest['reason'], 'productCount': count})
            return result

    def read_backup(self, backup_id):
        """Read raw saved products and browser state; never modify any database."""
        with self._lock:
            try:
                directory = self._snapshot_directory(backup_id)
                manifest, _ = self._validate_snapshot(directory)
                connection = sqlite3.connect(
                    (directory / 'products.sqlite3').as_uri() + '?mode=ro&immutable=1', uri=True)
                connection.row_factory = sqlite3.Row
                try:
                    products = []
                    for record in connection.execute(self._product_query(connection)):
                        row = json.loads(record['payload'], parse_constant=_reject_constant)
                        if not isinstance(row, dict):
                            raise ValueError('备份中的产品资料格式不正确')
                        for column, key in (('id', '_savedId'), ('revision', '_savedRevision'),
                                            ('updated', '_savedAt')):
                            if column in record.keys():
                                row[key] = record[column]
                        products.append(row)
                finally:
                    connection.close()
                workspace_state = None
                if any(entry['path'] == 'session-state.json' for entry in manifest['workState']):
                    workspace_state = json.loads((directory / '工作状态' / 'session-state.json')
                                                 .read_text(encoding='utf-8'),
                                                 parse_constant=_reject_constant)
                    if not isinstance(workspace_state, dict):
                        raise ValueError('备份中的工作状态格式不正确')
                return {'id': directory.name, 'createdAt': manifest['createdAt'],
                        'products': products, 'workspaceState': workspace_state}
            except (OSError, ValueError, TypeError, sqlite3.Error) as error:
                raise InputError('无法读取此备份：' + str(error)) from error

    def _prune(self, current_directory, now):
        """Remove only verified managed history, after a good current backup."""
        cutoff = now - timedelta(days=RETENTION_DAYS)
        for directory, manifest in self._entries():
            if (directory == current_directory or _created_at(manifest['createdAt']) >= cutoff
                    or manifest['reason'].lower().startswith('manual')):
                continue
            try:
                verified, _ = self._validate_snapshot(directory)
            except (OSError, ValueError, sqlite3.Error):
                continue
            if (_created_at(verified['createdAt']) >= cutoff
                    or verified['reason'].lower().startswith('manual')):
                continue
            # Recheck the exact direct child immediately before deletion. rmtree
            # does not follow interior symlinks on supported local platforms.
            self._snapshot_directory(directory.name)
            shutil.rmtree(directory)
        _sync_directory(self.backup_dir)

    def status(self):
        with self._lock:
            try:
                entries = self._entries()
            except (OSError, ValueError) as error:
                entries = []
                self._error = '无法读取自动备份目录：' + str(error)
            latest = entries[-1] if entries else None
            return {
                'enabled': True,
                'latestAt': latest[1]['createdAt'] if latest else None,
                'latestPath': str(latest[0]) if latest else None,
                'count': len(entries),
                'healthy': not bool(self._error),
                'error': self._error,
                'lastCheckedAt': self._last_checked_at,
                'retentionDays': RETENTION_DAYS,
                'retention': '保留最近 30 天自动备份，至少保留当前资料备份',
            }

    def _state_files(self):
        """Read state once; do not follow symlinks out of the workspace."""
        result = []
        if not self.state_dir.is_dir() or self.state_dir.is_symlink():
            return result
        for directory, subdirectories, filenames in os.walk(self.state_dir, followlinks=False):
            directory = Path(directory)
            subdirectories[:] = sorted(name for name in subdirectories
                                       if not (directory / name).is_symlink())
            for name in sorted(filenames):
                source = directory / name
                if source.is_symlink() or not source.is_file():
                    continue
                relative = source.relative_to(self.state_dir)
                if not source.resolve().is_relative_to(self.state_dir.resolve()):
                    continue
                result.append((relative, source.read_bytes()))
        return sorted(result, key=lambda entry: entry[0].as_posix())

    def _prepare_directory(self):
        for directory in (self.workspace_root / '备份', self.backup_dir):
            if directory.is_symlink():
                raise OSError('自动备份目录不能是指向其他位置的链接')
            directory.mkdir(exist_ok=True)

    def ensure_backup(self, force=False, reason='automatic'):
        """Back up material changes; errors are reported without blocking saves."""
        with self._lock:
            staging = None
            source = None
            created = False
            try:
                now = self._now()
                self._last_checked_at = _timestamp(now)
                if not self.database_path.is_file():
                    raise OSError('产品数据库尚未建立，建立后会自动备份')
                source = sqlite3.connect(self.database_path.as_uri() + '?mode=ro', uri=True, timeout=15)
                source.execute('BEGIN')
                database_digest = _logical_database_digest(source)
                state_files = self._state_files()
                state_digests = [
                    {'path': path.as_posix(), 'sha256': hashlib.sha256(payload).hexdigest()}
                    for path, payload in state_files
                ]
                fingerprint = hashlib.sha256(json.dumps(
                    {'database': database_digest, 'workState': state_digests},
                    ensure_ascii=False, sort_keys=True, separators=(',', ':')
                ).encode('utf-8')).hexdigest()
                entries = self._entries()
                if not force:
                    for directory, manifest in reversed(entries):
                        try:
                            manifest, _ = self._validate_snapshot(directory)
                        except (OSError, ValueError, sqlite3.Error):
                            continue
                        if manifest['fingerprint'] == fingerprint:
                            self._prune(directory, now)
                            self._error = ''
                            return dict(self.status(), created=False)
                        break

                self._prepare_directory()
                stamp = now.strftime('%Y%m%dT%H%M%S%fZ')
                name = 'kcg-auto-' + stamp + '-' + uuid.uuid4().hex[:8]
                staging = self.backup_dir / ('.' + name + '.pending')
                staging.mkdir()
                destination = staging / 'products.sqlite3'
                target = sqlite3.connect(destination)
                try:
                    source.backup(target)
                    # Publish one standalone database even when the source is
                    # using WAL. Only this new snapshot's journal mode changes.
                    target.execute('PRAGMA journal_mode=DELETE')
                    checks = target.execute('PRAGMA integrity_check').fetchall()
                    if checks != [('ok',)]:
                        raise OSError('自动备份数据库完整性校验未通过')
                finally:
                    target.close()
                for suffix in ('-wal', '-shm'):
                    Path(str(destination) + suffix).unlink(missing_ok=True)
                with destination.open('r+b') as stream:
                    os.fsync(stream.fileno())
                for relative, payload in state_files:
                    _write_synced(staging / '工作状态' / relative, payload)
                manifest = {
                    'format': BACKUP_FORMAT,
                    'schemaVersion': 1,
                    'automaticBackup': True,
                    'complete': True,
                    'createdAt': _timestamp(now),
                    'reason': str(reason),
                    'fingerprint': fingerprint,
                    'databaseLogicalDigest': database_digest,
                    'databaseSha256': hashlib.sha256(destination.read_bytes()).hexdigest(),
                    'workState': state_digests,
                }
                _write_synced(staging / 'manifest.json', json.dumps(
                    manifest, ensure_ascii=False, indent=2
                ).encode('utf-8'))
                _sync_directory(staging)
                final_directory = self.backup_dir / name
                staging.rename(final_directory)
                staging = None
                _sync_directory(self.backup_dir)
                self._error = ''
                created = True
                self._validate_snapshot(final_directory)
                self._prune(final_directory, now)
            except Exception as error:
                self._error = '自动备份失败：' + str(error)
            finally:
                if source is not None:
                    source.close()
                if staging is not None and staging.parent == self.backup_dir:
                    # Only this call's newly created unpublished snapshot is removed.
                    shutil.rmtree(staging, ignore_errors=True)
            return dict(self.status(), created=created)
