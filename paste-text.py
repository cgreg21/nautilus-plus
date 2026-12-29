"""Ctrl+V and « Coller le texte en fichier » in the menu of the open folder: the copied text becomes a file.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
Files already pastes files, and makes a file of a copied image: nothing changes for them. With a text, it does nothing.
The name is asked before anything is written, and a file that exists is never replaced.
Files offers nothing to its extensions for the key and for the selection: its own widgets are used here, by the names it
gives them. If a later version renames them, the entry of the menu still works.
"""

import json
import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('Pango', '1.0')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Nautilus, Pango  # noqa: E402

# There is no folder to write to there.
LISTS = ('trash', 'recent', 'starred', 'x-network-view', 'x-nautilus-search', 'burn')
NAME = 'Texte collé'
# What is shown of the text, in lines and in characters.
LINES, WIDTH = 6, 400
# How long the new file may take to appear, in tenths of a second. Later, it is not selected.
PATIENCE = 30
# How many names are tried when the file exists.
TRIES = 100


def find(widget, match):
    """The first widget that matches, among this one and those it contains."""
    if match(widget):
        return widget
    child = widget.get_first_child()
    while child:
        found = find(child, match)
        if found:
            return found
        child = child.get_next_sibling()
    return None


def clipboard():
    return Gdk.Display.get_default().get_clipboard()


def has(*types):
    formats = clipboard().get_formats()
    return any(formats.contain_gtype(one) for one in types)


def has_text():
    """Copied files are also a text, their names: they stay files."""
    return has(GObject.TYPE_STRING) and not has(Gdk.FileList, Gio.File)


def can_paste(folder):
    return folder.get_uri_scheme() not in LISTS and folder.can_write()


def ending(text):
    """What the text looks like, when there is no doubt."""
    start = text.lstrip()[:200].lower()
    if start.startswith(('<!doctype html', '<html')):
        return '.html'
    if start.startswith('<svg') or start.startswith('<?xml'):
        return '.svg' if '<svg' in start else '.xml'
    if start.startswith('#!'):
        return '.py' if 'python' in start.partition('\n')[0] else '.sh'
    if start.startswith(('{', '[')):
        try:
            json.loads(text)
            return '.json'
        except ValueError:
            pass
    return '.txt'


def say(window, title):
    overlay = find(window, lambda widget: isinstance(widget, Adw.ToastOverlay))
    if overlay:
        overlay.add_toast(Adw.Toast(title=title, timeout=4, use_markup=False))


class Paste:
    """One text: its name is asked, the file is written, then selected."""

    def __init__(self, window, folder):
        self.window = window
        self.folder = Gio.File.new_for_uri(folder)
        clipboard().read_text_async(None, self.on_text)

    def on_text(self, board, result):
        try:
            self.text = board.read_text_finish(result)
        except GLib.Error as error:
            print(f'nautilus-plus: the text cannot be read: {error.message}', file=sys.stderr)
            self.text = None
        if not self.text:
            say(self.window, 'Le texte copié est vide ou illisible')
            return
        self.ask()

    def ask(self):
        lines = self.text.splitlines()
        shown = '\n'.join(lines[:LINES])[:WIDTH]
        if len(shown) < len(self.text.rstrip()):
            shown += '…'
        preview = Gtk.Label(label=shown, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=LINES,
                            ellipsize=Pango.EllipsizeMode.END, css_classes=['dim-label', 'monospace', 'caption'])
        self.entry = Gtk.Entry(text=NAME + ending(self.text), activates_default=True)
        self.entry.connect('changed', self.on_name)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(self.entry)
        box.append(preview)
        count = '1 ligne' if len(lines) == 1 else f'{len(lines):n} lignes'
        self.dialog = Adw.AlertDialog(heading='Coller le texte en fichier', extra_child=box, focus_widget=self.entry,
                                      body=f'{count}, dans « {self.folder_name()} »')
        self.dialog.add_response('cancel', 'Annuler')
        self.dialog.add_response('create', 'Créer')
        self.dialog.set_response_appearance('create', Adw.ResponseAppearance.SUGGESTED)
        self.dialog.set_default_response('create')
        self.dialog.set_close_response('cancel')
        self.dialog.connect('response::create', lambda *_: self.create(self.entry.get_text().strip(), 1))
        self.dialog.present(self.window)
        # The dot and what follows stay when another name is typed.
        GLib.idle_add(lambda: self.entry.select_region(0, len(NAME)))

    def folder_name(self):
        if self.folder.get_path() == GLib.get_home_dir():
            return 'Dossier personnel'
        return GLib.filename_display_name(self.folder.get_basename() or self.folder.get_uri())

    def on_name(self, entry):
        name = entry.get_text().strip()
        self.dialog.set_response_enabled('create', bool(name) and '/' not in name and name not in ('.', '..'))

    # The file

    def create(self, name, number):
        stem, dot, end = name.rpartition('.')
        # « .bashrc » and « notes » have no ending.
        stem, end = (stem, dot + end) if stem else (name, '')
        self.name = name if number == 1 else f'{stem} ({number}){end}'
        file = self.folder.get_child(self.name)
        file.create_async(Gio.FileCreateFlags.NONE, GLib.PRIORITY_DEFAULT, None, self.on_created, name, number)

    def on_created(self, file, result, name, number):
        try:
            stream = file.create_finish(result)
        except GLib.Error as error:
            if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.EXISTS) and number < TRIES:
                self.create(name, number + 1)
            else:
                self.fail(error)
            return
        self.write(file, stream, GLib.Bytes.new(self.text.encode()))

    def write(self, file, stream, left):
        def on_written(_stream, result):
            try:
                rest = left.get_size() - stream.write_bytes_finish(result)
                if rest:
                    self.write(file, stream, left.new_from_bytes(left.get_size() - rest, rest))
                else:
                    stream.close_async(GLib.PRIORITY_DEFAULT, None, on_closed)
            except GLib.Error as error:
                self.undo(file, error)

        def on_closed(_stream, result):
            try:
                stream.close_finish(result)
            except GLib.Error as error:  # A full disk or a server may say so only now.
                self.undo(file, error)
                return
            if self.name != self.entry.get_text().strip():
                say(self.window, f'Ce nom était pris : créé sous le nom « {self.name} »')
            self.tries = 0
            GLib.timeout_add(100, self.select)

        stream.write_bytes_async(left, GLib.PRIORITY_DEFAULT, None, on_written)

    def undo(self, file, error):
        """The half of a text is worse than none."""
        file.delete_async(GLib.PRIORITY_DEFAULT, None, None)
        self.fail(error)

    def fail(self, error):
        # The message says the whole path first, and the reason last: a toast has no room for both.
        reason = error.message.rpartition('\xa0:')[2].strip()
        say(self.window, f'Le fichier n’est pas créé : {reason}')

    def select(self):
        self.tries += 1
        slot = self.window.get_property('active-slot') if self.window.get_mapped() else None
        location = slot.get_property('location') if slot else None
        if self.tries > PATIENCE or not location or not location.equal(self.folder):
            return GLib.SOURCE_REMOVE
        view = find(slot, lambda widget: isinstance(widget, (Gtk.GridView, Gtk.ColumnView)))
        model = view.get_model() if view else None
        for place in range(model.get_n_items() if model else 0):
            item = model.get_item(place)
            item = item.get_item() if isinstance(item, Gtk.TreeListRow) else item
            file = item.get_property('file') if item and item.find_property('file') else None
            if file and file.get_name() == self.name:
                flags = Gtk.ListScrollFlags.SELECT | Gtk.ListScrollFlags.FOCUS
                view.scroll_to(place, *([None] if isinstance(view, Gtk.ColumnView) else []), flags, None)
                return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE


class PasteTextMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_background_items(self, folder):
        if not has_text() or not can_paste(folder):
            return []
        item = Nautilus.MenuItem(name='PasteText::Open', label='Coller le texte en fichier…')
        item.connect('activate', self.paste, folder.get_uri())
        return [item]

    def paste(self, _item, uri):
        Paste(Gio.Application.get_default().get_active_window(), uri)


class Key:
    """Ctrl+V in all the windows, and the menu when the clipboard changes."""

    def __init__(self):
        self.had_text = has_text()
        clipboard().connect('changed', self.on_copy)
        self.application = Gio.Application.get_default()
        self.application.connect('window-added', self.follow)
        for window in self.application.get_windows():
            self.follow(self.application, window)

    def follow(self, _application, window):
        if not window.find_property('active-slot'):
            return
        # Before Files, whose own Ctrl+V does nothing with a text.
        controller = Gtk.ShortcutController(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        controller.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string('<Control>v'),
                                             action=Gtk.CallbackAction.new(self.on_key)))
        window.add_controller(controller)

    @staticmethod
    def folder_of(window):
        slot = window.get_property('active-slot')
        location = slot.get_property('location') if slot else None
        return Nautilus.FileInfo.create_for_uri(location.get_uri()) if location else None

    def on_key(self, window, *_):
        focus = window.get_focus()
        # Not in a text field, nor behind a dialog or a menu.
        if (isinstance(focus, Gtk.Editable) or window.get_visible_dialog()
                or focus and focus.get_ancestor(Gtk.Popover) or not has_text() or has(Gdk.Texture)):
            return False
        folder = self.folder_of(window)
        if not folder or not can_paste(folder):
            return False
        Paste(window, folder.get_uri())
        return True

    def on_copy(self, _clipboard):
        """Files makes its menu again when its folder changes, not when something is copied: a note on the folder, that
        nothing shows, tells it. The tabs behind make theirs when they are shown."""
        if has_text() == self.had_text:
            return
        self.had_text = has_text()
        for window in self.application.get_windows():
            folder = self.folder_of(window) if window.find_property('active-slot') else None
            if folder:
                folder.add_string_attribute('nautilus-plus-paste-text', str(self.had_text))


def start():
    global key
    key = Key()
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
