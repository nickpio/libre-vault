"""Small shared GTK factories and lifecycle helpers used by UI components."""
from gi.repository import GLib, Gtk


def scrolled(widget, width=None):
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.add(widget)
    if width:
        scroll.set_size_request(width, -1)
    return scroll


def clear_children(container):
    for child in container.get_children():
        child.destroy()


def cancel_source(owner, attr):
    source = getattr(owner, attr, None)
    if source is not None:
        GLib.source_remove(source)
        setattr(owner, attr, None)


def text_buffer(text):
    buffer = Gtk.TextBuffer()
    buffer.set_text(text)
    return buffer


def count_summary(text, lines):
    """Words, characters, and lines for the active note."""
    words = len(text.split())
    characters = len(text)

    def unit(count, singular, plural):
        return f'{count} {singular if count == 1 else plural}'

    return (f'{unit(words, "word", "words")} · '
            f'{unit(characters, "character", "characters")} · '
            f'{unit(lines, "line", "lines")}')


def ask_text(parent, title, message, accept='OK', text=''):
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, accept, Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    content = dialog.get_content_area()
    content.set_border_width(16)
    content.set_spacing(8)
    label = Gtk.Label(label=message, xalign=0)
    label.set_line_wrap(True)
    content.pack_start(label, False, False, 0)
    entry = Gtk.Entry(text=text)
    entry.set_activates_default(True)
    entry.set_width_chars(36)
    content.pack_start(entry, False, False, 0)
    dialog.show_all()
    entry.grab_focus()
    accepted = dialog.run() == Gtk.ResponseType.OK
    value = entry.get_text().strip()
    dialog.destroy()
    if not accepted:
        return None
    return value


def confirm(parent, text, accept='Replace'):
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION, text=text)
    dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, accept, Gtk.ResponseType.OK)
    accepted = dialog.run() == Gtk.ResponseType.OK
    dialog.destroy()
    return accepted
