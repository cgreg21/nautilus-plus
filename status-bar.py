"""A status bar under the files: how many there are or what is selected, with the real size of the
folders, the Git repository, and the free space.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
Files offers nothing for this to its extensions: its own widgets are read here, by the names it gives them. If a later
version renames them, the bar is missing or incomplete and Files works as usual.
"""

import json
import os
import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

# Many changes in a row (a long copy, a folder being read) update the bar once, in milliseconds.
PATIENCE = 100
# The state of the repository takes longer to find: it waits longer too.
GIT_PATIENCE = 400
# The link leads back to the project.
TOOLS = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools')
GIT = os.path.join(TOOLS, 'git_state.py')
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
from folder_sizes import sizes  # noqa: E402

FREE, SIZE = 'filesystem::free', 'filesystem::size'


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


def count(number):
    return 'Aucun élément' if number == 0 else '1 élément' if number == 1 else f'{number:n} éléments'


def in_repository(path):
    while not os.path.lexists(os.path.join(path, '.git')):
        if path == os.path.dirname(path):
            return False
        path = os.path.dirname(path)
    return True


class StatusBar:
    """The bar of one window. It follows the open tab."""

    def __init__(self, window, toolbar):
        self.window = window
        self.slot = self.model = self.bubble = None
        self.handlers = []
        self.waiting = self.git_waiting = 0
        self.asked = self.git_asked = None
        self.git_path = None

        self.left = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.git = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, visible=False)
        self.right = Gtk.Label(xalign=1, css_classes=['dim-label', 'numeric'])
        box = Gtk.Box(spacing=18, margin_start=12, margin_end=12, margin_top=5, margin_bottom=5,
                      css_classes=['caption'])
        box.append(self.left)
        box.append(self.git)
        box.append(self.right)
        toolbar.add_bottom_bar(box)

        window.connect('notify::active-slot', self.on_tab)
        # A commit may have been made in another window.
        window.connect('notify::is-active', self.later_git)
        window.connect('destroy', self.on_destroy)
        self.on_tab()

    def on_tab(self, *_):
        self.release()
        self.slot = self.window.get_property('active-slot')
        if self.slot:
            # The icon is the one of the button that changes the view.
            self.listen(self.slot, 'notify::location', 'notify::loading', 'notify::icon-name')
            self.listen(self.slot, 'notify::location', 'notify::loading', then=self.later_git)
            self.later()
            self.later_git()

    def on_destroy(self, _window):
        self.release()
        self.window = None

    def listen(self, source, *signals, then=None):
        self.handlers += [(source, source.connect(signal, then or self.later)) for signal in signals]

    def release(self):
        for source, handler in self.handlers:
            source.disconnect(handler)
        self.handlers = []
        self.slot = self.model = self.bubble = None
        sizes.keep(self, lambda path: False)
        if self.asked:
            self.asked.cancel()
            self.asked = None
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0
        if self.git_asked:
            self.git_asked.cancel()
            self.git_asked = None
        if self.git_waiting:
            GLib.source_remove(self.git_waiting)
            self.git_waiting = 0

    def later(self, *_):
        if not self.waiting:
            self.waiting = GLib.timeout_add(PATIENCE, self.update)

    def update(self):
        self.waiting = 0
        self.follow_view()
        self.show_files()
        self.ask_space()
        return GLib.SOURCE_REMOVE

    def follow_view(self):
        """Files changes the list when it goes from the grid to the list view, and may do so between folders."""
        view = find(self.slot, lambda widget: isinstance(widget, (Gtk.GridView, Gtk.ColumnView, Gtk.ListView)))
        # An empty list counts as false: it is only compared with None.
        model = view.get_model() if view else None
        if model != self.model:
            self.forget(self.model)
            self.model = model
            if model is not None:
                self.listen(model, 'items-changed', 'selection-changed')
                self.listen(model, 'items-changed', then=self.later_git)
        bubble = find(self.slot, lambda widget: GObject.type_name(widget) == 'NautilusFloatingBar')
        if bubble != self.bubble:
            for one in (self.bubble, *self.bubble_labels()):
                self.forget(one)
            self.bubble = bubble
            if bubble:
                self.listen(bubble, 'notify::show-spinner')
                for label in self.bubble_labels():
                    self.listen(label, 'notify::label')

    def forget(self, source):
        for one, handler in self.handlers:
            if one == source:
                one.disconnect(handler)
        self.handlers = [pair for pair in self.handlers if pair[0] != source]

    def bubble_labels(self):
        """The text and its details: Files writes them there, and does not let its own properties be read."""
        box = find(self.bubble, lambda widget: isinstance(widget, Gtk.Label)) if self.bubble else None
        return [widget for widget in box.get_parent() if isinstance(widget, Gtk.Label)] if box else []

    def show_files(self):
        """What Files says of the selection in its bubble, or the number of files without a selection."""
        if self.model is None:
            self.left.set_label('')
            return
        text = ''
        if self.bubble:
            busy = self.bubble.get_property('show-spinner')
            # The bar says it already: the bubble only stays for what is under way, such as reading a folder.
            self.bubble.set_opacity(1 if busy else 0)
            if not busy and not self.model.get_selection().is_empty():
                text = ' '.join(filter(None, (label.get_label() for label in self.bubble_labels())))
                if text:
                    text = ' · '.join(filter(None, (text, self.selected_size())))
        if not text:
            sizes.keep(self, lambda path: False)
        self.left.set_label(text or count(self.model.get_n_items()))

    def selected_size(self):
        """Files counts what a folder contains, but does not add up its size."""
        selection = self.model.get_selection()
        files = [self.file(selection.get_nth(number)) for number in range(selection.get_size())]
        if not any(file and file.is_directory() for file in files):
            sizes.keep(self, lambda path: False)
            return ''
        paths = {file.get_location().get_path(): file.is_directory() for file in files
                 if file and file.get_uri_scheme() == 'file'}
        # A link takes no room: what it leads to is counted elsewhere.
        folders = [path for path, is_folder in paths.items() if is_folder and path and not os.path.islink(path)]
        sizes.keep(self, folders.__contains__)
        if not folders or len(paths) < len(files):
            return ''
        found = [sizes.get(path, self, self.later) for path in folders]
        if None in found:
            return 'calcul de la taille…'
        if len(files) == 1:
            return str(found[0])
        total = sum(size.number for size in found)
        for path in paths.keys() - folders:
            try:
                total += os.lstat(path).st_size
            except OSError:  # Gone since then.
                pass
        partial = '≥ ' if any(size.is_partial for size in found) else ''
        return f'{partial}{GLib.format_size(total)} au total'

    def file(self, position):
        # In the list view, a folder can be unfolded: the file is one level down.
        item = self.model.get_item(position)
        if isinstance(item, Gtk.TreeListRow):
            item = item.get_item()
        try:
            return item.get_property('file')
        except (AttributeError, TypeError):  # Gone since then, or a later version of Files.
            return None

    def ask_space(self):
        if self.asked:
            self.asked.cancel()
        location = self.slot.get_property('location')
        if not location:
            self.right.set_label('')
            return
        self.asked = Gio.Cancellable()
        location.query_filesystem_info_async(f'{FREE},{SIZE}', GLib.PRIORITY_LOW, self.asked, self.show_space)

    def show_space(self, location, result):
        try:
            space = location.query_filesystem_info_finish(result)
        except GLib.Error as error:
            if not error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                self.right.set_label('')
            return
        free, size = (space.get_attribute_uint64(name) for name in (FREE, SIZE))
        # A place that Files makes up (search, recent files) has no size.
        self.right.set_label(f'{GLib.format_size(free)} libres sur {GLib.format_size(size)}' if size else '')

    def later_git(self, *_):
        if self.slot and not self.git_waiting:
            self.git_waiting = GLib.timeout_add(GIT_PATIENCE, self.ask_git)

    def ask_git(self):
        self.git_waiting = 0
        if self.git_asked:
            self.git_asked.cancel()
            self.git_asked = None
        location = self.slot.get_property('location')
        path = location.get_path() if location and location.has_uri_scheme('file') else None
        # What is said of another folder does not stay while Git answers.
        if path != self.git_path:
            self.git.set_visible(False)
        self.git_path = path
        if not path or not in_repository(path):
            self.git.set_visible(False)
            return GLib.SOURCE_REMOVE
        self.git_asked = Gio.Cancellable()
        process = Gio.Subprocess.new(['/usr/bin/python3', GIT, path], Gio.SubprocessFlags.STDOUT_PIPE)
        process.communicate_utf8_async(None, self.git_asked, self.show_git)
        return GLib.SOURCE_REMOVE

    def show_git(self, process, result):
        try:
            state = json.loads(process.communicate_utf8_finish(result)[1])
        except GLib.Error as error:
            if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                return
            state = {}
        except ValueError:
            state = {}
        self.git.set_label(state.get('summary', ''))
        self.git.set_tooltip_text('\n'.join(filter(None, (state.get('root'), state.get('commit')))))
        self.git.set_visible(bool(state.get('summary')))


def follow(_application, window):
    tabs = find(window, lambda widget: isinstance(widget, Adw.TabView))
    toolbar = tabs.get_ancestor(Adw.ToolbarView) if tabs else None
    if toolbar and window.find_property('active-slot'):
        StatusBar(window, toolbar)
    elif GObject.type_name(window) == 'NautilusWindow':
        print('nautilus-plus: no status bar, the window of Files has changed', file=sys.stderr)


def start():
    application = Gio.Application.get_default()
    application.connect('window-added', follow)
    for window in application.get_windows():
        follow(application, window)
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
