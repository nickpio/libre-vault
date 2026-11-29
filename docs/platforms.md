# Desktop platforms

Libre Vault uses GTK 3 and Python 3.10+. Linux is tested locally. Windows and
macOS have portable storage code and source setup instructions, but native GUI
and packaged-artifact validation on those systems is still pending. Mobile
Windows devices and iOS are outside this desktop scope.

## Automatic setup

`./setup.sh` checks which of the native packages listed below are already
installed and installs only the missing ones, then creates `.venv` with
`--system-site-packages` so it can see the GTK bindings, installs
`requirements.txt`, and checks the application's imports. It supports
Debian/Ubuntu, Arch, Fedora, openSUSE, macOS with Homebrew, and Windows in the
MSYS2 **UCRT64** terminal.

```sh
./setup.sh                  # install what is missing and verify it
./setup.sh --no-optional    # skip PDF and media preview libraries
./setup.sh --skip-system    # leave system packages untouched
./setup.sh --with-build     # also install requirements-build.txt
./setup.sh --check          # verify the current environment only
./setup.sh --dry-run        # print the commands without running them
```

The remaining sections describe the same steps manually, which is useful when a
distribution is unsupported or packages must be installed differently.

## Windows

Install [MSYS2](https://www.msys2.org/) and open its **UCRT64** terminal.
Use its Python and GTK together, rather than mixing them with a python.org
Python installation. `./setup.sh` automates the commands below. Install
dependencies with:

```sh
pacman -S --needed mingw-w64-ucrt-x86_64-python-gobject mingw-w64-ucrt-x86_64-gtk3 mingw-w64-ucrt-x86_64-python-cairo mingw-w64-ucrt-x86_64-python-markdown-it-py mingw-w64-ucrt-x86_64-python-yaml mingw-w64-ucrt-x86_64-python-matplotlib mingw-w64-ucrt-x86_64-adwaita-icon-theme
cd /c/path/to/libre-vault
python -m librevault
python -m librevault 'C:/path/to/vault'
```

This follows the [GTK Windows setup](https://www.gtk.org/docs/installations/windows/),
using GTK 3 for this application. Optional PDF previews need Poppler GLib's
introspection bindings in the same environment.

## macOS

Install [Homebrew](https://brew.sh/), then install GTK 3 and PyGObject.
`./setup.sh` automates the steps below and reuses the Homebrew Python that
`pygobject3` depends on. Manual installation:

```sh
brew install pygobject3 gtk+3 adwaita-icon-theme hicolor-icon-theme
```

Use the Homebrew Python version that `pygobject3` depends on. Create a virtual
environment with that interpreter so it can see the installed GTK bindings:

```sh
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install markdown-it-py PyYAML matplotlib
.venv/bin/python -m librevault
.venv/bin/python -m librevault /path/to/vault
```

If `import gi` fails, check that `python3` is the interpreter used by Homebrew's
`pygobject3`, rather than an Apple, pyenv, or unrelated Python installation.
See [PyGObject setup](https://pygobject.gnome.org/getting_started.html).
The existing application shortcuts use Control, including on macOS.

The main window uses the native macOS title bar and traffic-light window
controls. Application actions remain in a toolbar immediately below it, without
duplicate GTK window controls. Linux and Windows keep the GTK header bar.

On macOS, Libre Vault defaults to standard scrollbars instead of GTK's fading
overlay indicators. This avoids the overlay fade callback path that can emit
`GTK_IS_WIDGET` / `GDK_IS_WINDOW` critical warnings after a scrollable view is
rebuilt or closed. Explicit `GTK_OVERLAY_SCROLLING` values are preserved; set
`GTK_OVERLAY_SCROLLING=1` before launch to opt back into overlay scrollbars.
Linux and Windows scrollbar defaults are unchanged.

Source startup adds installed Homebrew resource directories to `XDG_DATA_DIRS`
before loading GTK, preserving existing entries. This lets GTK find icon themes
and compiled GSettings schemas from both `./run.sh` and `python -m librevault`,
including virtual environments. Frozen builds keep their bundled resource paths.
If startup reports missing GTK schemas, repair the Homebrew runtime data:

```sh
brew reinstall gtk+3 adwaita-icon-theme hicolor-icon-theme
glib-compile-schemas "$(brew --prefix)/share/glib-2.0/schemas"
```

Restart the application after repairing resources; GLib caches its search paths.

## Storage and durability

Explicit `XDG_CONFIG_HOME`, `XDG_STATE_HOME`, and `XDG_CACHE_HOME` overrides work
on all platforms. Without overrides:

| Data | Linux | Windows | macOS |
| --- | --- | --- | --- |
| Settings | `~/.config/libre-vault` | `%APPDATA%/libre-vault` | `~/Library/Application Support/libre-vault` |
| Recovery and history | `~/.local/state/libre-vault` | `%LOCALAPPDATA%/libre-vault/state` | `~/Library/Application Support/libre-vault/state` |
| Index | `~/.cache/libre-vault` | `%LOCALAPPDATA%/libre-vault/cache` | `~/Library/Caches/libre-vault` |

Windows recovery sessions use OS byte-range locks. POSIX systems use `flock`.
Closing a session or exiting the process releases its lock. Live sessions are
excluded from crash recovery.

Saves flush file contents and replace files atomically. POSIX systems also sync
the parent directory. Windows does not expose directory fsync through Python,
so the same directory persistence guarantee after power loss is unavailable.
Windows private files inherit their directory's ACL; POSIX mode bits do not
configure Windows ACLs. Vaults moved between systems must use filenames supported
by the destination filesystem, avoiding Windows reserved names and case-only
duplicates.

## Native builds and checks

Install `requirements-build.txt` in an environment with working GTK bindings,
then run `python scripts/build.py` on the target OS. It produces
`dist/libre-vault.exe` on Windows or `dist/libre-vault` on Linux and macOS.
PyInstaller must run on the target OS and architecture. AppImage is Linux-only.
Signed Windows installers and signed/notarized macOS app bundles are not provided.
These native build paths still need artifact validation on Windows and macOS.

Run tests through `./check.sh`. It uses the first of `.venv`, `python3`, and
`python` that has the required packages, and `PYTHON=/path/to/python ./check.sh`
overrides that choice. Windows can use the MSYS2 shell. The platform CI matrix exercises native
locking and recovery on Linux, Windows, and macOS. It does not certify GTK or
frozen builds. GUI checks prefer a background workspace or private Xvfb display.
On floating desktops without one, including macOS and Windows, they run on the
desktop because new windows do not take focus. Other tiling window managers need Xvfb.
