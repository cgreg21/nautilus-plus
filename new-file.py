"""« Nouveau fichier vide » in the menu of the open folder: creates the file, then asks for its name.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
Files can create an empty file, but from a submenu and without asking for a name. Its own actions are used here, by the
names it gives them: it selects the file, scrolls to it and checks the name. Ctrl+Z only undoes the last step, the name.
If a later version renames them, the entry does nothing and Files works as usual.
"""

import sys

import gi

gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, GObject, Gtk, Nautilus  # noqa: E402

CREATE, RENAME = 'view.template-empty', 'view.rename'
# How long the new file may take to appear, in milliseconds. Later, it keeps the name that Files gave it.
PATIENCE = 3000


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


class NewFile:
    """One creation: Files selects the file once it is there, and it can be renamed."""

    def __init__(self, view):
        self.view = view
        self.model = find(view, lambda widget: isinstance(widget, (Gtk.GridView, Gtk.ColumnView))).get_model()
        self.model.unselect_all()
        self.handler = self.model.connect('selection-changed', self.on_selection)
        self.waiting = GLib.timeout_add(PATIENCE, self.give_up)
        if not view.activate_action(CREATE, None):
            print('nautilus-plus: no new file, the actions of Files have changed', file=sys.stderr)

    def on_selection(self, *_):
        if self.model.get_selection().get_size() == 1:
            GLib.source_remove(self.waiting)
            self.give_up()
            # Once Files knows of the selection too, and has scrolled to the file.
            GLib.timeout_add(100, self.rename)

    def give_up(self):
        self.model.disconnect(self.handler)
        return GLib.SOURCE_REMOVE

    def rename(self):
        self.view.activate_action(RENAME, None)
        return GLib.SOURCE_REMOVE


class NewFileMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_background_items(self, folder):
        if folder.get_uri_scheme() != 'file' or not folder.can_write():
            return []
        item = Nautilus.MenuItem(name='NewFile::Open', label='Nouveau fichier vide')
        item.connect('activate', self.create)
        return [item]

    def create(self, _item):
        window = Gio.Application.get_default().get_active_window()
        slot = window.get_property('active-slot')
        NewFile(find(slot, lambda widget: GObject.type_name(widget) == 'NautilusFilesView'))
