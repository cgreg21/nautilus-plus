"""An icon of its own for each bookmark of the sidebar, instead of the same folder for all of them.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
Files already has icons for Documents, Music and the like, and a warning for a folder that is gone: they stay. The other
bookmarks get the first letter of their name, or two when several names start with the same one. The menu of a bookmark
offers to pick an icon instead; it is kept by address, for all the windows.
Files offers nothing for this to its extensions: its own widgets are changed here, by the names it gives them. If a
later version renames them, the bookmarks keep the icons of Files.
"""

import json
import os
import sys
import unicodedata

import gi

gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
gi.require_version('Graphene', '1.0')
gi.require_version('Gsk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('Pango', '1.0')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gsk, Gtk, Pango  # noqa: E402

CHOICES = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'bookmark-icons.json')
PICK = 'nautilus-plus-bookmark-icon'
# What Files shows for a bookmark that it knows nothing about, on this computer and on a server.
PLAIN = {'folder-symbolic', 'folder-remote-symbolic'}
# In pixels, as the icons of the sidebar.
SIZE = 16
# What the picker shows before a search. Those that the icon theme lacks are left out.
ICONS = {
    'folder-symbolic': 'Dossier', 'folder-projects-symbolic': 'Projets', 'folder-code-symbolic': 'Code',
    'folder-git-symbolic': 'Git', 'folder-documents-symbolic': 'Documents', 'folder-pictures-symbolic': 'Images',
    'folder-music-symbolic': 'Musique, son', 'folder-videos-symbolic': 'Vidéos, films', 'folder-games-symbolic': 'Jeux',
    'folder-download-symbolic': 'Téléchargements', 'folder-templates-symbolic': 'Modèles',
    'folder-publicshare-symbolic': 'Public', 'folder-remote-symbolic': 'Dossier réseau',
    'network-server-symbolic': 'Serveur', 'network-workgroup-symbolic': 'Réseau',
    'drive-harddisk-symbolic': 'Disque', 'drive-multidisk-symbolic': 'Disques, sauvegarde',
    'media-removable-symbolic': 'Clé USB', 'user-home-symbolic': 'Maison',
    'user-bookmarks-symbolic': 'Signet', 'starred-symbolic': 'Étoile, favori', 'emblem-important-symbolic': 'Important',
    'utilities-terminal-symbolic': 'Terminal', 'applications-engineering-symbolic': 'Travail, outils',
    'applications-science-symbolic': 'Science', 'applications-graphics-symbolic': 'Dessin',
    'applications-games-symbolic': 'Jeux', 'input-gaming-symbolic': 'Manette, jeux', 'computer-symbolic': 'Ordinateur',
    'phone-symbolic': 'Téléphone', 'printer-symbolic': 'Imprimante', 'scanner-symbolic': 'Scanner',
    'camera-photo-symbolic': 'Photos', 'font-x-generic-symbolic': 'Polices',
    'package-x-generic-symbolic': 'Paquets, archives', 'x-office-document-symbolic': 'Texte',
    'x-office-spreadsheet-symbolic': 'Tableur, comptes', 'x-office-presentation-symbolic': 'Présentation',
    'x-office-calendar-symbolic': 'Calendrier', 'x-office-address-book-symbolic': 'Contacts',
    'accessories-dictionary-symbolic': 'Livres, dictionnaire', 'accessories-calculator-symbolic': 'Calculs',
    'mail-unread-symbolic': 'Courrier', 'avatar-default-symbolic': 'Personne', 'system-users-symbolic': 'Famille',
    'emblem-photos-symbolic': 'Album', 'emblem-shared-symbolic': 'Partage', 'mark-location-symbolic': 'Lieu, voyages',
    'weather-clear-symbolic': 'Soleil, vacances', 'web-browser-symbolic': 'Web', 'security-high-symbolic': 'Sécurité',
    'channel-secure-symbolic': 'Privé', 'document-open-recent-symbolic': 'Récent',
    'preferences-system-symbolic': 'Réglages', 'user-trash-symbolic': 'Corbeille',
}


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


def is_bookmark(row):
    return (GObject.type_name(row) == 'NautilusSidebarRow'
            and row.get_property('place-type').value_nick == 'row-bookmark')


def is_plain(row):
    icon = row.get_property('start-icon')
    return isinstance(icon, Gio.ThemedIcon) and icon.get_names()[0] in PLAIN


def marks_of(names):
    """One or two letters for each name, all different as far as possible."""
    words = [[''.join(filter(str.isalnum, word)) for word in name.split()] for name in names]
    words = [[word for word in name if word] for name in words]
    initials = [name[0][0].upper() if name else '' for name in words]
    marks = []
    for name, initial in zip(words, initials):
        mark = initial
        if initials.count(initial) > 1 and initial:
            # « Mes photos » is MP, « Photos » is Ph.
            seconds = [word[0].upper() for word in name[1:]] + [letter.lower() for letter in ''.join(name)[1:]]
            taken = {mark.casefold() for mark in marks}
            mark = next((initial + second for second in seconds if (initial + second).casefold() not in taken), initial)
        marks.append(mark)
    return marks


class Letters(GObject.Object, Gdk.Paintable):
    """Letters in a frame, in the color of the text around them."""

    def __init__(self, image, letters):
        super().__init__()
        self.image = image
        self.letters = letters

    def do_get_intrinsic_width(self):
        return SIZE

    def do_get_intrinsic_height(self):
        return SIZE

    def do_snapshot(self, snapshot, width, height):
        color = self.image.get_color()
        frame = Gsk.RoundedRect()
        frame.init_from_rect(Graphene.Rect().init(0, 0, width, height), height / 4)
        snapshot.append_border(frame, [height / SIZE] * 4, [color] * 4)
        layout = self.image.create_pango_layout(self.letters)
        font = Pango.FontDescription()
        font.set_weight(Pango.Weight.BOLD)
        font.set_absolute_size((0.66 if len(self.letters) == 1 else 0.53) * height * Pango.SCALE)
        layout.set_font_description(font)
        # The letters are centered by their ink: « p » goes below the line, « P » does not.
        ink, _logical = layout.get_pixel_extents()
        snapshot.translate(Graphene.Point().init((width - ink.width) / 2 - ink.x, (height - ink.height) / 2 - ink.y))
        snapshot.append_layout(layout, color)


class Sidebar:
    """The bookmarks of one window."""

    def __init__(self, icons, sidebar, rows):
        self.icons = icons
        self.sidebar = sidebar
        self.list = rows
        self.rows = {}
        self.waiting = 0
        self.places = rows.observe_children()
        self.places.connect('items-changed', self.later)
        # Files makes the menu of a place each time it is opened.
        self.menus = sidebar.observe_children()
        self.menus.connect('items-changed', self.on_menu)
        self.show()

    def later(self, *_):
        """Files removes all the places and adds them again when one changes: they are drawn once, before the screen."""
        if not self.waiting:
            self.waiting = GLib.idle_add(self.show, priority=GLib.PRIORITY_HIGH)

    def release(self):
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0

    def show(self):
        self.waiting = 0
        rows = [row for row in self.places if is_bookmark(row)]
        for row in rows:
            if row not in self.rows:
                # Files puts its own icon back when the folder appears or disappears.
                row.connect('notify::start-icon', self.later)
                row.connect('notify::label', self.later)
        self.rows = dict.fromkeys(rows)
        chosen = {row: self.icons.of(row) for row in rows}
        lettered = [row for row in rows if not chosen[row] and is_plain(row)]
        marks = dict(zip(lettered, marks_of([row.get_property('label') or '' for row in lettered])))
        for row in rows:
            image = find(row, lambda widget: isinstance(widget, Gtk.Image))
            if chosen[row]:
                image.set_from_icon_name(chosen[row])
            elif marks.get(row):
                image.set_from_paintable(Letters(image, marks[row]))
            else:
                image.set_from_gicon(row.get_property('start-icon'))
        return GLib.SOURCE_REMOVE

    def on_menu(self, children, place, _removed, added):
        for number in range(place, place + added):
            menu = children.get_item(number)
            if isinstance(menu, Gtk.PopoverMenu) and isinstance(menu.get_menu_model(), Gio.Menu):
                # Files says which place it is for after it has made it.
                menu.connect('map', self.add_entry)

    def add_entry(self, popover):
        """Under « Renommer »."""
        _found, spot = popover.get_pointing_to()
        point = Graphene.Point().init(spot.x, spot.y + spot.height / 2)
        found, point = self.sidebar.compute_point(self.list, point)
        row = self.list.get_row_at_y(int(point.y)) if found else None
        if not row or not is_bookmark(row):
            return
        menu = popover.get_menu_model()
        for number in range(menu.get_n_items()):
            section = menu.get_item_link(number, 'section')
            actions = [section.get_item_attribute_value(item, 'action').unpack()
                       for item in range(section.get_n_items())] if section else []
            if f'win.{PICK}' in actions:
                return
            if 'row.rename' in actions:
                entry = Gio.MenuItem.new('Icône du signet…', None)
                entry.set_action_and_target_value(f'win.{PICK}', GLib.Variant('s', row.get_property('uri')))
                section.insert_item(actions.index('row.rename') + 1, entry)
                return


class Picker:
    """The window that shows the icons."""

    def __init__(self, icons, window, uri, name):
        self.icons = icons
        self.uri = uri
        theme = Gtk.IconTheme.get_for_display(window.get_display())
        self.labels = {icon: label for icon, label in ICONS.items() if theme.has_icon(icon)}
        self.others = sorted(icon for icon in theme.get_icon_names()
                             if icon.endswith('-symbolic') and icon not in self.labels)

        self.shown = Gtk.StringList()
        factory = Gtk.SignalListItemFactory()
        factory.connect('setup', lambda _factory, item: item.set_child(
            Gtk.Image(pixel_size=24, margin_top=10, margin_bottom=10, margin_start=10, margin_end=10)))
        factory.connect('bind', self.on_bind)
        self.grid = Gtk.GridView(model=Gtk.NoSelection(model=self.shown), factory=factory, max_columns=12,
                                 min_columns=4, single_click_activate=True)
        self.grid.connect('activate', lambda _grid, number: self.pick(self.shown.get_string(number)))
        nothing = Adw.StatusPage(title='Aucune icône', description='Essayer un autre mot, en français ou en anglais.',
                                 icon_name='edit-find-symbolic', css_classes=['compact'])
        self.pages = Gtk.Stack(vexpand=True)
        self.pages.add_named(Gtk.ScrolledWindow(child=self.grid, hscrollbar_policy=Gtk.PolicyType.NEVER), 'icons')
        self.pages.add_named(nothing, 'nothing')

        search = Gtk.SearchEntry(placeholder_text='Rechercher une icône', margin_start=12, margin_end=12,
                                 margin_top=6, margin_bottom=6)
        search.connect('search-changed', lambda entry: self.show(entry.get_text()))
        search.connect('activate', lambda _entry: self.shown.get_n_items() and self.pick(self.shown.get_string(0)))
        search.connect('stop-search', lambda _entry: self.dialog.close())
        automatic = Gtk.Button(label='Icône automatique', halign=Gtk.Align.CENTER, margin_top=6, margin_bottom=12,
                               sensitive=uri in icons.choices, css_classes=['pill'])
        automatic.connect('clicked', lambda _button: self.pick(None))

        view = Adw.ToolbarView(content=self.pages)
        view.add_top_bar(Adw.HeaderBar())
        view.add_top_bar(search)
        view.add_bottom_bar(automatic)
        self.show('')
        self.dialog = Adw.Dialog(title=f'Icône de « {name} »', child=view, content_width=480, content_height=520,
                                 focus_widget=search)
        self.dialog.present(window)

    def on_bind(self, _factory, item):
        icon = item.get_item().get_string()
        label = self.labels.get(icon, icon.removesuffix('-symbolic'))
        item.get_child().set_from_icon_name(icon)
        item.get_child().set_tooltip_text(label)
        item.set_accessible_label(label)

    def show(self, text):
        words = simple(text).split()
        usual = [icon for icon, label in self.labels.items()
                 if all(word in simple(f'{label} {icon}') for word in words)]
        others = [icon for icon in self.others if all(word in icon.casefold() for word in words)] if words else []
        self.shown.splice(0, self.shown.get_n_items(), usual + others)
        self.pages.set_visible_child_name('icons' if usual or others else 'nothing')

    def pick(self, icon):
        self.icons.choose(self.uri, icon)
        self.dialog.close()


def simple(text):
    """In lower case, without accents."""
    return ''.join(letter for letter in unicodedata.normalize('NFD', text.casefold())
                   if not unicodedata.combining(letter))


class Icons:
    """The icons that were picked, and the sidebars that show them."""

    def __init__(self):
        self.sidebars = {}
        try:
            with open(CHOICES, encoding='utf-8') as file:
                self.choices = {uri: str(icon) for uri, icon in json.load(file).items()}
        except FileNotFoundError:
            self.choices = {}
        except (OSError, ValueError, AttributeError) as error:
            print(f'nautilus-plus: automatic icons, as {CHOICES} cannot be read: {error}', file=sys.stderr)
            self.choices = {}
        application = Gio.Application.get_default()
        application.connect('window-added', self.follow)
        for window in application.get_windows():
            self.follow(application, window)

    def follow(self, _application, window):
        if GObject.type_name(window) != 'NautilusWindow':
            return
        sidebar = named(window, 'NautilusSidebar')
        rows = named(sidebar, 'GtkListBox')
        if not rows:
            print('nautilus-plus: the bookmarks keep their icons, the window of Files has changed', file=sys.stderr)
            return
        action = Gio.SimpleAction.new(PICK, GLib.VariantType('s'))
        action.connect('activate', self.on_pick, window)
        window.add_action(action)
        self.sidebars[window] = Sidebar(self, sidebar, rows)
        window.connect('destroy', self.on_destroy)

    def on_destroy(self, window):
        sidebar = self.sidebars.pop(window, None)
        if sidebar:
            sidebar.release()

    def on_pick(self, _action, target, window):
        uri = target.unpack()
        name = next((row.get_property('label') for row in self.sidebars[window].rows
                     if row.get_property('uri') == uri), None)
        if name is not None:
            Picker(self, window, uri, name)

    def of(self, row):
        """The icon that was picked for a place, or None. The warning of Files for a missing folder comes first."""
        icon = self.choices.get(row.get_property('uri'))
        usual = row.get_property('start-icon')
        is_gone = isinstance(usual, Gio.ThemedIcon) and usual.get_names()[0] == 'dialog-warning-symbolic'
        theme = Gtk.IconTheme.get_for_display(row.get_display())
        return icon if icon and not is_gone and theme.has_icon(icon) else None

    def choose(self, uri, icon):
        self.choices.pop(uri, None)
        if icon:
            self.choices[uri] = icon
        for sidebar in self.sidebars.values():
            sidebar.later()
        try:
            os.makedirs(os.path.dirname(CHOICES), exist_ok=True)
            GLib.file_set_contents(CHOICES, json.dumps(self.choices, ensure_ascii=False, indent=2).encode())
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the icon of the bookmark is not saved: {error}', file=sys.stderr)


def start():
    global icons
    icons = Icons()
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
