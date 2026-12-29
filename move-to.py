"""« Déplacer vers un dossier récent » in the menu of the files: one click, without cutting and pasting.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
The last folders that received files come first, then the most used ones that go-to-folder.py knows, the bookmarks and
the usual folders. With go-to-folder.py, « Autre dossier… » finds any other with a few letters.
Files itself moves the files, through the service that it offers to other applications: it shows the progress, asks what
to do with a file of the same name, says when it is done, and Ctrl+Z brings the files back.
"""

import json
import os
import sys
import time

import gi

gi.require_version('Adw', '1')
from gi.repository import Adw, Gio, GLib, GObject, Nautilus  # noqa: E402

RECENT = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'move-to.json')
SERVICE = ('org.gnome.Nautilus', '/org/gnome/Nautilus/FileOperations2', 'org.gnome.Nautilus.FileOperations2')
# Their files are not where they seem to be.
LISTS = ('trash', 'recent', 'starred', 'x-network-view', 'x-nautilus-search', 'burn')
SHOWN = 8
KEPT = 20
# In seconds: whether the folders are still there is asked again after that.
FRESH = 10
# Above this many files, a folder that would go into itself is left out after the click only.
MANY = 200
# The link leads back to the project.
TOOLS = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools')
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
from main_menu import find  # noqa: E402
from places import bookmarks, path_of, usual  # noqa: E402


def lineage(uri):
    """The addresses of a folder and of all those that contain it."""
    file = Gio.File.new_for_uri(uri)
    while file:
        yield file.get_uri()
        file = file.get_parent()


def say(window, title):
    overlay = find(window, lambda widget: isinstance(widget, Adw.ToastOverlay)) if window else None
    if overlay:
        overlay.add_toast(Adw.Toast(title=title, timeout=4, use_markup=False))


class Places:
    """The folders to propose."""

    def __init__(self):
        self.recent = []
        # What is known of each address: a folder that can be opened now, or not.
        self.there = {}
        self.asked = -FRESH
        try:
            with open(RECENT, encoding='utf-8') as file:
                self.recent = [str(uri) for uri in json.load(file)][:KEPT]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError) as error:
            print(f'nautilus-plus: no recent destination, as {RECENT} cannot be read: {error}', file=sys.stderr)
        # A server or a disk comes and goes.
        self.monitor = Gio.VolumeMonitor.get()
        for signal in ('mount-added', 'mount-removed'):
            self.monitor.connect(signal, lambda *_: self.check(self.all()))
        GLib.idle_add(lambda: self.check(self.all()))

    def all(self):
        """By address, with the name of the bookmark if there is one."""
        names = dict(bookmarks())
        module = sys.modules.get('go-to-folder')
        visited = module.visits.best(KEPT) if module and hasattr(module, 'visits') else []
        return {uri: names.get(uri) for uri in [*self.recent, *visited, *names, *usual()]}

    def check(self, uris):
        """Without making Files wait for a slow disk."""
        self.asked = time.monotonic()
        for uri in uris:
            Gio.File.new_for_uri(uri).query_info_async('standard::type', Gio.FileQueryInfoFlags.NONE,
                                                       GLib.PRIORITY_DEFAULT, None, self.on_checked, uri)

    def on_checked(self, file, result, uri):
        try:
            self.there[uri] = file.query_info_finish(result).get_file_type() == Gio.FileType.DIRECTORY
        except GLib.Error:  # Gone, or on a server that is not connected.
            self.there[uri] = False

    def proposed(self, refused):
        uris = self.all()
        if time.monotonic() - self.asked >= FRESH:
            self.check(uris)
        # A folder that was not checked yet is proposed, unless it is on a server.
        return {uri: name for uri, name in uris.items()
                if uri not in refused and self.there.get(uri, uri.startswith('file:'))}

    def add(self, uri):
        self.recent = [uri, *(other for other in self.recent if other != uri)][:KEPT]
        try:
            os.makedirs(os.path.dirname(RECENT), exist_ok=True)
            # The names of the folders are nobody else's business.
            GLib.file_set_contents_full(RECENT, json.dumps(self.recent, ensure_ascii=False, indent=1).encode(),
                                        GLib.FileSetContentsFlags.CONSISTENT, 0o600)
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the destination is not saved: {error}', file=sys.stderr)


places = Places()


class MoveMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        if not files or files[0].get_uri_scheme() in LISTS:
            return []
        proposed = places.proposed({files[0].get_parent_uri()})
        if len(files) <= MANY:
            moved = {file.get_uri() for file in files}
            proposed = {uri: name for uri, name in proposed.items() if moved.isdisjoint(lineage(uri))}
        shown = {uri: name or GLib.filename_display_name(Gio.File.new_for_uri(uri).get_basename() or uri)
                 for uri, name in list(proposed.items())[:SHOWN]}
        names = list(shown.values())
        item = Nautilus.MenuItem(name='MoveTo::Menu', label='Déplacer vers un dossier récent')
        menu = Nautilus.Menu()
        item.set_submenu(menu)
        for number, (uri, name) in enumerate(shown.items()):
            label = f'{name} ({path_of(Gio.File.new_for_uri(uri))})' if names.count(name) > 1 else name
            # Files underlines the letter that follows a single « _ ».
            choice = Nautilus.MenuItem(name=f'MoveTo::{number}', label=label.replace('_', '__'))
            choice.connect('activate', self.on_place, files, uri)
            menu.append_item(choice)
        if 'go-to-folder' in sys.modules:
            other = Nautilus.MenuItem(name='MoveTo::Other', label='Autre dossier…')
            other.connect('activate', self.on_other, files)
            menu.append_item(other)
        return [item] if menu.get_items() else []

    def on_place(self, _item, files, uri):
        Move(Gio.Application.get_default().get_active_window(), files, uri)

    def on_other(self, _item, files):
        module = sys.modules['go-to-folder']
        window = Gio.Application.get_default().get_active_window()
        title = 'Déplacer 1 élément vers' if len(files) == 1 else f'Déplacer {len(files)} éléments vers'
        module.Chooser(module.visits, window, title, lambda uri: Move(window, files, uri))


class Move:
    """One move: it leaves out what cannot go there, then asks Files."""

    # The names of the windows for the questions of Files, that appear above them.
    handles = {}

    def __init__(self, window, files, uri):
        self.window = window
        self.uri = uri
        above = set(lineage(uri))
        self.sources = [file.get_uri() for file in files
                        if file.get_parent_uri() != uri and file.get_uri() not in above]
        self.name = path_of(Gio.File.new_for_uri(uri))
        if not self.sources:
            say(window, f'Déjà dans {self.name}' if files[0].get_parent_uri() == uri
                else 'Un dossier ne peut pas aller dans lui-même')
            return
        Gio.File.new_for_uri(uri).query_info_async('standard::type', Gio.FileQueryInfoFlags.NONE,
                                                   GLib.PRIORITY_DEFAULT, None, self.on_checked)

    def on_checked(self, file, result):
        places.on_checked(file, result, self.uri)
        if not places.there[self.uri]:
            say(self.window, f'{self.name} n’est pas accessible')
            return
        surface = self.window.get_surface()
        if self.window in self.handles or not hasattr(surface, 'export_handle'):
            self.move()
        elif not surface.export_handle(self.on_handle):
            self.move()

    def on_handle(self, _surface, handle, *_):
        self.handles[self.window] = f'wayland:{handle}'
        self.window.connect('destroy', lambda window: self.handles.pop(window, None))
        self.move()

    def move(self):
        handle = self.handles.get(self.window)
        platform = {'parent-handle': GLib.Variant('s', handle)} if handle else {}
        Gio.Application.get_default().get_dbus_connection().call(
            *SERVICE, 'MoveURIs', GLib.Variant('(assa{sv})', (self.sources, self.uri, platform)), None,
            Gio.DBusCallFlags.NONE, -1, None, self.on_asked)

    def on_asked(self, connection, result):
        try:
            connection.call_finish(result)
        except GLib.Error as error:
            print(f'nautilus-plus: the files are not moved: {error.message}', file=sys.stderr)
            say(self.window, 'Déplacement impossible')
            return
        # Files says itself what it moved, with a button to open the folder.
        places.add(self.uri)
