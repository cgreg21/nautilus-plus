"""« Étiquettes » in the menu of the files: colors, shown as dots beside the icon and in a column of the list view.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
The tags are kept in the file itself, in the attribute that freedesktop.org describes and KDE uses: they follow it when
it is moved or renamed. Those that other applications wrote there are shown in the column and kept.
"""

import errno
import os

import gi

gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Nautilus  # noqa: E402

ATTRIBUTE = 'user.xdg.tags'
# The link leads back to the project.
ICONS = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'icons')
# Name of the icon, what is written in the file, and its sign in the menu.
COLORS = [
    ('red', 'Rouge', '🔴'),
    ('orange', 'Orange', '🟠'),
    ('yellow', 'Jaune', '🟡'),
    ('green', 'Vert', '🟢'),
    ('blue', 'Bleu', '🔵'),
    ('purple', 'Violet', '🟣'),
    ('brown', 'Marron', '🟤'),
]
# There is no room for more beside an icon. The column shows them all.
DOTS = 3
SIGNS = {tag: sign for _key, tag, sign in COLORS}
# The entries of the menu, that the shortcuts list too.
CHOICES = [(key, tag) for key, tag, _sign in COLORS] + [('none', 'Retirer les couleurs')]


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


def path_of(file):
    return file.get_location().get_path() if file.get_uri_scheme() == 'file' else None


def read(path):
    try:
        text = os.getxattr(path, ATTRIBUTE).decode(errors='replace')
    except (OSError, ValueError):  # No tag, or a place that has none.
        return []
    return [tag.strip() for tag in text.split(',') if tag.strip()]


def write(path, tags):
    if tags:
        os.setxattr(path, ATTRIBUTE, ','.join(tags).encode())
    elif read(path):
        os.removexattr(path, ATTRIBUTE)


def say(title):
    window = Gio.Application.get_default().get_active_window()
    overlay = find(window, lambda widget: isinstance(widget, Adw.ToastOverlay)) if window else None
    if overlay:
        overlay.add_toast(Adw.Toast(title=title, timeout=4, use_markup=False))


class TagMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        # Files asks at every change of the selection: with thousands of files, the details wait for the click.
        if not files or not path_of(files[0]):
            return []
        # The tags that all the files have. Nearly always, the first files are enough to know that there is none.
        common = set(SIGNS)
        for file in files:
            path = path_of(file)
            common.intersection_update(read(path) if path else [])
            if not common:
                break
        item = Nautilus.MenuItem(name='ColorTags::Menu', label='Étiquettes')
        menu = Nautilus.Menu()
        item.set_submenu(menu)
        for key, label in CHOICES:
            mark = ' ✓' if label in common else ''
            choice = Nautilus.MenuItem(name=f'ColorTags::{key}', label=f'{SIGNS.get(label, "")} {label}{mark}'.strip())
            choice.connect('activate', self.change, label if key != 'none' else None, files)
            menu.append_item(choice)
        return [item]

    def change(self, _item, color, files):
        """Gives the color to all the files, or takes it back if they all have it. None takes every color back."""
        files = [file for file in files if path_of(file)]
        paths = [path_of(file) for file in files]
        is_on = color and all(color in read(path) for path in paths)
        failed = []
        for file, path in zip(files, paths):
            before = read(path)
            if color and not is_on:
                after = before if color in before else before + [color]
            else:
                after = [tag for tag in before if tag != color and (color or tag not in SIGNS)]
            try:
                if after != before:
                    write(path, after)
                    # Files then asks for its dots again.
                    file.invalidate_extension_info()
            except OSError as error:
                failed.append(error)
        if failed:
            why = ('ce disque n’accepte pas les étiquettes' if failed[0].errno == errno.ENOTSUP
                   else 'modification non autorisée' if failed[0].errno in (errno.EACCES, errno.EPERM)
                   else failed[0].strerror)
            say(f'{len(failed)} sur {len(files)} sans étiquette : {why}')


class TagColumn(GObject.GObject, Nautilus.ColumnProvider, Nautilus.InfoProvider):
    def __init__(self):
        super().__init__()
        # Once there is a display.
        GLib.idle_add(self.add_icons, priority=GLib.PRIORITY_HIGH)

    def add_icons(self):
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(ICONS)
        return GLib.SOURCE_REMOVE

    def get_columns(self):
        return [Nautilus.Column(name='NautilusPlus::tags', attribute='nautilus_plus_tags', label='Étiquettes',
                                description='Couleurs et étiquettes des fichiers')]

    def update_file_info(self, file):
        path = path_of(file)
        tags = read(path) if path else []
        for key in [key for key, tag, _sign in COLORS if tag in tags][:DOTS]:
            file.add_emblem(f'nautilus-plus-{key}')
        shown = [f'{SIGNS.get(tag, "")} {tag}'.strip() for tag in tags]
        file.add_string_attribute('nautilus_plus_tags', ', '.join(shown))
