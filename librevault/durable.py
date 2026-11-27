"""Publish a complete file, then make its directory entry durable.

Atomic replacement and persistence across power loss are different steps.
``os.replace`` publishes a complete file under the destination name, so a
crash leaves either the previous file or the new one. It does not make that
directory update durable. The following directory fsync does.
"""
from contextlib import contextmanager
import json
import os
import sys
from pathlib import Path
import tempfile


class AtomicReplacementError(OSError):
    """``os.replace`` failed. The destination name is unchanged."""


class DirectorySyncError(OSError):
    """The destination already names the new file, and its directory was not synced.

    Readers can see the new file. A power loss can still restore the previous
    directory entry, so the replacement is not persistent yet.
    """


def sync_file(descriptor):
    """Flush file bytes and inode metadata to stable storage."""
    os.fsync(descriptor)


def replace_file(temporary, target):
    """Atomically publish ``temporary`` as ``target`` on the same filesystem."""
    os.replace(temporary, os.fspath(target))


def sync_directory(directory):
    """Flush directory entries on POSIX; Windows has no directory fsync.

    Windows still flushes file contents before replacement, but cannot offer
    the same directory persistence guarantee through Python's OS API.
    """
    if sys.platform == 'win32':
        return
    descriptor = os.open(os.fspath(directory), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_synced_temporary(directory, write, *, prefix, binary=True):
    """Create a temporary sibling, let ``write(handle)`` fill it, and fsync it.

    The returned path is in ``directory``. Failures remove it and leave any
    destination file untouched. They raise the original ``OSError``.
    """
    descriptor, temporary = tempfile.mkstemp(prefix=prefix, dir=os.fspath(directory))
    finished = False
    try:
        options = {} if binary else {'encoding': 'utf-8'}
        with os.fdopen(descriptor, 'wb' if binary else 'w', **options) as handle:
            write(handle)
            handle.flush()
            sync_file(handle.fileno())
        finished = True
        return temporary
    finally:
        if not finished and os.path.exists(temporary):
            os.unlink(temporary)


def replace_durably(temporary, target):
    """Replace ``target`` with a fsynced temporary file, then fsync its directory.

    ``AtomicReplacementError`` means the destination still has its previous
    file. ``DirectorySyncError`` means the new file is already visible at
    ``target``. ``temporary`` must live in the destination directory.
    """
    try:
        replace_file(temporary, target)
    except OSError as error:
        raise AtomicReplacementError(f'Could not replace {target}: {error}') from error
    try:
        sync_directory(Path(target).parent)
    except OSError as error:
        raise DirectorySyncError(
            f'Replaced {target}, but could not sync its directory: {error}') from error


@contextmanager
def synced_temporary(directory, write, *, prefix, binary=True):
    """Yield a fsynced temporary path and remove it unless it was published."""
    temporary = write_synced_temporary(directory, write, prefix=prefix, binary=binary)
    try:
        yield temporary
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path, default=None):
    """Read UTF-8 JSON from ``path``, returning ``default`` if unreadable or invalid."""
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeError):
        return default


def read_json_dict(path):
    """Read a JSON object from ``path``, returning an empty dict on any error."""
    data = read_json(path)
    return data if isinstance(data, dict) else {}


def write_json(path, data, *, prefix, indent=None, create_parents=False):
    """Durably replace ``path`` with ``data`` as UTF-8 JSON.

    When ``create_parents`` is true, missing parent directories are created with
    mode 0700. Otherwise the parent directory must exist. The file is created
    with mode 0600 on POSIX. Errors are those of ``write_synced_temporary`` and
    ``replace_durably``; a value JSON cannot encode raises before ``path``
    changes.
    """
    parent = Path(path).parent
    if create_parents:
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    def write(handle):
        json.dump(data, handle, ensure_ascii=False, indent=indent)
        handle.write('\n')

    with synced_temporary(parent, write, prefix=prefix, binary=False) as temporary:
        replace_durably(temporary, path)
