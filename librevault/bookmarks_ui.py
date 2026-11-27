"""GTK dialog for managing per-vault bookmarks."""
import gi

gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, Pango

from .widgets import ask_text, clear_children


class BookmarkManager(Gtk.Dialog):
    """Open, rename, reorder, or remove bookmarks for the current vault."""

    def __init__(self, owner):
        super().__init__(title='Bookmarks', transient_for=owner, modal=True)
        self.owner = owner
        self.set_destroy_with_parent(True)
        self.set_default_size(520, 420)
        self.add_button('Close', Gtk.ResponseType.CLOSE)
        self.connect('response', lambda *_: self.destroy())
        content = self.get_content_area()
        content.set_border_width(12)
        content.set_spacing(8)
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.list.set_activate_on_single_click(False)
        self.list.connect('row-activated', lambda *_: self.open_selected())
        self.list.connect('row-selected', lambda *_: self.update_buttons())
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(220)
        scroll.add(self.list)
        content.pack_start(scroll, True, True, 0)
        buttons = Gtk.Box(spacing=8)
        self.open_button = Gtk.Button(label='Open')
        self.rename_button = Gtk.Button(label='Rename')
        self.up_button = Gtk.Button(label='Up')
        self.down_button = Gtk.Button(label='Down')
        self.remove_button = Gtk.Button(label='Remove')
        self.open_button.connect('clicked', lambda *_: self.open_selected())
        self.rename_button.connect('clicked', lambda *_: self.rename_selected())
        self.up_button.connect('clicked', lambda *_: self.move_selected(-1))
        self.down_button.connect('clicked', lambda *_: self.move_selected(1))
        self.remove_button.connect('clicked', lambda *_: self.remove_selected())
        for button in (self.open_button, self.rename_button, self.up_button, self.down_button):
            buttons.pack_start(button, False, False, 0)
        buttons.pack_end(self.remove_button, False, False, 0)
        content.pack_start(buttons, False, False, 0)
        self.empty = Gtk.Label(label='No bookmarks yet.')
        self.empty.get_style_context().add_class('muted')
        self.list.set_placeholder(self.empty)
        self.empty.show()
        self.reload(0)
        self.show_all()

    def reload(self, select=0):
        if self.in_destruction():
            return
        clear_children(self.list)
        for index, bookmark in enumerate(self.owner.bookmark_items):
            row = Gtk.ListBoxRow()
            row.index = index
            row.title = bookmark.display_title()
            line = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title = Gtk.Label(label=bookmark.display_title(), xalign=0)
            title.set_ellipsize(Pango.EllipsizeMode.END)
            detail = Gtk.Label(label=bookmark.detail(), xalign=0)
            detail.set_ellipsize(Pango.EllipsizeMode.END)
            detail.get_style_context().add_class('muted')
            line.pack_start(title, False, False, 0)
            line.pack_start(detail, False, False, 0)
            row.add(line)
            row.get_accessible().set_name(f'{bookmark.display_title()}, {bookmark.detail()}')
            self.list.add(row)
        self.list.show_all()
        rows = self.list.get_children()
        if rows:
            self.list.select_row(rows[max(0, min(select, len(rows) - 1))])
        self.update_buttons()

    def update_buttons(self):
        row = self.list.get_selected_row()
        index = row.index if row is not None else None
        count = len(self.owner.bookmark_items)
        chosen = index is not None
        self.open_button.set_sensitive(chosen)
        self.rename_button.set_sensitive(chosen)
        self.remove_button.set_sensitive(chosen)
        self.up_button.set_sensitive(chosen and index > 0)
        self.down_button.set_sensitive(chosen and index < count - 1)

    def open_selected(self):
        row = self.list.get_selected_row()
        if row is None:
            return
        bookmark = self.owner.bookmark_items[row.index]
        self.destroy()
        self.owner.open_bookmark(bookmark)

    def rename_selected(self):
        row = self.list.get_selected_row()
        if row is None:
            return
        current = self.owner.bookmark_items[row.index]
        title = ask_text(self, 'Rename bookmark', 'Bookmark title', accept='Rename', text=current.display_title())
        if title is None:
            return
        self.owner.rename_bookmark(row.index, title)

    def move_selected(self, delta):
        row = self.list.get_selected_row()
        if row is None:
            return
        self.owner.move_bookmark(row.index, delta)

    def remove_selected(self):
        row = self.list.get_selected_row()
        if row is None:
            return
        self.owner.remove_bookmark_at(row.index)
