"""Platform selection and package commands for the setup script."""
import os
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import setup


class PlatformFamilyTests(unittest.TestCase):
    def family(self, text):
        with TemporaryDirectory() as directory:
            release = Path(directory) / 'os-release'
            release.write_text(text, encoding='utf-8')
            return setup.read_os_release(release)

    def test_distribution_families(self):
        self.assertEqual(self.family('ID=ubuntu\nID_LIKE=debian\n'), 'debian')
        self.assertEqual(self.family('ID=linuxmint\nID_LIKE="ubuntu debian"\n'), 'debian')
        self.assertEqual(self.family('ID=manjaro\nID_LIKE=arch\n'), 'arch')
        self.assertEqual(self.family('ID="rocky"\nID_LIKE="rhel centos fedora"\n'), 'fedora')
        self.assertEqual(self.family('ID=opensuse-tumbleweed\nID_LIKE="opensuse suse"\n'), 'suse')

    def test_unknown_distribution_and_missing_file(self):
        self.assertIsNone(self.family('ID=gentoo\n'))
        self.assertIsNone(setup.read_os_release(Path('/nonexistent/os-release')))

    def test_platform_detection(self):
        with patch.object(setup, 'read_os_release', return_value='debian'):
            self.assertEqual(setup.detect_family('linux', {}), 'debian')
            self.assertEqual(setup.detect_family('linux', {'MSYSTEM': 'UCRT64'}), 'msys2')
        self.assertEqual(setup.detect_family('darwin', {}), 'macos')
        self.assertEqual(setup.detect_family('win32', {}), 'msys2')
        self.assertIsNone(setup.detect_family('freebsd', {}))


class InstallCommandTests(unittest.TestCase):
    def test_required_package_command_comes_first(self):
        commands = setup.install_commands('debian', optional=True, root=False)
        self.assertEqual(len(commands), 2)
        self.assertEqual(commands[0].command[:4], ['sudo', 'apt-get', 'install', '-y'])
        self.assertIn('gir1.2-gtk-3.0', commands[0].command)
        self.assertIn('gir1.2-poppler-0.18', commands[1].command)
        self.assertIn('sudo', commands[1].command)
        self.assertFalse(commands[0].optional)
        self.assertTrue(commands[1].optional)

    def test_root_does_not_prefix_sudo(self):
        for family in ('debian', 'arch', 'fedora', 'suse'):
            for step in setup.install_commands(family, optional=False, root=True):
                self.assertNotIn('sudo', step.command)

    def test_optional_packages_can_be_skipped(self):
        commands = setup.install_commands('arch', optional=False)
        self.assertEqual(len(commands), 1)
        self.assertIn('--needed', commands[0].command)
        self.assertIn('--noconfirm', commands[0].command)

    def test_macos_uses_homebrew(self):
        commands = setup.install_commands('macos', optional=True, root=True)
        self.assertEqual(commands[0].command[:3], ['brew', 'install', 'pygobject3'])
        self.assertIn('poppler', commands[1].command)

    def test_msys2_uses_ucrt64_packages(self):
        commands = setup.install_commands('msys2', optional=True)
        self.assertTrue(all(name.startswith('mingw-w64-ucrt-x86_64-')
                            for name in commands[0].command[4:]))

    def test_installed_packages_are_reused(self):
        packages = setup.SYSTEM_PACKAGES['debian']
        installed = set(packages['required']) - {'python3-venv'}
        commands = setup.install_commands('debian', optional=False, installed=installed)
        self.assertEqual(len(commands), 1)
        self.assertIn('python3-venv', commands[0].command)
        self.assertNotIn('python3-gi', commands[0].command)

    def test_satisfied_packages_need_no_command(self):
        packages = setup.SYSTEM_PACKAGES['arch']
        commands = setup.install_commands('arch', installed=packages['required']
                                          + packages['optional'])
        self.assertEqual(commands, [])

    def test_unsupported_family(self):
        with self.assertRaises(ValueError):
            setup.install_commands('plan9')


class PackageQueryTests(unittest.TestCase):
    def test_dpkg_needs_an_installed_status(self):
        def query(command, **_kwargs):
            status = ('install ok installed' if command[-1] == 'python3-gi'
                      else 'deinstall ok config-files')
            return SimpleNamespace(returncode=0, stdout=status, stderr='')

        with patch.object(setup.shutil, 'which', return_value='/usr/bin/dpkg-query'), \
                patch.object(setup.subprocess, 'run', side_effect=query):
            installed = setup.query_installed('debian', ['python3-gi', 'python3-venv'])
        self.assertEqual(installed, {'python3-gi'})

    def test_query_exit_status_marks_the_package(self):
        def query(command, **_kwargs):
            return SimpleNamespace(returncode=0 if command[-1] == 'gtk3' else 1,
                                   stdout='', stderr='')

        with patch.object(setup.shutil, 'which', return_value='/usr/bin/pacman'), \
                patch.object(setup.subprocess, 'run', side_effect=query):
            installed = setup.query_installed('arch', ['gtk3', 'poppler-glib'])
        self.assertEqual(installed, {'gtk3'})

    def test_missing_query_tool_installs_everything(self):
        with patch.object(setup.shutil, 'which', return_value=None):
            self.assertEqual(setup.query_installed('macos', ['gtk+3']), set())


class EnvironmentTests(unittest.TestCase):
    def test_venv_interpreter_path(self):
        with patch.object(setup.os, 'name', 'posix'):
            self.assertEqual(setup.venv_python(Path('/tmp/v')), Path('/tmp/v/bin/python'))
        with patch.object(setup.os, 'name', 'nt'):
            self.assertEqual(setup.venv_python(Path('C:/v')).as_posix(), 'C:/v/Scripts/python.exe')

    def test_interpreter_version(self):
        self.assertEqual(setup.interpreter_version(sys.executable), sys.version_info[:3])

    def test_old_interpreter_is_rejected(self):
        arguments = SimpleNamespace(python=str(Path(sys.executable)))
        with patch.object(setup, 'interpreter_version', return_value=(3, 9, 18)), \
                redirect_stderr(StringIO()):
            self.assertIsNone(setup.resolve_interpreter(arguments, 'linux'))

    def test_probe_reports_each_import(self):
        checks, result = setup.probe(sys.executable)
        by_name = {check.name: check for check in checks}
        self.assertEqual(by_name['python'].status, 'ok')
        self.assertIn('gtk', by_name)
        # Missing optional bindings warn; missing required bindings fail the run.
        self.assertEqual(result.returncode, 1 if by_name['gtk'].status == 'fail' else 0)
        self.assertNotIn(by_name['poppler'].status, {'fail'})

    def test_command_environment_is_non_interactive(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(setup.command_environment('debian')['DEBIAN_FRONTEND'],
                             'noninteractive')
            self.assertEqual(setup.command_environment('macos')['HOMEBREW_NO_AUTO_UPDATE'],
                             '1')
            self.assertNotIn('DEBIAN_FRONTEND', setup.command_environment('arch'))


if __name__ == '__main__':
    unittest.main()
