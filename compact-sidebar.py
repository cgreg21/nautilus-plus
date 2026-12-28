"""An entry in the main menu of Files that reduces the sidebar to its icons, and brings the names back.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
The choice holds for all the windows, and is kept. In a narrow window, where Files hides the sidebar and shows it over
the files, it always has its names.
Files offers nothing for this to its extensions: its own widgets are changed here, by the names it gives them. If a
later version renames them, the entry is missing and Files works as usual.
"""

import json
import os
import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gio, GLib, GObject, Gtk  # noqa: E402

CHOICE = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'sidebar.json')
# In pixels. The icons take what they need when a theme gives them more room.
WIDTH = 56
REDUCE = 'nautilus-plus-compact-sidebar'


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


def named(widget, name):
    return find(widget, lambda one: GObject.type_name(one) == name) if widget else None


class Row:
    """A place of the sidebar: an icon, a name, a second icon for some places, and a button to eject a disk."""

    def __init__(self, row):
        self.row = row
        self.is_compact = False
        self.icon = find(row, lambda widget: isinstance(widget, Gtk.Image))
        self.label = find(row, lambda widget: isinstance(widget, Gtk.Label))
        self.end = self.label.get_next_sibling()
        self.eject = find(row, lambda widget: isinstance(widget, Gtk.Button))
        self.margin = self.icon.get_margin_end()
        # Files shows these again when a disk is mounted.
        for widget in (self.end, self.eject):
            widget.connect('notify::visible', self.on_visible)

    def on_visible(self, widget, _property):
        if self.is_compact and widget.get_visible():
            widget.set_visible(False)

    def set_compact(self, is_compact):
        if is_compact == self.is_compact:
            return
        self.is_compact = is_compact
        self.label.set_visible(not is_compact)
        self.icon.set_hexpand(is_compact)
        self.icon.set_margin_end(0 if is_compact else self.margin)
        # A disk can still be ejected from the menu of the right click.
        self.eject.set_visible(not is_compact and self.row.get_property('ejectable'))
        self.end.set_visible(not is_compact and self.row.get_property('end-icon') is not None)
        name, tooltip = self.row.get_property('label') or '', self.row.get_property('tooltip') or ''
        if is_compact and name.casefold() not in tooltip.casefold():
            tooltip = '\n'.join(filter(None, (name, tooltip)))
        self.row.set_tooltip_text(tooltip)


class Sidebar:
    """The sidebar of one window, and its entry in the menu."""

    def __init__(self, choice, window, split, rows, header, menu):
        self.choice = choice
        self.split = split
        self.header = header
        self.menu = menu
        self.widths = split.get_min_sidebar_width(), split.get_max_sidebar_width()
        self.rows = {}
        self.is_compact = False

        self.action = Gio.SimpleAction.new_stateful(REDUCE, None, GLib.Variant('b', choice.is_compact))
        self.action.connect('activate', lambda *_: choice.switch())
        window.add_action(self.action)
        self.add_entry(menu.get_menu_model())

        # There is no room for two buttons side by side: the search goes under the menu.
        self.search = find(header, lambda widget: isinstance(widget, Gtk.ToggleButton)
                           and widget.get_action_name() == 'slot.search-global')
        self.second_search = None
        if self.search:
            self.second_search = Gtk.ToggleButton(
                icon_name=self.search.get_icon_name(), tooltip_text=self.search.get_tooltip_text(),
                action_name='slot.search-global', halign=Gtk.Align.CENTER, margin_bottom=6, visible=False,
                css_classes=['flat'])
            split.get_sidebar().add_top_bar(self.second_search)

        self.places = rows.observe_children()
        self.places.connect('items-changed', self.show)
        split.connect('notify::collapsed', self.show)
        self.show()

    @staticmethod
    def add_entry(menu):
        """In a group of its own, above « Préférences »."""
        def has_preferences(section):
            actions = (section.get_item_attribute_value(place, 'action') for place in range(section.get_n_items()))
            return any(action and action.unpack() == 'app.preferences' for action in actions)

        sections = [menu.get_item_link(number, 'section') for number in range(menu.get_n_items())]
        place = next((number for number, section in enumerate(sections) if section and has_preferences(section)), -1)
        group = Gio.Menu()
        group.append('Réduire la barre latérale', f'win.{REDUCE}')
        menu.insert_section(place, None, group)

    def show(self, *_):
        is_compact = self.choice.is_compact and not self.split.get_collapsed()
        self.action.set_state(GLib.Variant('b', self.choice.is_compact))
        self.action.set_enabled(not self.split.get_collapsed())
        places = [place for place in self.places if GObject.type_name(place) == 'NautilusSidebarRow']
        self.rows = {place: self.rows.get(place) or Row(place) for place in places}
        for row in self.rows.values():
            row.set_compact(is_compact)
        if is_compact == self.is_compact:
            return
        self.is_compact = is_compact
        self.header.set_show_title(not is_compact)
        # Right above the icons.
        self.menu.set_margin_end(4 if is_compact else 0)
        if self.search:
            self.search.set_visible(not is_compact)
            self.second_search.set_visible(is_compact)
        least, most = (WIDTH, WIDTH) if is_compact else self.widths
        self.split.set_min_sidebar_width(least)
        self.split.set_max_sidebar_width(most)


class Choice:
    """Whether the sidebars are reduced, in all the windows."""

    def __init__(self):
        self.sidebars = {}
        try:
            with open(CHOICE, encoding='utf-8') as file:
                self.is_compact = json.load(file).get('compact') is True
        except FileNotFoundError:
            self.is_compact = False
        except (OSError, ValueError, AttributeError) as error:
            print(f'nautilus-plus: the sidebar has its names, as {CHOICE} cannot be read: {error}', file=sys.stderr)
            self.is_compact = False
        application = Gio.Application.get_default()
        application.connect('window-added', self.follow)
        for window in application.get_windows():
            self.follow(application, window)

    def follow(self, _application, window):
        if GObject.type_name(window) != 'NautilusWindow':
            return
        split = find(window, lambda widget: isinstance(widget, Adw.OverlaySplitView))
        side = split.get_sidebar() if split else None
        rows = named(named(side, 'NautilusSidebar'), 'GtkListBox')
        header = named(side, 'AdwHeaderBar')
        menu = named(header, 'GtkMenuButton')
        if not (isinstance(side, Adw.ToolbarView) and rows and menu and isinstance(menu.get_menu_model(), Gio.Menu)):
            print('nautilus-plus: the sidebar cannot be reduced, the window of Files has changed', file=sys.stderr)
            return
        self.sidebars[window] = Sidebar(self, window, split, rows, header, menu)
        window.connect('destroy', lambda window: self.sidebars.pop(window, None))

    def switch(self):
        self.is_compact = not self.is_compact
        for sidebar in self.sidebars.values():
            sidebar.show()
        try:
            os.makedirs(os.path.dirname(CHOICE), exist_ok=True)
            GLib.file_set_contents(CHOICE, json.dumps({'compact': self.is_compact}).encode())
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the state of the sidebar is not saved: {error}', file=sys.stderr)


def start():
    global choice
    choice = Choice()
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
