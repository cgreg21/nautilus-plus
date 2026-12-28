"""« Ouvrir dans VS Code » in the menus of Files: the selection, or the open folder.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
"""

import sys

import gi

gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, Gio, GLib, GObject, Nautilus  # noqa: E402

# From Flathub, or from a package of Microsoft.
NAMES = ('com.visualstudio.code.desktop', 'code.desktop')


def code():
    for name in NAMES:
        try:
            return Gio.DesktopAppInfo.new(name)
        except TypeError:  # Not installed.
            continue
    return None


class OpenInCodeMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        return self.entry('Selection', files)

    def get_background_items(self, folder):
        return self.entry('Open', [folder])

    def entry(self, name, files):
        # VS Code opens paths: nothing for the trash or a list that Files makes up (search, recent files).
        # Files asks at every change of the selection: with thousands of files, the details wait for the click.
        if not files or not files[0].get_location().get_path() or not code():
            return []
        # Files prepares the entries of both menus together, and tells them apart by their name only.
        item = Nautilus.MenuItem(name=f'OpenInCode::{name}', label='Ouvrir dans VS Code')
        item.connect('activate', self.open, files)
        return [item]

    def open(self, _item, files):
        locations = [file.get_location() for file in files]
        locations = [location for location in locations if location.get_path()]
        try:
            code().launch(locations, Gdk.Display.get_default().get_app_launch_context())
        except (AttributeError, GLib.Error) as error:
            print(f'nautilus-plus: VS Code does not start: {error}', file=sys.stderr)
