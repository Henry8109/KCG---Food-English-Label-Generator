"""Durable browser workspace state, kept beside the canonical product library.

Drafts are deliberately not passed through the product schema: unfinished and
future-version fields must survive exactly as entered. Library saves still use
ProductStore and are independent of this session document.
"""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from schema import InputError
from workspace_paths import WORKSPACE_ROOT

MAX_STATE_BYTES = 20 * 1024 * 1024
_LOCK_REGISTRY = {}
_LOCK_REGISTRY_LOCK = RLock()
_EDITABLE = {'draft', 'trash', 'preferences'}


def _reject_constant(value):
    raise ValueError(f'Non-finite JSON number: {value}')


def _json_copy(value):
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False,
                             separators=(',', ':')).encode('utf-8')
        if len(encoded) > MAX_STATE_BYTES:
            raise InputError('工作状态资料过大，请分批处理产品（最多 20 MB）')
        return json.loads(encoded)
    except InputError:
        raise
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise InputError('工作状态必须是有效的 JSON 资料，数字不能是无穷大或 NaN') from exc


def _validate_content(state):
    draft = state.get('draft')
    if draft is not None:
        if not isinstance(draft, dict):
            raise InputError('草稿资料格式不正确')
        products = draft.get('products')
        current = draft.get('current')
        if not isinstance(products, list) or any(not isinstance(row, dict) for row in products):
            raise InputError('草稿产品必须是产品资料列表')
        if (not isinstance(current, int) or isinstance(current, bool)
                or current < 0 or (products and current >= len(products))
                or (not products and current != 0)):
            raise InputError('草稿当前产品位置不正确')
    if not isinstance(state.get('trash', []), list):
        raise InputError('草稿回收站必须是列表')
    if not isinstance(state.get('preferences', {}), dict):
        raise InputError('界面设置必须是资料对象')


class WorkspaceState:
    def __init__(self, root=WORKSPACE_ROOT):
        self.root = Path(root).expanduser().resolve()
        self.path = self.root / '工作状态' / 'session-state.json'
        with _LOCK_REGISTRY_LOCK:
            self._lock = _LOCK_REGISTRY.setdefault(str(self.path), RLock())

    @staticmethod
    def _defaults():
        return {'draft': None, 'trash': [], 'preferences': {},
                'revision': 0, 'updatedAt': None}

    def _read(self):
        try:
            with self.path.open('rb') as stream:
                raw = stream.read(MAX_STATE_BYTES + 1)
        except FileNotFoundError:
            return self._defaults(), False
        except OSError as exc:
            raise InputError('无法读取工作状态文件，请检查桌面软件文件夹的访问权限') from exc
        try:
            if len(raw) > MAX_STATE_BYTES:
                raise ValueError('State file is too large')
            stored = json.loads(raw, parse_constant=_reject_constant)
            if not isinstance(stored, dict):
                raise ValueError('State is not an object')
            state = dict(self._defaults(), **stored)
            state.pop('exists', None)
            _validate_content(state)
            revision = state['revision']
            if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
                raise ValueError('Invalid revision')
            if state['updatedAt'] is not None and not isinstance(state['updatedAt'], str):
                raise ValueError('Invalid timestamp')
            _json_copy(state)
            return state, True
        except (ValueError, TypeError, OverflowError, RecursionError) as exc:
            raise InputError('工作状态文件损坏，已停止覆盖；请从备份恢复 session-state.json') from exc

    def get(self):
        with self._lock:
            state, exists = self._read()
            return dict(state, exists=exists)

    def update(self, patch, expected_revision=None):
        if not isinstance(patch, dict) or set(patch) - _EDITABLE:
            raise InputError('工作状态只允许更新草稿、回收站和界面设置')
        patch = _json_copy(patch)
        if (expected_revision is not None
                and (not isinstance(expected_revision, int)
                     or isinstance(expected_revision, bool) or expected_revision < 0)):
            raise InputError('工作状态版本不正确')
        with self._lock:
            state, exists = self._read()
            if expected_revision is not None and expected_revision != state['revision']:
                raise InputError('工作状态已在其他窗口更新，已保留当前草稿；请刷新后核对，避免覆盖新资料')
            updated = dict(state)
            for key, value in patch.items():
                if key == 'preferences':
                    if not isinstance(value, dict):
                        raise InputError('界面设置必须是资料对象')
                    updated[key] = dict(state.get(key, {}), **value)
                else:
                    updated[key] = value
            _validate_content(updated)
            # A first update creates an explicit migration marker even if all
            # values are empty. Repeated identical updates never rewrite it.
            if exists and updated == state:
                return dict(state, exists=True)
            updated['revision'] = state['revision'] + 1
            updated['updatedAt'] = datetime.now(timezone.utc).isoformat(timespec='microseconds')
            updated = _json_copy(updated)
            self._write(updated)
            return dict(updated, exists=True)

    def _write(self, state):
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, filename = tempfile.mkstemp(prefix='.session-state-', suffix='.tmp',
                                                     dir=self.path.parent)
            temporary = Path(filename)
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                json.dump(state, stream, ensure_ascii=False, allow_nan=False,
                          separators=(',', ':'))
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            temporary = None
            # Directory fsync is supported on macOS/Linux. Windows may not allow
            # opening a directory; atomic replacement still protects readers.
            try:
                descriptor = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
            except OSError:
                pass
        except OSError as exc:
            raise InputError('工作状态保存失败，请检查软件文件夹权限和可用硬盘空间；当前草稿仍保留在页面中') from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
