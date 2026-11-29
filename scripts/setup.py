"""Install Libre Vault's runtime requirements for this operating system.

The script selects the distribution's package manager, reuses the GTK 3,
PyGObject and Cairo packages that are already installed and installs the
missing ones, creates a virtual environment with access to those bindings,
installs the Python requirements, and verifies that the application's imports
work.

Run it through ``./setup.sh`` so the checkout's interpreter is used.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
MINIMUM_PYTHON = (3, 10)
VENV = ROOT / '.venv'

# System packages, split into what the application needs to start and what only
# enables optional PDF previews and media playback.
SYSTEM_PACKAGES = {
    'debian': {
        # librsvg2-common is GTK's SVG loader; without it symbolic icons fail to load.
        'required': ['python3-gi', 'python3-gi-cairo', 'gir1.2-gtk-3.0', 'librsvg2-common',
                     'python3-markdown-it', 'python3-yaml', 'python3-matplotlib',
                     'python3-venv', 'python3-pip'],
        'optional': ['gir1.2-poppler-0.18', 'gir1.2-gstreamer-1.0',
                     'gir1.2-gst-plugins-base-1.0'],
    },
    'arch': {
        'required': ['python-gobject', 'python-cairo', 'gtk3', 'python-markdown-it-py',
                     'python-yaml', 'python-matplotlib', 'python-pip'],
        'optional': ['poppler-glib', 'gst-plugins-base', 'gst-plugins-good'],
    },
    'fedora': {
        'required': ['python3-gobject', 'python3-cairo', 'gtk3', 'python3-markdown-it-py',
                     'python3-pyyaml', 'python3-matplotlib', 'python3-pip'],
        'optional': ['poppler-glib', 'gstreamer1-plugins-base', 'gstreamer1-plugins-good'],
    },
    'suse': {
        'required': ['python3-gobject', 'python3-cairo', 'gtk3', 'python3-markdown-it',
                     'python3-PyYAML', 'python3-matplotlib', 'python3-pip'],
        'optional': ['typelib-1_0-Poppler-0_18', 'gstreamer-plugins-base'],
    },
    'macos': {
        'required': ['pygobject3', 'gtk+3', 'adwaita-icon-theme', 'hicolor-icon-theme'],
        'optional': ['poppler'],
    },
    'msys2': {
        'required': ['mingw-w64-ucrt-x86_64-python-gobject', 'mingw-w64-ucrt-x86_64-gtk3',
                     'mingw-w64-ucrt-x86_64-python-cairo',
                     'mingw-w64-ucrt-x86_64-python-markdown-it-py',
                     'mingw-w64-ucrt-x86_64-python-yaml',
                     'mingw-w64-ucrt-x86_64-python-matplotlib',
                     'mingw-w64-ucrt-x86_64-python-pip',
                     'mingw-w64-ucrt-x86_64-adwaita-icon-theme'],
        'optional': ['mingw-w64-ucrt-x86_64-poppler', 'mingw-w64-ucrt-x86_64-gstreamer',
                     'mingw-w64-ucrt-x86_64-gst-plugins-base'],
    },
}

INSTALLERS = {
    'debian': ['apt-get', 'install', '-y'],
    'arch': ['pacman', '-S', '--needed', '--noconfirm'],
    'fedora': ['dnf', 'install', '-y'],
    'suse': ['zypper', '--non-interactive', 'install'],
    'macos': ['brew', 'install'],
    'msys2': ['pacman', '-S', '--needed', '--noconfirm'],
}

# Read-only queries used to find out which packages the system already provides,
# so setup only asks the package manager for the missing ones.
QUERIES = {
    'debian': ['dpkg-query', '-W', '-f=${Status}'],
    'arch': ['pacman', '-Q'],
    'fedora': ['rpm', '-q'],
    'suse': ['rpm', '-q'],
    'macos': ['brew', 'list', '--versions'],
    'msys2': ['pacman', '-Q'],
}

MANUAL_HINTS = {
    'debian': 'sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 librsvg2-common '
              'python3-markdown-it python3-yaml python3-matplotlib python3-venv python3-pip',
    'arch': 'sudo pacman -S python-gobject python-cairo gtk3 python-markdown-it-py python-yaml '
            'python-matplotlib poppler-glib',
    'fedora': 'sudo dnf install python3-gobject gtk3 python3-markdown-it-py python3-pyyaml '
              'python3-matplotlib poppler-glib',
    'suse': 'sudo zypper install python3-gobject python3-cairo gtk3 python3-markdown-it '
            'python3-PyYAML python3-matplotlib',
    'macos': 'brew install pygobject3 gtk+3 adwaita-icon-theme hicolor-icon-theme poppler',
    'msys2': 'pacman -S --needed mingw-w64-ucrt-x86_64-python-gobject '
             'mingw-w64-ucrt-x86_64-gtk3 mingw-w64-ucrt-x86_64-python-cairo '
             'mingw-w64-ucrt-x86_64-python-markdown-it-py mingw-w64-ucrt-x86_64-python-yaml '
             'mingw-w64-ucrt-x86_64-python-matplotlib',
}

PROBE = r'''
import importlib
import sys

problems = 0


def report(name, optional, check):
    global problems
    try:
        detail = check() or ''
    except Exception as error:  # A missing typelib raises more than ImportError.
        print(('warn' if optional else 'fail') + '\t' + name + '\t'
              + type(error).__name__ + ': ' + str(error).splitlines()[0])
        problems += 0 if optional else 1
        return
    print('ok\t' + name + '\t' + str(detail))


def gi_version():
    import gi
    return 'PyGObject ' + gi.__version__


def gtk_version():
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk
    return 'GTK %d.%d.%d' % (Gtk.get_major_version(), Gtk.get_minor_version(),
                             Gtk.get_micro_version())


def cairo_version():
    import cairo
    import gi
    gi.require_foreign('cairo')
    return 'pycairo ' + cairo.version


def module_version(name):
    def check():
        module = importlib.import_module(name)
        return getattr(module, '__version__', 'installed')
    return check


def poppler_version():
    import gi
    gi.require_version('Poppler', '0.18')
    gi.require_foreign('cairo')
    importlib.import_module('gi.repository.Poppler')
    return 'PDF previews enabled'


def gstreamer_version():
    import gi
    gi.require_version('Gst', '1.0')
    gi.require_version('GstPbutils', '1.0')
    importlib.import_module('gi.repository.Gst')
    importlib.import_module('gi.repository.GstPbutils')
    return 'media previews enabled'


def python_version():
    if sys.version_info < (3, 10):
        raise RuntimeError('Python 3.10 or newer is required')
    return '%d.%d.%d' % sys.version_info[:3]


report('python', False, python_version)
report('gi', False, gi_version)
report('gtk', False, gtk_version)
report('cairo', False, cairo_version)
report('markdown-it-py', False, module_version('markdown_it'))
report('PyYAML', False, module_version('yaml'))
report('matplotlib', False, module_version('matplotlib'))
report('poppler', True, poppler_version)
report('gstreamer', True, gstreamer_version)
raise SystemExit(1 if problems else 0)
'''


@dataclass
class Check:
    status: str
    name: str
    detail: str


@dataclass(frozen=True)
class InstallCommand:
    command: list
    optional: bool


def read_os_release(path=Path('/etc/os-release')):
    """Map the distribution IDs in os-release to a package-manager family."""
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None
    values = {}
    for line in text.splitlines():
        key, separator, value = line.partition('=')
        if separator:
            values[key.strip()] = value.strip().strip('"\'')
    identifiers = {values.get('ID', '').lower()}
    identifiers.update(values.get('ID_LIKE', '').lower().split())
    for family, names in (
            ('debian', {'debian', 'ubuntu', 'linuxmint', 'pop', 'raspbian', 'elementary', 'zorin'}),
            ('arch', {'arch', 'manjaro', 'endeavouros', 'garuda', 'cachyos'}),
            ('fedora', {'fedora', 'rhel', 'centos', 'rocky', 'almalinux'}),
            ('suse', {'opensuse', 'opensuse-leap', 'opensuse-tumbleweed', 'sles', 'suse'})):
        if identifiers & names:
            return family
    return None


def detect_family(target=sys.platform, environ=None):
    """Return the setup family for this platform, or None when unsupported."""
    environ = os.environ if environ is None else environ
    if target.startswith('win') or environ.get('MSYSTEM'):
        return 'msys2'
    if target == 'darwin':
        return 'macos'
    if target.startswith('linux'):
        return read_os_release()
    return None


def requires_root(family):
    return family in {'debian', 'arch', 'fedora', 'suse'}


def query_installed(family, packages):
    """Return the packages the system reports as already installed.

    Returns an empty set when the platform has no query tool, so setup installs
    everything it needs instead of assuming it is present.
    """
    query = QUERIES.get(family)
    if query is None or shutil.which(query[0]) is None:
        return set()
    installed = set()
    for package in packages:
        try:
            result = subprocess.run([*query, package], capture_output=True, text=True)
        except OSError:
            return installed
        if result.returncode:
            continue
        # dpkg also succeeds for removed packages that keep their config files.
        if family == 'debian' and 'install ok installed' not in result.stdout:
            continue
        installed.add(package)
    return installed


def install_commands(family, optional=True, root=False, installed=()):
    """Return the package-manager commands for packages that are still missing.

    ``installed`` names packages the system already provides; they are left out
    so setup reuses them. The required command comes first and must succeed. The
    optional command is best-effort, so a missing preview library cannot stop
    the setup.
    """
    packages = SYSTEM_PACKAGES.get(family)
    if packages is None:
        raise ValueError(f'Unsupported platform: {family}')
    installed = set(installed)
    installer = list(INSTALLERS[family])
    if requires_root(family) and not root:
        installer.insert(0, 'sudo')
    commands = []
    missing = [name for name in packages['required'] if name not in installed]
    if missing:
        commands.append(InstallCommand(installer + missing, optional=False))
    if optional:
        missing = [name for name in packages['optional'] if name not in installed]
        if missing:
            commands.append(InstallCommand(installer + missing, optional=True))
    return commands


def command_environment(family):
    env = dict(os.environ)
    if family == 'debian':
        env['DEBIAN_FRONTEND'] = 'noninteractive'
    elif family == 'macos':
        env['HOMEBREW_NO_AUTO_UPDATE'] = '1'
    return env


def venv_python(venv):
    folder, name = ('Scripts', 'python.exe') if os.name == 'nt' else ('bin', 'python')
    return Path(os.path.join(str(venv), folder, name))


def homebrew_python(brew='brew'):
    """The Homebrew Python that provides this checkout's PyGObject bindings."""
    try:
        dependencies = subprocess.run([brew, 'deps', 'pygobject3'], capture_output=True,
                                      text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        dependencies = []
    for dependency in [name for name in dependencies if name.startswith('python@')]:
        version = dependency.partition('@')[2]
        try:
            prefix = subprocess.run([brew, '--prefix', dependency], capture_output=True,
                                    text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            continue
        candidate = Path(prefix) / 'bin' / f'python{version}'
        if candidate.exists():
            return candidate
    return None


def format_command(command):
    return ' '.join(str(part) for part in command)


def run(command, env=None):
    print(f'==> {format_command(command)}', flush=True)
    try:
        return subprocess.run([str(part) for part in command], env=env)
    except OSError as error:
        print(f'Could not run {command[0]}: {error}', file=sys.stderr)
        return subprocess.CompletedProcess(command, 2)


def near_root_process():
    return hasattr(os, 'geteuid') and os.geteuid() == 0


def resolve_interpreter(arguments, family):
    """The interpreter used to create the virtual environment."""
    interpreter = Path(arguments.python).expanduser() if arguments.python else None
    if interpreter is None and family == 'macos':
        # Use the Homebrew Python that pygobject3 was built for, not an unrelated one.
        interpreter = homebrew_python()
    if interpreter is None:
        interpreter = Path(sys.executable)
    if not interpreter.exists():
        print(f'Python interpreter not found: {interpreter}', file=sys.stderr)
        return None
    version = interpreter_version(interpreter)
    if version is None or version < MINIMUM_PYTHON:
        required = f'{MINIMUM_PYTHON[0]}.{MINIMUM_PYTHON[1]}'
        found = 'an unknown version' if version is None else '.'.join(map(str, version))
        print(f'Python {required} or newer is required, but {interpreter} is {found}.',
              file=sys.stderr)
        return None
    return interpreter


def interpreter_version(python):
    result = subprocess.run([str(python), '-c',
                             'import sys; print("%d.%d.%d" % sys.version_info[:3])'],
                            capture_output=True, text=True)
    try:
        return tuple(int(part) for part in result.stdout.strip().split('.'))
    except ValueError:
        return None


def describe_python(python):
    result = subprocess.run([str(python), '-c', 'import platform, sys; '
                             'print(platform.python_implementation(), '
                             '"%d.%d.%d" % sys.version_info[:3])'],
                            capture_output=True, text=True)
    return result.stdout.strip() or str(python)


def probe(python):
    result = subprocess.run([str(python), '-c', PROBE], capture_output=True, text=True)
    checks = []
    for line in result.stdout.splitlines():
        status, _, rest = line.partition('\t')
        name, _, detail = rest.partition('\t')
        if status in {'ok', 'warn', 'fail'}:
            checks.append(Check(status, name, detail))
    return checks, result


def print_checks(checks):
    for check in checks:
        marker = {'ok': '[ok]  ', 'warn': '[warn]', 'fail': '[fail]'}[check.status]
        detail = f' {check.detail}' if check.detail else ''
        print(f'{marker} {check.name}{detail}')
    return not any(check.status == 'fail' for check in checks)


def setup(arguments):
    family = detect_family()
    print(f'Libre Vault setup: {platform.system()} {platform.release()}', flush=True)
    if family:
        print(f'Platform family: {family}', flush=True)

    failed = False
    if not arguments.skip_system:
        if family is None:
            print('Could not identify a supported package manager. Install GTK 3 and PyGObject '
                  'with your system tools, then run this script again with --skip-system.',
                  file=sys.stderr)
            return 2
        if family == 'msys2' and os.environ.get('MSYSTEM', 'UCRT64').upper() != 'UCRT64':
            print(f'MSYS2 environment {os.environ.get("MSYSTEM")} is not supported. Open the '
                  'UCRT64 terminal and run ./setup.sh there.', file=sys.stderr)
            return 2
        if family == 'macos' and shutil.which('brew') is None:
            print('Homebrew is required on macOS: https://brew.sh/', file=sys.stderr)
            return 2
        if requires_root(family) and not near_root_process() and shutil.which('sudo') is None:
            print('Installing system packages needs root. Re-run as root or install them '
                  f'manually:\n    {MANUAL_HINTS.get(family, "")}', file=sys.stderr)
            return 2
        packages = SYSTEM_PACKAGES[family]
        wanted = list(packages['required'])
        if not arguments.no_optional:
            wanted += packages['optional']
        installed = query_installed(family, wanted)
        missing = [name for name in wanted if name not in installed]
        if installed:
            print(f'==> Reusing {len(installed)} of {len(wanted)} installed system package(s)',
                  flush=True)
        if missing:
            print(f'==> Installing missing package(s): {", ".join(missing)}', flush=True)
        else:
            print('==> All required system packages are already installed', flush=True)
        commands = install_commands(family, optional=not arguments.no_optional,
                                    root=near_root_process(), installed=installed)
        env = command_environment(family)
        for step in commands:
            if arguments.dry_run:
                print(f'==> {format_command(step.command)}', flush=True)
                continue
            result = run(step.command, env=env)
            if result.returncode and not step.optional:
                print('Installing the required system packages failed. Install them manually:\n'
                      f'    {MANUAL_HINTS.get(family, "")}', file=sys.stderr)
                return result.returncode
            if result.returncode:
                print('[warn] Optional preview libraries were not installed; the editor still '
                      'works without them.', file=sys.stderr)

    if arguments.skip_venv:
        interpreter = resolve_interpreter(arguments, family)
        if interpreter is None:
            return 2
        print(f'==> Using {describe_python(interpreter)} at {interpreter}', flush=True)
        target = interpreter
    else:
        venv = Path(arguments.venv).expanduser()
        target = venv_python(venv)
        if not target.exists():
            interpreter = resolve_interpreter(arguments, family)
            if interpreter is None:
                return 2
            print(f'==> Using {describe_python(interpreter)} at {interpreter}', flush=True)
            command = [str(interpreter), '-m', 'venv', '--system-site-packages', str(venv)]
            if arguments.dry_run:
                print(f'==> {format_command(command)}', flush=True)
            elif run(command).returncode:
                print('Could not create the virtual environment. On Debian or Ubuntu install '
                      'python3-venv.', file=sys.stderr)
                return 1
        if not arguments.dry_run and not target.exists():
            print(f'Virtual environment interpreter is missing: {target}', file=sys.stderr)
            return 1
        print(f'==> Using virtual environment {venv}', flush=True)

    if not arguments.skip_python:
        requirements = [ROOT / 'requirements.txt']
        if arguments.with_build:
            requirements.append(ROOT / 'requirements-build.txt')
        for requirement in requirements:
            command = [str(target), '-m', 'pip', 'install', '--disable-pip-version-check',
                       '-r', str(requirement)]
            if arguments.dry_run:
                print(f'==> {format_command(command)}', flush=True)
                continue
            if run(command).returncode:
                print(f'Could not install {requirement.name}. On Linux, GTK and PyGObject must '
                      'come from the system package manager; see docs/platforms.md.',
                      file=sys.stderr)
                failed = True

    if arguments.dry_run:
        print('Dry run complete; nothing was changed.')
        return 0

    print('==> Checking imports', flush=True)
    checks, result = probe(target)
    worked = print_checks(checks) and result.returncode == 0
    sys.stdout.flush()
    if not worked or failed:
        print('\nSetup is incomplete. Fix the [fail] entries above, then run '
              './setup.sh --skip-system to retry without reinstalling system packages.',
              file=sys.stderr)
        if any(check.name == 'gtk' and check.status == 'fail' for check in checks):
            print('If GTK schemas are missing on macOS, run: '
                  'brew reinstall gtk+3 adwaita-icon-theme hicolor-icon-theme', file=sys.stderr)
        return 1
    print('\nAll required dependencies are installed.')
    if arguments.skip_venv:
        print('Start the editor with:  ./run.sh example-vault')
    else:
        activate = Path(venv).joinpath(('Scripts' if os.name == 'nt' else 'bin'), 'activate')
        print('Start the editor with:')
        print(f'    . {activate.as_posix()}')
        print('    ./run.sh example-vault')
        print('Or without activating the environment:')
        print(f'    {format_command([target, "-m", "librevault", "example-vault"])}')
    print('Run the tests with:     ./check.sh')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--skip-system', action='store_true',
                        help='Do not call the package manager, even for missing packages')
    parser.add_argument('--skip-python', action='store_true',
                        help='Do not install the Python requirements')
    parser.add_argument('--skip-venv', action='store_true',
                        help='Install Python requirements into --python instead of a venv')
    parser.add_argument('--no-optional', action='store_true',
                        help='Skip optional PDF and media preview libraries')
    parser.add_argument('--with-build', action='store_true',
                        help='Also install requirements-build.txt for PyInstaller builds')
    parser.add_argument('--venv', default=str(VENV), metavar='PATH',
                        help=f'Virtual environment to create or reuse (default: {VENV.name})')
    parser.add_argument('--python', metavar='PATH',
                        help='Interpreter used to create the venv')
    parser.add_argument('--check', action='store_true',
                        help='Only verify the current environment')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print the commands without running them')
    arguments = parser.parse_args(argv)

    if arguments.check:
        target = (Path(arguments.python).expanduser() if arguments.python
                  else venv_python(arguments.venv))
        if not target.exists():
            target = Path(sys.executable)
        checks, result = probe(target)
        worked = print_checks(checks) and result.returncode == 0
        if not worked:
            sys.stdout.flush()
            print('Run ./setup.sh to install the missing dependencies.', file=sys.stderr)
        return 0 if worked else 1
    return setup(arguments)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print('\nSetup cancelled.', file=sys.stderr)
        raise SystemExit(130)
