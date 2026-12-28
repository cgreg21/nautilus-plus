"""A « Taille réelle » column for the list view of Files: the size of the folders with all they contain.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
Measuring is long: it is only done while the column is shown, which is read from the widgets of Files. If a later version
changes them, the column stays empty and Files works as usual.
"""

import os
import sys

import gi

gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, GObject, Gtk, Nautilus  # noqa: E402

# The link leads back to the project. The status bar uses the same sizes.
TOOLS = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools')
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
from folder_sizes import sizes  # noqa: E402

LABEL, ATTRIBUTE = 'Taille réelle', 'nautilus_plus_size'
# After a change of folder or of view, in milliseconds.
PATIENCE = 200
# Characters that take no room, in the order that Files sorts them.
DIGITS = '\u200b\u200c\u200d\u2060'


def sortable(number, text):
    """Files sorts text, and « 2 Go » would come before « 30 Mo »: the number goes first, unseen."""
    return ''.join(DIGITS[number >> shift & 3] for shift in range(50, -1, -2)) + text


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


class Shown:
    """Whether the column is shown, and the files that were passed over while it was not."""

    def __init__(self):
        self.is_shown = False
        self.passed = {}
        self.waiting = 0
        self.handlers = {}

    def start(self):
        application = Gio.Application.get_default()
        application.connect('window-added', self.follow)
        application.connect('window-removed', self.later)
        for window in application.get_windows():
            self.follow(application, window)
        return GLib.SOURCE_REMOVE

    def follow(self, _application, window):
        if window.find_property('active-slot'):
            window.connect('notify::active-slot', self.later)
            self.later()

    def later(self, *_):
        if not self.waiting:
            self.waiting = GLib.timeout_add(PATIENCE, self.look)

    def look(self):
        self.waiting = 0
        slots = [window.get_property('active-slot') for window in Gio.Application.get_default().get_windows()
                 if window.find_property('active-slot')]
        slots = [slot for slot in slots if slot]
        views = [find(slot, lambda widget: isinstance(widget, Gtk.ColumnView)) for slot in slots]
        columns = [column for view in views if view for column in view.get_columns() if column.get_title() == LABEL]
        # The icon is the one of the button that changes the view.
        self.listen({**{slot: ('notify::icon-name', 'notify::location', 'notify::loading') for slot in slots},
                     **{column: ('notify::visible',) for column in columns}})
        self.is_shown = any(column.get_visible() for column in columns)

        places = [slot.get_property('location') for slot in slots]
        folders = [place.get_path() if place and place.has_uri_scheme('file') else None for place in places]
        # A list that Files makes up (search, recent files) has files from everywhere.
        if all(folders):
            inside = tuple(folder.rstrip('/') + '/' for folder in folders)
            sizes.keep('column', lambda path: path.startswith(inside))
            self.passed = {path: file for path, file in self.passed.items() if path.startswith(inside)}
        if not self.is_shown:
            sizes.keep('column', lambda path: False)
        else:
            passed, self.passed = self.passed, {}
            for file in passed.values():
                file.invalidate_extension_info()
        return GLib.SOURCE_REMOVE

    def listen(self, wanted):
        """Follows these objects, and lets go of the others: a closed tab must not stay in memory."""
        for source in [source for source in self.handlers if source not in wanted]:
            for handler in self.handlers.pop(source):
                source.disconnect(handler)
        for source, signals in wanted.items():
            if source not in self.handlers:
                self.handlers[source] = [source.connect(signal, self.later) for signal in signals]


class FolderSize(GObject.GObject, Nautilus.ColumnProvider, Nautilus.InfoProvider):
    def __init__(self):
        super().__init__()
        self.shown = Shown()
        # Once Files is ready, but before its first window.
        GLib.idle_add(self.shown.start, priority=GLib.PRIORITY_HIGH)

    def get_columns(self):
        return [Nautilus.Column(name='NautilusPlus::size', attribute=ATTRIBUTE, label=LABEL,
                                description='Taille des dossiers avec tout leur contenu', xalign=1)]

    def update_file_info(self, file):
        file.add_string_attribute(ATTRIBUTE, self.describe(file))

    def describe(self, file):
        path = file.get_location().get_path() if file.get_uri_scheme() == 'file' else None
        if not path:
            return ''
        if not self.shown.is_shown:
            self.shown.passed[path] = file
            return ''
        # A link takes no room: what it leads to is counted elsewhere.
        if os.path.islink(path):
            return ''
        if not file.is_directory():
            try:
                number = os.stat(path).st_size
            except OSError:
                return ''
            return sortable(number, GLib.format_size(number))
        before = sizes.known.get(path)

        def then():
            after = sizes.known[path]
            if not before or str(before) != str(after):
                # Files then asks again, and gets this size.
                file.invalidate_extension_info()

        size = sizes.get(path, 'column', then)
        return sortable(size.number, str(size)) if size else ''
