"""Per-vault bookmarks stored outside the vault, next to workspaces.json."""
import math
from dataclasses import dataclass, field, replace
from pathlib import Path

from .workspace import VaultJsonStore


BOOKMARK_TYPES = ('note', 'search', 'folder', 'graph')
BOOKMARK_ICONS = {
    'note': 'text-x-generic-symbolic',
    'folder': 'folder-symbolic',
    'search': 'edit-find-symbolic',
    'graph': 'view-grid-symbolic',
}
_INVALID = object()


def normalize_relative(value):
    """Vault-relative path with no absolute, empty, or parent segments."""
    if not isinstance(value, str) or '\x00' in value:
        return None
    text = value.strip().replace('\\', '/')
    if text.startswith('/'):
        return None
    text = text.rstrip('/')
    if not text:
        return None
    parts = text.split('/')
    if any(part in ('', '.', '..') for part in parts):
        return None
    return '/'.join(parts)


def _optional_text(value, limit):
    if value is None:
        return ''
    if type(value) is not str or '\x00' in value or len(value) > limit:
        return None
    return value


def _json_value(value, depth=0):
    if value is None or type(value) is bool or type(value) is int:
        return value
    if type(value) is str:
        if '\x00' in value or len(value) > 10000:
            return _INVALID
        return value
    if type(value) is float:
        return value if math.isfinite(value) else _INVALID
    if isinstance(value, list):
        if depth > 6:
            return _INVALID
        items = []
        for item in value:
            parsed = _json_value(item, depth + 1)
            if parsed is _INVALID:
                return _INVALID
            items.append(parsed)
        return items
    if isinstance(value, dict):
        return _json_object(value, depth)
    return _INVALID


def _json_object(value, depth=0):
    if not isinstance(value, dict) or depth > 6:
        return None
    cleaned = {}
    for key, item in value.items():
        if type(key) is not str or '\x00' in key or not key or len(key) > 200:
            continue
        parsed = _json_value(item, depth + 1)
        if parsed is not _INVALID:
            cleaned[key] = parsed
    return cleaned


@dataclass(frozen=True)
class Bookmark:
    """A note, search, folder, or graph view saved outside the vault."""

    type: str
    path: str = ''
    fragment: str = ''
    query: str = ''
    title: str = ''
    state: dict = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, 'state', dict(self.state) if isinstance(self.state, dict) else {})

    def to_dict(self):
        data = {'type': self.type}
        if self.title:
            data['title'] = self.title
        if self.type in ('note', 'folder'):
            data['path'] = self.path
        if self.type == 'note' and self.fragment:
            data['fragment'] = self.fragment
        if self.type == 'search':
            data['query'] = self.query
        if self.type == 'graph':
            data['state'] = self.state
        return data

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or data.get('type') not in BOOKMARK_TYPES:
            return None
        kind = data['type']
        title = _optional_text(data.get('title', ''), 200)
        if title is None:
            return None
        title = title.strip()
        path = ''
        if kind in ('note', 'folder'):
            path = normalize_relative(data.get('path', ''))
            if path is None:
                return None
        fragment = ''
        if kind == 'note':
            fragment = _optional_text(data.get('fragment', ''), 500)
            if fragment is None:
                return None
            fragment = fragment.strip()
        query = ''
        if kind == 'search':
            query = _optional_text(data.get('query', ''), 2000)
            if query is None or not query.strip():
                return None
        state = {}
        if kind == 'graph':
            state = _json_object(data.get('state', {}))
            if state is None:
                return None
        return cls(type=kind, path=path, fragment=fragment, query=query, title=title, state=state)

    def display_title(self):
        if self.title:
            return self.title
        if self.type == 'note':
            name = Path(self.path).stem or self.path
            return f'{name} · {self.fragment}' if self.fragment else name
        if self.type == 'folder':
            return self.path
        if self.type == 'search':
            return self.query
        if self.state.get('local'):
            return 'Local graph'
        return 'Graph'

    def detail(self):
        if self.type == 'note':
            return f'{self.path}#{self.fragment}' if self.fragment else self.path
        if self.type == 'search':
            return self.query
        if self.type == 'folder':
            return self.path
        root = self.state.get('root')
        if isinstance(root, str) and root:
            return f'Graph · {root}'
        return 'Graph view'


def _clean_mapping(mapping):
    cleaned = {}
    if not isinstance(mapping, dict):
        return cleaned
    for old, new in mapping.items():
        old_path, new_path = normalize_relative(old), normalize_relative(new)
        if old_path and new_path:
            cleaned[old_path] = new_path
    return cleaned


def _deleted_paths(deleted):
    paths = []
    for item in deleted or ():
        path = normalize_relative(item)
        if path and path not in paths:
            paths.append(path)
    return paths


def _is_deleted(path, deleted):
    return any(path == item or path.startswith(item + '/') for item in deleted)


def _mapped_path(path, mapping):
    if path in mapping:
        return mapping[path]
    best_old, best_new = '', None
    for old, new in mapping.items():
        if path.startswith(old + '/') and len(old) > len(best_old):
            best_old, best_new = old, new
    if best_new is None:
        return path
    return best_new + path[len(best_old):]


def remap_bookmarks(bookmarks, mapping, deleted=()):
    """Move bookmark paths with a rename map and drop ones that were trashed."""
    mapping = _clean_mapping(mapping)
    deleted = _deleted_paths(deleted)
    updated = []
    for bookmark in bookmarks:
        if bookmark.type in ('note', 'folder'):
            if _is_deleted(bookmark.path, deleted):
                continue
            updated.append(replace(bookmark, path=_mapped_path(bookmark.path, mapping)))
            continue
        if bookmark.type == 'graph':
            state = dict(bookmark.state)
            root = state.get('root')
            if isinstance(root, str) and root:
                root_path = normalize_relative(root)
                if root_path and _is_deleted(root_path, deleted):
                    state['root'] = None
                elif root_path:
                    state['root'] = _mapped_path(root_path, mapping)
            updated.append(replace(bookmark, state=state))
            continue
        updated.append(bookmark)
    return updated


def with_moved_root(mapping, source, destination):
    """Record the moved folder itself when the engine only mapped files inside it."""
    mapping = dict(mapping or {})
    root = normalize_relative(source)
    if not root or root in mapping:
        return mapping
    prefix = root + '/'
    mapped_root = None
    for old, new in mapping.items():
        if isinstance(old, str) and isinstance(new, str) and old.startswith(prefix):
            suffix = old[len(root):]
            if new.endswith(suffix):
                mapped_root = new[:-len(suffix)].rstrip('/')
                break
    if not mapped_root and isinstance(destination, str):
        mapped_root = normalize_relative(destination)
    if mapped_root and mapped_root != root:
        mapping[root] = mapped_root
    return mapping


def graph_open_state(bookmark):
    """Graph bookmark state for a new tab, without a previous workspace id."""
    state = dict(bookmark.state)
    state.pop('id', None)
    return state


class BookmarkStore(VaultJsonStore):
    """Ordered bookmarks for each vault, in bookmarks.json beside workspaces.json."""

    filename = 'bookmarks.json'
    prefix = '.bookmarks-'

    def load(self, root):
        entries = self._read().get(self._key(root), [])
        if not isinstance(entries, list):
            return []
        bookmarks = []
        for entry in entries:
            bookmark = Bookmark.from_dict(entry)
            if bookmark is not None:
                bookmarks.append(bookmark)
        return bookmarks

    def save(self, root, bookmarks):
        data = self._read()
        key = self._key(root)
        if bookmarks:
            data[key] = [bookmark.to_dict() for bookmark in bookmarks]
        else:
            data.pop(key, None)
        self._write(data)

    def add(self, root, bookmark):
        if not isinstance(bookmark, Bookmark):
            raise TypeError('expected a Bookmark')
        stored = Bookmark.from_dict(bookmark.to_dict())
        if stored is None:
            raise ValueError('Bookmark is missing a note, folder, search, or graph.')
        items = self.load(root)
        items.append(stored)
        self.save(root, items)
        return items

    def remove(self, root, index):
        items = self.load(root)
        if not 0 <= index < len(items):
            raise IndexError('bookmark index out of range')
        items.pop(index)
        self.save(root, items)
        return items

    def reorder(self, root, source, destination):
        items = self.load(root)
        if not 0 <= source < len(items):
            raise IndexError('bookmark index out of range')
        destination = max(0, min(len(items) - 1, destination))
        item = items.pop(source)
        items.insert(destination, item)
        self.save(root, items)
        return items

    def rename(self, root, index, title):
        if type(title) is not str or '\x00' in title:
            raise ValueError('Enter a bookmark title.')
        title = title.strip()
        if len(title) > 200:
            raise ValueError('Enter a shorter bookmark title.')
        items = self.load(root)
        if not 0 <= index < len(items):
            raise IndexError('bookmark index out of range')
        items[index] = replace(items[index], title=title)
        self.save(root, items)
        return items

    def remap(self, root, mapping, deleted=()):
        current = self.load(root)
        updated = remap_bookmarks(current, mapping, deleted)
        if updated != current:
            self.save(root, updated)
        return updated
