"""Per-vault workspace state stored outside the vault."""
import copy
from pathlib import Path

from .durable import read_json_dict, write_json


class VaultJsonStore:
    """JSON object file keyed by resolved vault root, stored beside settings.json."""

    filename = ''
    prefix = '.workspace-'

    def __init__(self, preferences_path):
        self.path = Path(preferences_path).with_name(self.filename)

    def _read(self):
        return read_json_dict(self.path)

    def _key(self, root):
        return str(Path(root).resolve())

    def _write(self, data):
        write_json(self.path, data, prefix=self.prefix, indent=2, create_parents=True)


class WorkspaceStore(VaultJsonStore):
    filename = 'workspaces.json'

    def load(self, root):
        data = self._read().get(self._key(root), {})
        return data if isinstance(data, dict) else {}

    def save(self, root, state):
        data = self._read()
        data[self._key(root)] = state
        self._write(data)


class LastVaultStore:
    def __init__(self, preferences_path):
        self.path = Path(preferences_path).with_name('session.json')

    def load(self):
        path = read_json_dict(self.path).get('last_vault')
        return path if isinstance(path, str) and '\x00' not in path and Path(path).is_absolute() else None

    def save(self, root):
        write_json(self.path, {'last_vault': str(root) if root is not None else None},
                   prefix='.workspace-', indent=2, create_parents=True)


def workspace_name(name):
    """A saved-layout label: visible text, at most 80 characters, no NULs."""
    if type(name) is not str:
        return None
    name = name.strip()
    if not name or '\x00' in name or len(name) > 80:
        return None
    return name


class SavedWorkspacesStore(VaultJsonStore):
    """Named layouts for each vault, in saved-workspaces.json beside workspaces.json.

    A layout is the same document the live workspace stores: open tabs, the active
    tab, split state, collapsed folders, and the sidebar search query. It never
    includes note text, and it is not written into the vault.
    """

    filename = 'saved-workspaces.json'

    def _vault(self, root):
        vault = self._read().get(self._key(root), {})
        return vault if isinstance(vault, dict) else {}

    def names(self, root):
        vault = self._vault(root)
        return [name for name in vault if workspace_name(name) and isinstance(vault[name], dict)]

    def get(self, root, name):
        state = self._vault(root).get(name)
        return copy.deepcopy(state) if isinstance(state, dict) else None

    def save(self, root, name, state):
        label = workspace_name(name)
        if label is None:
            raise ValueError('Enter a workspace name up to 80 characters.')
        if not isinstance(state, dict):
            raise ValueError('Workspace layout could not be saved.')
        data = self._read()
        key = self._key(root)
        vault = data.get(key)
        if not isinstance(vault, dict):
            vault = {}
        vault[label] = copy.deepcopy(state)
        data[key] = vault
        self._write(data)

    def delete(self, root, name):
        data = self._read()
        key = self._key(root)
        vault = data.get(key)
        if not isinstance(vault, dict) or name not in vault:
            return False
        vault.pop(name, None)
        if vault:
            data[key] = vault
        else:
            data.pop(key, None)
        self._write(data)
        return True
