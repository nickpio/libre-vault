"""Workspace tab order, restoration, and animation lifecycle."""
from tests.gui_wait import wait_for_work
from pathlib import Path
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]

try:
    from librevault.app import Window
    from gi.repository import Gio, GLib, Gtk
    GTK_AVAILABLE = Gtk.init_check()[0]
except (ImportError, ValueError):
    GTK_AVAILABLE = False


@unittest.skipUnless(GTK_AVAILABLE, 'GTK display unavailable')
class TabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Gtk.Application(application_id='org.librevault.TabTests',
                                  flags=Gio.ApplicationFlags.NON_UNIQUE)
        cls.app.register(None)

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'A.md').write_text('Alpha')
        (self.root / 'B.md').write_text('Beta')
        (self.root / 'Map.canvas').write_text('{"nodes": [], "edges": []}')
        self.window = self.make_window()

    def make_window(self):
        window = Window(self.app, self.root, preferences_path=self.root / '.settings.json')
        wait_for_work(window)
        self.addCleanup(window.destroy)
        window.show_all()
        return window

    def settle(self, milliseconds=240):
        loop = GLib.MainLoop()
        GLib.timeout_add(milliseconds, lambda: (loop.quit(), False)[1])
        loop.run()

    def test_mixed_tabs_reorder_and_restore_without_changing_active_page(self):
        window = self.window
        alpha = window.open_note('A.md')
        beta = window.open_note('B.md')
        graph = window.show_graph_tab()
        bases = window.show_bases()
        canvas = window.open_canvas('Map.canvas')
        for page in (alpha, beta, graph, bases, canvas):
            self.assertTrue(window.tabs.get_tab_reorderable(page))
        window.tabs.reorder_child(canvas, 0)
        window.tabs.reorder_child(graph, 1)
        window.tabs.reorder_child(beta, 2)
        expected = [canvas, graph, beta, alpha, bases]
        self.assertEqual([window.tabs.get_nth_page(i) for i in range(5)], expected)
        self.assertIs(window.active_page(), canvas)
        saved = window.workspace_store.load(self.root)
        self.assertEqual(saved['tabs'], window.capture_workspace_state()['tabs'])
        window.destroy()
        restored = self.make_window()
        actual = restored.capture_workspace_state()
        self.assertEqual(actual['tabs'], saved['tabs'])
        self.assertEqual(actual['active'], saved['active'])
        for index in range(restored.tabs.get_n_pages()):
            self.assertTrue(restored.tabs.get_tab_reorderable(restored.tabs.get_nth_page(index)))

    def test_animation_settles_and_cancels_on_repeated_moves_and_close(self):
        window = self.window
        alpha = window.open_note('A.md')
        beta = window.open_note('B.md')
        self.settle()
        settings = window.tabs.get_settings()
        original = settings.get_property('gtk-enable-animations')
        self.addCleanup(settings.set_property, 'gtk-enable-animations', original)
        settings.set_property('gtk-enable-animations', True)
        label = window.tabs.get_tab_label(beta)
        window.tabs.reorder_child(beta, 0)
        self.assertLess(label.get_opacity(), 1.)
        self.settle(60)
        self.assertGreater(label.get_opacity(), .6)
        self.assertLess(label.get_opacity(), 1.)
        self.settle()
        self.assertEqual(label.get_opacity(), 1.)
        self.assertIsNone(window.tabs._animation)
        window.tabs.reorder_child(beta, 1)
        window.tabs.reorder_child(alpha, 1)
        self.assertEqual(label.get_opacity(), 1.)
        window.close_note(alpha)
        self.assertIsNone(window.tabs._animation)
        settings.set_property('gtk-enable-animations', False)
        alpha = window.open_note('A.md')
        window.tabs.reorder_child(alpha, 0)
        self.assertIsNone(window.tabs._animation)
        self.assertEqual(window.tabs.get_tab_label(alpha).get_opacity(), 1.)

    def test_dock_and_note_tab_headers_align_without_size_warnings(self):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), '--header-probe'],
            cwd=ROOT, capture_output=True, text=True, timeout=20)
        if result.returncode == 77:
            self.skipTest('GTK 3 and a display are required')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('for_size smaller than min-size', result.stderr)
        self.assertNotIn('Gtk-WARNING', result.stderr)
        self.assertIn('Header probe passed', result.stdout)


def _header_probe():
    try:
        import gi
        gi.require_version('Gtk', '3.0')
        from gi.repository import Gio, GLib, Gtk
    except (ImportError, ValueError):
        return 77
    if not Gtk.init_check()[0]:
        return 77

    sys.path.insert(0, str(ROOT))
    from librevault.app import Window

    def drain():
        context = GLib.MainContext.default()
        for _ in range(1000):
            if not context.pending():
                return
            context.iteration(False)

    def current_page(notebook):
        return notebook.get_nth_page(notebook.get_current_page())

    def wait_for_layout(*notebooks, timeout=5):
        # A page opened moments ago keeps GTK's placeholder allocation (-1, -1, 1, 1)
        # until the next frame's layout pass. An empty event queue does not mean that
        # frame has run (on Xvfb it often has not), so wait for real allocations.
        deadline = time.monotonic() + timeout
        context = GLib.MainContext.default()
        while time.monotonic() < deadline:
            drain()
            pages = [current_page(notebook) for notebook in notebooks]
            if all(page is not None and page.get_mapped() and page.get_allocated_width() > 1
                   and page.get_allocation().y >= 0 for page in pages):
                return True
            GLib.timeout_add(10, lambda: False)
            context.iteration(True)
        return False

    def header_height(notebook):
        page = current_page(notebook)
        return page.get_allocation().y - notebook.get_allocation().y - page.get_border_width()

    app = Gtk.Application(application_id='org.librevault.TabHeaderProbe',
                          flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    with TemporaryDirectory(prefix='librevault-tab-header-') as directory:
        root = Path(directory)
        (root / 'A.md').write_text('Alpha')
        (root / 'B.md').write_text('Beta')
        window = Window(app, root, preferences_path=root / '.settings.json')
        window.set_accept_focus(False)
        window.set_focus_on_map(False)
        window.show_all()
        wait_for_work(window)
        window.open_note('A.md')
        window.open_note('B.md')
        wait_for_work(window)
        if not wait_for_layout(window.left_dock, window.tabs, window.right_dock):
            print('Tab pages were never allocated', file=sys.stderr)
            window.destroy()
            drain()
            return 1
        left_h = header_height(window.left_dock)
        tabs_h = header_height(window.tabs)
        right_h = header_height(window.right_dock)
        if not (left_h == tabs_h == right_h):
            print(f'Misaligned headers: left={left_h} tabs={tabs_h} right={right_h}', file=sys.stderr)
            window.destroy()
            drain()
            return 1
        window.left_dock.set_current_page(1)
        drain()
        window.set_tab_mode('stacked')
        drain()
        window.set_tab_mode('tabs')
        drain()
        window.destroy()
        drain()
    print('Header probe passed')
    return 0


if __name__ == '__main__':
    if '--header-probe' in sys.argv:
        raise SystemExit(_header_probe())
    unittest.main()
