"""An entry in the view menu of Files that shows or hides the previews of the files on this computer.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
The entry changes the setting of Files itself, the one of its preferences: it holds for all the windows, and is kept.
Files offers nothing for this to its extensions: its menu is found here by what it contains. If a later version changes
it, the entry is missing and Files works as usual.
"""

import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gio, GLib, GObject, Gtk  # noqa: E402

SCHEMA, KEY = 'org.gnome.nautilus.preferences', 'show-image-thumbnails'
# The third value, « always », also reads the files of remote servers.
LOCAL, NEVER = 'local-only', 'never'
PREVIEWS = 'nautilus-plus-previews'
# The entry goes under this one.
NEIGHBOUR = 'view.show-hidden-files'


def every(widget, kind):
    """The widgets of this kind, among this one and those it contains."""
    if isinstance(widget, kind):
        yield widget
    child = widget.get_first_child()
    while child:
        yield from every(child, kind)
        child = child.get_next_sibling()


def group_of(menu, action):
    """The group of the menu that has this action, or None."""
    for number in range(menu.get_n_items() if menu else 0):
        group = menu.get_item_link(number, 'section')
        for place in range(group.get_n_items() if group else 0):
            found = group.get_item_attribute_value(place, 'action')
            if found and found.unpack() == action:
                return group
    return None


class Previews:
    """The entry of one window. It also follows a change made in the preferences or in another window."""

    def __init__(self, window, groups):
        self.settings = Gio.Settings.new(SCHEMA)
        self.action = Gio.SimpleAction.new_stateful(PREVIEWS, None, GLib.Variant('b', self.is_on()))
        self.action.connect('activate', self.switch)
        # An administrator can lock the setting.
        self.settings.bind_writable(KEY, self.action, 'enabled', False)
        handler = self.settings.connect(f'changed::{KEY}', self.show)
        window.connect('destroy', lambda _window: self.settings.disconnect(handler))
        window.add_action(self.action)
        for group in groups:
            group.append('Afficher les aperçus locaux', f'win.{PREVIEWS}')

    def is_on(self):
        return self.settings.get_string(KEY) != NEVER

    def show(self, *_):
        self.action.set_state(GLib.Variant('b', self.is_on()))

    def switch(self, *_):
        self.settings.set_string(KEY, NEVER if self.is_on() else LOCAL)


def follow(_application, window):
    if GObject.type_name(window) != 'NautilusWindow':
        return
    # Files has this menu twice: at the top, and at the bottom of a narrow window.
    popovers = [button.get_popover() for button in every(window, Adw.SplitButton)]
    groups = [group_of(popover.get_menu_model(), NEIGHBOUR) for popover in popovers
              if isinstance(popover, Gtk.PopoverMenu)]
    groups = [group for group in groups if isinstance(group, Gio.Menu)]
    if groups:
        Previews(window, groups)
    else:
        print('nautilus-plus: no entry for the previews, the window of Files has changed', file=sys.stderr)


def start():
    application = Gio.Application.get_default()
    application.connect('window-added', follow)
    for window in application.get_windows():
        follow(application, window)
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
