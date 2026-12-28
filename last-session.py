"""Opens the tabs and the windows of the last time again when Files opens.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
Only a window that opens on the home folder, as Files does by itself, brings the session back. When another application
shows a folder, Files shows this folder, and the session is kept for later: such a window joins it with a second tab.
A folder that is gone is left out. A tab of a server comes back once the server is connected, for instance by
smb-reconnect.py: nothing is asked here. An entry of the main menu turns this off, and the session is then forgotten.
Files offers nothing for this to its extensions: its own widgets are read here, by the names it gives them. If a later
version renames them, it opens on the home folder as usual.
"""

import json
import os
import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gio, GLib, GObject, Gtk  # noqa: E402, F401

SESSION = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'last-session.json')
RESTORE = 'nautilus-plus-last-session'
HOME = Gio.File.new_for_path(GLib.get_home_dir()).get_uri()
# Places of Files that are always there. The results of a search are not kept.
PLACES = ('trash', 'recent', 'starred', 'x-network-view')
SEARCH = 'x-nautilus-search'
# In milliseconds. Files closes its windows one after the other when it quits: none is left when the session is saved.
PATIENCE = 300
# In seconds, for the servers. Then in milliseconds: smb-reconnect.py may close at once a share that lacks its password.
LONG = 20
SETTLE = 800
# The link leads back to the project.
TOOLS = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools')
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
from main_menu import add_entry, find  # noqa: E402


def uri_of(page):
    location = page.get_child().get_property('location')
    return location.get_uri() if location else None


class Window:
    """The tabs of one window."""

    def __init__(self, session, window, tabs):
        self.session = session
        self.window = window
        self.tabs = tabs
        # Opened on a folder by another application, until it gets a second tab.
        self.is_visit = False
        self.is_known = False
        self.last = {}
        # The tabs of the servers that are not connected yet.
        self.missing = []
        tabs.connect('page-attached', self.on_page)
        tabs.connect('page-detached', session.later)
        tabs.connect('page-reordered', session.later)
        tabs.connect('notify::selected-page', session.later)

    def begin(self):
        """The very first window can already show its folder. The next ones are still empty."""
        for page in self.pages():
            page.get_child().connect('notify::location', self.on_location)
            self.on_location(page.get_child(), None)

    def on_page(self, _tabs, page, _place):
        # A tab that is moved to a window of its own already has a folder.
        if uri_of(page):
            self.is_known = True
        page.get_child().connect('notify::location', self.on_location)
        self.session.later()

    def on_location(self, slot, _property):
        if not self.is_known and slot.get_property('location'):
            self.is_known = True
            self.session.on_opened(self, slot.get_property('location').get_uri())
        self.session.later()

    def pages(self):
        return [self.tabs.get_nth_page(place) for place in range(self.tabs.get_n_pages())]

    def state(self):
        """The addresses of the tabs, and the place of the one that is shown."""
        shown, uris, last = 0, [], {}
        for page in self.pages():
            uri = uri_of(page)
            if uri and uri.startswith(SEARCH):
                uri = self.last.get(page)
            if uri:
                last[page] = uri
                if page == self.tabs.get_selected_page():
                    shown = len(uris)
                uris.append(uri)
        self.last = last
        return {'tabs': uris + self.missing, 'shown': shown}


class Session:
    """All the windows."""

    def __init__(self):
        self.windows = {}
        self.is_on, self.saved = True, []
        self.is_restoring = False
        self.waiting = 0
        try:
            with open(SESSION, encoding='utf-8') as file:
                saved = json.load(file)
            self.is_on = saved.get('on') is not False
            self.saved = [{'tabs': [str(uri) for uri in window['tabs']], 'shown': int(window['shown'])}
                          for window in saved.get('windows', []) if window['tabs']]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            print(f'nautilus-plus: no last session, as {SESSION} cannot be read: {error}', file=sys.stderr)
        self.monitor = Gio.VolumeMonitor.get()
        self.application = Gio.Application.get_default()
        self.action = Gio.SimpleAction.new_stateful(RESTORE, None, GLib.Variant('b', self.is_on))
        self.action.connect('activate', self.switch)
        self.application.add_action(self.action)
        self.application.connect('window-added', self.follow)
        self.application.connect('window-removed', self.on_removed)
        for window in self.application.get_windows():
            self.follow(self.application, window)

    def follow(self, _application, window):
        if GObject.type_name(window) != 'NautilusWindow':
            return
        tabs = find(window, lambda widget: isinstance(widget, Adw.TabView))
        if not tabs or not window.find_property('active-slot'):
            print('nautilus-plus: the session is not kept, the window of Files has changed', file=sys.stderr)
            return
        self.windows[window] = Window(self, window, tabs)
        self.windows[window].begin()
        add_entry(window, 'Rouvrir la dernière session', f'app.{RESTORE}')

    def on_removed(self, _application, window):
        if self.windows.pop(window, None):
            self.later()

    def switch(self, *_):
        self.is_on = not self.is_on
        self.action.set_state(GLib.Variant('b', self.is_on))
        self.saved = self.state() if self.is_on else []
        self.write()

    # Saving

    def later(self, *_):
        if not self.waiting:
            self.waiting = GLib.timeout_add(PATIENCE, self.save)

    def state(self):
        # The application lists its last active window first.
        windows = [self.windows[window] for window in self.application.get_windows() if window in self.windows]
        for window in windows:
            if window.is_visit and window.tabs.get_n_pages() > 1:
                window.is_visit = False
        states = [window.state() for window in windows if window.is_known and not window.is_visit]
        return [state for state in states if state['tabs']]

    def save(self):
        self.waiting = 0
        state = self.state()
        # Without a window left, the session is the one that was just closed.
        if self.is_on and not self.is_restoring and state and state != self.saved:
            self.saved = state
            self.write()
        return GLib.SOURCE_REMOVE

    def write(self):
        try:
            os.makedirs(os.path.dirname(SESSION), exist_ok=True)
            text = json.dumps({'on': self.is_on, 'windows': self.saved}, ensure_ascii=False, indent=2)
            # The names of the folders are nobody else's business.
            GLib.file_set_contents_full(SESSION, text.encode(), GLib.FileSetContentsFlags.CONSISTENT, 0o600)
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the session is not saved: {error}', file=sys.stderr)

    # Opening again

    def on_opened(self, window, uri):
        """The first folder of a window is known."""
        if self.is_restoring:
            return
        is_first = not any(other.is_known and not other.is_visit for other in self.windows.values()
                           if other is not window)
        window.is_visit = uri != HOME
        if self.is_on and is_first and not window.is_visit and self.saved:
            self.is_restoring = True
            self.check(window, self.saved)

    def check(self, window, states):
        """Finds out which folders are still there, without making Files wait for a slow disk."""
        found = {}
        uris = {uri for state in states for uri in state['tabs']}
        self.left = len(uris)

        def on_checked(file, result):
            uri = file.get_uri()
            try:
                info = file.query_info_finish(result)
                found[uri] = info.get_file_type() == Gio.FileType.DIRECTORY
            except GLib.Error as error:
                # None is for a server that is not connected.
                is_away = error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_MOUNTED)
                found[uri] = None if is_away else False
            count()

        def count():
            self.left -= 1
            if not self.left:
                try:
                    self.restore(window, states, found)
                finally:
                    self.is_restoring = False
                    self.later()

        for uri in uris:
            file = Gio.File.new_for_uri(uri)
            if file.get_uri_scheme() in PLACES:
                found[uri] = True
                GLib.idle_add(count)
            else:
                file.query_info_async('standard::type', Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_HIGH, None,
                                      on_checked)

    def restore(self, window, states, found):
        if window.window not in self.windows:
            return
        for state in states:
            # The addresses are written in the same way only after a passage through Gio.
            uris = [Gio.File.new_for_uri(uri).get_uri() for uri in state['tabs']]
            shown = uris[state['shown']] if 0 <= state['shown'] < len(uris) else None
            uris = list(dict.fromkeys(uris))
            here = [uri for uri in uris if found.get(uri)]
            away = [uri for uri in uris if uri in found and found[uri] is None]
            if state is states[0]:
                self.fill(window, here, shown)
            elif here:
                window = self.open_window(here, shown)
            if window and away:
                self.wait(window, away, uris, not here)

    def open_window(self, uris, shown):
        before = set(self.windows)
        first = HOME if HOME in uris else uris[0]
        self.application.open([Gio.File.new_for_uri(first)], 'new-window')
        window = next((self.windows[window] for window in self.windows if window not in before), None)
        if window:
            window.is_known = True
            self.fill(window, uris, shown, first)
        return window

    def fill(self, window, uris, shown, first=HOME):
        """Files goes to a tab that shows a folder rather than open it twice: the first tab stays if it can."""
        if not uris:
            return
        page = window.tabs.get_selected_page()
        if first not in uris:
            first = uris[0]
            page.get_child().activate_action('slot.open-location', GLib.Variant('s', first))
        pages = {first: page}
        for uri in uris:
            if uri != first:
                self.open_tab(window, uri, pages)
        for place, uri in enumerate(uri for uri in uris if uri in pages):
            window.tabs.reorder_page(pages[uri], place)
        window.tabs.set_selected_page(pages.get(shown, page))

    def open_tab(self, window, uri, pages):
        """Files opens it in the active window."""
        before = window.pages()
        self.application.open([Gio.File.new_for_uri(uri)], '')
        pages.update({uri: page for page in window.pages() if page not in before})

    def open_late(self, window, uri, order, is_empty):
        """In its own window, that may not be the active one, and without taking the place of the tab that is shown.

        Returns False when the window is not ready.
        """
        if window.window not in self.windows:
            return True
        shown = window.tabs.get_selected_page()
        page = shown
        if not (is_empty and window.pages() == [shown] and uri_of(shown) == HOME):
            before, focus = window.pages(), window.window.get_focus()
            window.window.activate_action('win.new-tab', None)
            page = next((page for page in window.pages() if page not in before), None)
            if not page:
                return False
            earlier = order[:order.index(uri)]
            window.tabs.reorder_page(page, sum(uri_of(other) in earlier for other in before))
            window.tabs.set_selected_page(shown)
            if focus:
                focus.grab_focus()
        page.get_child().activate_action('slot.open-location', GLib.Variant('s', uri))
        return True

    def wait(self, window, uris, order, is_empty):
        window.missing = uris

        def on_mount(*_):
            GLib.timeout_add(SETTLE, look)

        def look():
            connected = [mount.get_root() for mount in self.monitor.get_mounts()]
            is_late = False
            for uri in list(window.missing):
                file = Gio.File.new_for_uri(uri)
                if any(file.equal(root) or file.has_prefix(root) for root in connected):
                    if self.open_late(window, uri, order, is_empty):
                        window.missing.remove(uri)
                    else:
                        is_late = True
            self.later()
            return is_late

        def stop():
            self.monitor.disconnect(handler)
            window.missing = []
            self.later()
            return GLib.SOURCE_REMOVE

        handler = self.monitor.connect('mount-added', on_mount)
        GLib.timeout_add_seconds(LONG, stop)
        on_mount()


def start():
    global session
    session = Session()
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
