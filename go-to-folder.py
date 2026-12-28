"""« Aller à un dossier » in the main menu of Files: a few letters, and the folders that are used the most.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
A folder counts once it has been shown for a moment, and counts less as the weeks go by. The bookmarks, the usual
folders and the folders inside all of these are proposed too, so that the list is useful from the first day.
shortcuts.py gives it a shortcut, Ctrl+G. The list of the visits stays on this computer.
Files offers nothing for this to its extensions: its own widgets are read here, by the names it gives them. If a later
version renames them, the entry is missing and Files works as usual.
"""

import json
import math
import os
import sys
import time
import unicodedata

import gi

gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('Pango', '1.0')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

VISITS = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'folder-visits.json')
BOOKMARKS = os.path.join(GLib.get_user_config_dir(), 'gtk-3.0', 'bookmarks')
GO = 'nautilus-plus-go-to-folder'
HOME = GLib.get_home_dir()
# The other places of Files are one click away, and the results of a search are not a folder.
IGNORED = ('trash', 'recent', 'starred', 'x-network-view', 'x-nautilus-search')
# In milliseconds: a folder that is only crossed does not count.
STAY = 1500
# In seconds. A folder counts once in ten minutes, and half as much after a month.
AGAIN = 600
MONTH = 30 * 24 * 3600
KEPT = 300
SHOWN = 40
# The folders whose content is proposed, and how much of it.
PARENTS = 40
CHILDREN = 500
# The link leads back to the project.
TOOLS = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools')
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
from main_menu import add_entry  # noqa: E402


def simple(text):
    """In lower case, without accents."""
    return ''.join(letter for letter in unicodedata.normalize('NFD', text.casefold())
                   if not unicodedata.combining(letter))


def path_of(file):
    """As it is shown: the home folder is « ~ »."""
    path = file.get_path() if file.is_native() else None
    if path is None:
        return file.get_parse_name()
    if path == HOME:
        return '~'
    return f'~{path[len(HOME):]}' if path.startswith(HOME.rstrip('/') + '/') else path


class Folder:
    """A folder to propose."""

    def __init__(self, uri, points=0.0, label=None, is_visited=False):
        self.file = Gio.File.new_for_uri(uri)
        self.points = points
        self.is_visited = is_visited
        self.path = GLib.filename_display_name(path_of(self.file))
        self.name = label or GLib.filename_display_name(self.file.get_basename() or uri)
        self.words = simple(f'{self.path} {self.name}')
        self.simple_name = simple(self.name)

    def value(self, words):
        """How well the folder answers, or None. All the words must be there, best of all in its name."""
        if not all(word in self.words for word in words):
            return None
        best = -2
        for word in words:
            place = self.simple_name.find(word)
            while place >= 0:
                is_start = place == 0 or not self.simple_name[place - 1].isalnum()
                best = max(best, 3 if place == 0 else 2 if is_start else 1)
                place = self.simple_name.find(word, place + 1)
        return best + math.log2(1 + self.points)


class Visits:
    """The folders that were shown, and since when."""

    def __init__(self):
        self.known = {}
        self.waiting = {}
        try:
            with open(VISITS, encoding='utf-8') as file:
                self.known = {uri: (float(points), float(last)) for uri, (points, last) in json.load(file).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f'nautilus-plus: no visited folder is known, as {VISITS} cannot be read: {error}', file=sys.stderr)
        application = Gio.Application.get_default()
        application.connect('window-added', self.follow)
        for window in application.get_windows():
            self.follow(application, window)

    def follow(self, _application, window):
        if GObject.type_name(window) != 'NautilusWindow' or not window.find_property('active-slot'):
            return
        action = Gio.SimpleAction.new(GO, None)
        action.connect('activate', lambda *_: Chooser(self, window))
        window.add_action(action)
        if not add_entry(window, 'Aller à un dossier…', f'win.{GO}'):
            print('nautilus-plus: no entry to go to a folder, the menu of Files has changed', file=sys.stderr)
        followed = set()

        def on_tab(*_):
            slot = window.get_property('active-slot')
            if slot and slot not in followed:
                followed.add(slot)
                slot.connect('notify::location', lambda *_: self.later(window))
                slot.connect('destroy', followed.discard)
            self.later(window)

        window.connect('notify::active-slot', on_tab)
        window.connect('destroy', self.release)
        on_tab()

    def release(self, window):
        if window in self.waiting:
            GLib.source_remove(self.waiting.pop(window))

    def later(self, window):
        self.release(window)
        self.waiting[window] = GLib.timeout_add(STAY, self.on_stay, window)

    def on_stay(self, window):
        del self.waiting[window]
        slot = window.get_property('active-slot')
        location = slot.get_property('location') if slot else None
        if location and location.get_uri_scheme() not in IGNORED and location.get_path() != HOME:
            self.add(location.get_uri())
        return GLib.SOURCE_REMOVE

    @staticmethod
    def worth(points, last, now):
        return points * 0.5 ** (max(0, now - last) / MONTH)

    def add(self, uri):
        now = time.time()
        points, last = self.known.get(uri, (0, 0))
        points = self.worth(points, last, now)
        self.known[uri] = (points if 0 <= now - last < AGAIN else points + 1, now)
        if len(self.known) > KEPT:
            order = sorted(self.known.keys() - {uri}, key=lambda one: self.worth(*self.known[one], now), reverse=True)
            # The one that was just opened always stays.
            self.known = {one: self.known[one] for one in {uri, *order[:KEPT - 1]}}
        self.save()

    def forget(self, uri):
        if self.known.pop(uri, None):
            self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(VISITS), exist_ok=True)
            text = json.dumps({uri: [round(points, 3), round(last)] for uri, (points, last) in self.known.items()},
                              ensure_ascii=False, indent=1)
            # The names of the folders are nobody else's business.
            GLib.file_set_contents_full(VISITS, text.encode(), GLib.FileSetContentsFlags.CONSISTENT, 0o600)
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the visited folders are not saved: {error}', file=sys.stderr)

    def folders(self):
        """What to propose, by address, before looking inside."""
        now = time.time()
        folders = {uri: Folder(uri, self.worth(*visit, now), is_visited=True) for uri, visit in self.known.items()}
        for uri, label, points in [*bookmarks(), *usual()]:
            if uri not in folders:
                folders[uri] = Folder(uri, points, label)
            elif label:
                folders[uri] = Folder(uri, folders[uri].points + points, label, True)
        return folders


def bookmarks():
    try:
        with open(BOOKMARKS, encoding='utf-8') as file:
            lines = file.read().splitlines()
    except (OSError, ValueError):
        return
    for line in lines:
        uri, _space, label = line.strip().partition(' ')
        if '://' in uri and Gio.File.new_for_uri(uri).get_path() != HOME:
            # Files writes the addresses in one way, the file of the bookmarks may have another.
            yield Gio.File.new_for_uri(uri).get_uri(), label or None, 0.5


def usual():
    for number in range(GLib.UserDirectory.N_DIRECTORIES):
        path = GLib.get_user_special_dir(number)
        if path and path.rstrip('/') != HOME.rstrip('/'):
            yield Gio.File.new_for_path(path).get_uri(), None, 0.25


class Chooser:
    """The window with the letters and the folders."""

    def __init__(self, visits, window):
        self.visits = visits
        self.window = window
        self.cancellable = Gio.Cancellable()
        self.folders = visits.folders()
        self.shown = []
        self.parents = set()
        # The folder that the arrows chose. Otherwise, the first one is.
        self.chosen = None
        self.waiting = 0

        self.entry = Gtk.SearchEntry(placeholder_text='Quelques lettres du nom', search_delay=0, margin_start=12,
                                     margin_end=12, margin_top=6, margin_bottom=6)
        self.entry.connect('search-changed', self.on_text)
        self.entry.connect('stop-search', lambda _entry: self.dialog.close())
        # Before the text field, that uses some of these keys.
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self.on_key)
        self.entry.add_controller(keys)

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE, css_classes=['navigation-sidebar'])
        self.list.connect('row-activated', lambda _list, row: self.open(self.shown[row.get_index()]))
        self.scroll = Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER)
        nothing = Adw.StatusPage(title='Aucun dossier', icon_name='folder-symbolic', css_classes=['compact'],
                                 description='Seuls les dossiers déjà ouverts, les signets et leurs sous-dossiers '
                                             'sont proposés.')
        self.pages = Gtk.Stack(vexpand=True)
        self.pages.add_named(self.scroll, 'folders')
        self.pages.add_named(nothing, 'nothing')
        hint = Gtk.Label(label='Entrée : ouvrir · Ctrl+Entrée : dans un nouvel onglet', margin_top=6, margin_bottom=8,
                         ellipsize=Pango.EllipsizeMode.END, css_classes=['dim-label', 'caption'])
        view = Adw.ToolbarView(content=self.pages)
        view.add_top_bar(Adw.HeaderBar())
        view.add_top_bar(self.entry)
        view.add_bottom_bar(hint)
        self.dialog = Adw.Dialog(title='Aller à un dossier', child=view, content_width=520, content_height=520,
                                 focus_widget=self.entry)
        self.dialog.connect('closed', self.on_closed)
        slot = window.get_property('active-slot')
        location = slot.get_property('location') if slot else None
        self.here = location.get_uri() if location else None
        self.look()
        self.show()
        self.dialog.present(window)

    def on_closed(self, _dialog):
        self.cancellable.cancel()
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0

    # The folders

    def look(self):
        """Leaves out the folders that are gone and adds those that are inside, without making Files wait."""
        local = {uri: folder for uri, folder in self.folders.items() if folder.file.is_native()}
        for uri, folder in local.items():
            folder.file.query_info_async('standard::type', Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_DEFAULT,
                                         self.cancellable, self.on_checked, uri)
        parents = sorted(local.values(), key=lambda folder: folder.points, reverse=True)[:PARENTS]
        self.open_parent(Gio.File.new_for_path(HOME))
        for folder in parents:
            self.open_parent(folder.file)

    def open_parent(self, file):
        uri = file.get_uri()
        if uri not in self.parents:
            self.parents.add(uri)
            file.enumerate_children_async('standard::name,standard::type,standard::is-hidden',
                                          Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_LOW, self.cancellable,
                                          self.on_opened)

    def on_checked(self, file, result, uri):
        try:
            is_there = file.query_info_finish(result).get_file_type() == Gio.FileType.DIRECTORY
        except GLib.Error as error:
            if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                return
            is_there = False
        # It stays among the visits: its disk may come back.
        if not is_there and self.folders.pop(uri, None):
            self.later()

    def on_opened(self, folder, result):
        try:
            children = folder.enumerate_children_finish(result)
        except GLib.Error:  # Gone, or closed to this user.
            return
        children.next_files_async(CHILDREN, GLib.PRIORITY_LOW, self.cancellable, self.on_children)

    def on_children(self, children, result):
        try:
            infos = children.next_files_finish(result)
        except GLib.Error:
            return
        is_home = children.get_container().get_path() == HOME
        for info in infos:
            if info.get_file_type() == Gio.FileType.DIRECTORY and not info.get_is_hidden():
                file = children.get_child(info)
                uri = file.get_uri()
                if uri not in self.folders:
                    self.folders[uri] = Folder(uri)
                # One level more in the home folder: « Projets », then the projects.
                if is_home and len(self.parents) < 2 * PARENTS:
                    self.open_parent(file)
        children.close_async(GLib.PRIORITY_LOW, None, None)
        self.later()

    # The list

    def later(self):
        if not self.waiting:
            self.waiting = GLib.timeout_add(50, self.on_later)

    def on_later(self):
        self.waiting = 0
        self.show()
        return GLib.SOURCE_REMOVE

    def on_text(self, _entry):
        self.chosen = None
        self.show()

    def show(self):
        words = simple(self.entry.get_text()).split()
        found = []
        for uri, folder in self.folders.items():
            # Without a word, only what was visited or kept on purpose.
            value = folder.value(words) if words or folder.points else None
            if value is not None and uri != self.here:
                found.append((-value, folder.path.count('/'), folder.simple_name, uri))
        shown = [uri for *_order, uri in sorted(found)[:SHOWN]]
        if shown != self.shown:
            self.shown = shown
            self.list.remove_all()
            for uri in shown:
                self.list.append(self.row(uri, self.folders[uri]))
        self.select(shown.index(self.chosen) if self.chosen in shown else 0)
        self.pages.set_visible_child_name('folders' if shown else 'nothing')

    def row(self, uri, folder):
        box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6)
        box.append(Gtk.Image(icon_name='folder-symbolic' if folder.file.is_native() else 'folder-remote-symbolic'))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        texts.append(Gtk.Label(label=folder.name, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE))
        texts.append(Gtk.Label(label=folder.path, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE,
                               css_classes=['dim-label', 'caption']))
        box.append(texts)
        if folder.is_visited:
            forget = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Oublier les visites de ce dossier',
                                valign=Gtk.Align.CENTER, focusable=False, css_classes=['flat', 'circular'])
            forget.connect('clicked', lambda _button: self.forget(uri))
            box.append(forget)
        return Gtk.ListBoxRow(child=box, focusable=False)

    def select(self, number):
        row = self.list.get_row_at_index(number)
        self.list.select_row(row)
        if row:
            # Once the new rows have their place.
            GLib.idle_add(self.reveal, row)

    def reveal(self, row):
        found, bounds = row.compute_bounds(self.list)
        if found and row.get_parent():
            self.scroll.get_vadjustment().clamp_page(bounds.get_y(), bounds.get_y() + bounds.get_height())
        return GLib.SOURCE_REMOVE

    def forget(self, uri):
        self.visits.forget(uri)
        folder = self.folders[uri]
        folder.points, folder.is_visited = 0, False
        self.shown = []
        self.show()

    def on_key(self, _controller, keyval, _keycode, state):
        row = self.list.get_selected_row()
        number = row.get_index() if row else 0
        if keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down, Gdk.KEY_Up, Gdk.KEY_KP_Up):
            number += 1 if keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down) else -1
            if 0 <= number < len(self.shown):
                self.chosen = self.shown[number]
                self.select(number)
            return Gdk.EVENT_STOP
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if row:
                self.open(self.shown[number], bool(state & Gdk.ModifierType.CONTROL_MASK))
            return Gdk.EVENT_STOP
        return Gdk.EVENT_PROPAGATE

    def open(self, uri, in_tab=False):
        self.dialog.close()
        slot = self.window.get_property('active-slot')
        if in_tab or not slot:
            # Goes to the tab that already shows it, if there is one.
            Gio.Application.get_default().open([Gio.File.new_for_uri(uri)], '')
        else:
            slot.activate_action('slot.open-location', GLib.Variant('s', uri))


def start():
    global visits
    visits = Visits()
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
