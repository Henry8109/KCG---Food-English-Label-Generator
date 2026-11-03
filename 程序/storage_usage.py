"""Read-only, cached disk accounting for the dedicated software workspace.

Links count only their own metadata; their targets are never scanned. File
counts include link entries. Allocated directory metadata is included in disk
bytes, while logical bytes represent non-directory entry sizes.
"""

from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timezone
import os
from pathlib import Path
import stat
import threading
import time


_CACHE_SECONDS = 5.0
_CACHE_LIMIT = 8
_CACHE = OrderedDict()
_CACHE_LOCK = threading.Lock()


def _allocated(info):
    blocks = getattr(info, 'st_blocks', None)
    return max(0, int(blocks) * 512 if blocks is not None else int(info.st_size))


def _scan(root):
    result = {
        'bytes': 0, 'diskBytes': 0, 'files': 0, 'breakdown': {},
        'measuredAt': '', 'complete': True, 'errors': [],
    }
    seen = set()

    def error(relative, exc):
        result['complete'] = False
        result['errors'].append({'path': str(relative), 'message': str(exc)})

    def account(info, bucket, directory=False):
        identity = (info.st_dev, info.st_ino)
        if identity in seen:
            return False
        seen.add(identity)
        totals = result['breakdown'].setdefault(bucket, {
            'bytes': 0, 'diskBytes': 0, 'files': 0,
        })
        logical = 0 if directory else max(0, int(info.st_size))
        allocated = _allocated(info)
        count = 0 if directory else 1
        for target in (result, totals):
            target['bytes'] += logical
            target['diskBytes'] += allocated
            target['files'] += count
        return True

    # Directory handles protect against a folder being replaced with a link
    # between listing it and opening it. This path is used on macOS/Linux.
    use_handles = (os.open in os.supports_dir_fd
                   and hasattr(os, 'O_NOFOLLOW')
                   and hasattr(os, 'O_DIRECTORY'))

    def scan_handle(handle, relative, bucket):
        try:
            with os.scandir(handle) as entries:
                names = sorted(entry.name for entry in entries)
        except OSError as exc:
            error(relative, exc)
            return
        for name in names:
            child_relative = relative / name
            try:
                info = os.stat(name, dir_fd=handle, follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                    child = os.open(name, flags, dir_fd=handle)
                    try:
                        opened = os.fstat(child)
                        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                            error(child_relative, 'Directory changed during measurement')
                            continue
                        child_bucket = name if relative == Path('.') else bucket
                        if account(opened, child_bucket, directory=True):
                            scan_handle(child, child_relative, child_bucket)
                    finally:
                        os.close(child)
                else:
                    account(info, bucket)
            except OSError as exc:
                error(child_relative, exc)

    def scan_portable(directory, relative, bucket):
        # Windows does not expose directory-handle scandir. Check every folder
        # without following links and constrain its resolved path to the root.
        try:
            before = directory.lstat()
            if stat.S_ISLNK(before.st_mode) or not stat.S_ISDIR(before.st_mode):
                error(relative, 'Directory changed during measurement')
                return
            directory.resolve().relative_to(root)
            with os.scandir(directory) as entries:
                names = sorted(entry.name for entry in entries)
            after = directory.lstat()
            if (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino):
                error(relative, 'Directory changed during measurement')
                return
        except (OSError, ValueError) as exc:
            error(relative, exc)
            return
        for name in names:
            child = directory / name
            child_relative = relative / name
            try:
                info = child.lstat()
                if stat.S_ISDIR(info.st_mode):
                    child_bucket = name if relative == Path('.') else bucket
                    if account(info, child_bucket, directory=True):
                        scan_portable(child, child_relative, child_bucket)
                else:
                    account(info, bucket)
            except OSError as exc:
                error(child_relative, exc)

    try:
        if use_handles:
            handle = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                account(os.fstat(handle), '.', directory=True)
                scan_handle(handle, Path('.'), '.')
            finally:
                os.close(handle)
        else:
            info = root.lstat()
            if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
                raise OSError('Workspace is not a physical directory')
            account(info, '.', directory=True)
            scan_portable(root, Path('.'), '.')
    except OSError as exc:
        error('.', exc)
    result['measuredAt'] = datetime.now(timezone.utc).isoformat()
    return result


def workspace_usage(root, refresh=False):
    """Return physical workspace usage, caching scans for at most five seconds.

    A root alias may resolve to the canonical workspace, but links within that
    workspace are never followed. Return copies so consumers cannot alter the
    cached measurement. Measurement errors yield an explicitly partial result.
    """
    root = Path(root).expanduser().resolve()
    key = str(root)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if not refresh and cached and time.monotonic() - cached[0] < _CACHE_SECONDS:
            _CACHE.move_to_end(key)
            return deepcopy(cached[1])
        measured = _scan(root)
        _CACHE[key] = (time.monotonic(), measured)
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_LIMIT:
            _CACHE.popitem(last=False)
        return deepcopy(measured)
