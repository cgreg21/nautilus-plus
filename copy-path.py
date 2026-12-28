"""« Copier le chemin » in the menus of Files: the full path, the name, or the path quoted for a terminal.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
"""

import shlex

import gi

gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, Gio, GObject, Nautilus  # noqa: E402


def path(file):
    """The path, or the address of what has none (a phone, a server)."""
    # An entry of the recent files leads to the real file.
    location = Gio.File.new_for_uri(file.get_activation_uri() or file.get_uri())
    return location.get_path() or location.get_uri()


# Name, label, and text to copy for a list of files.
KINDS = [
    ('Path', 'Chemin complet', lambda files: '\n'.join(path(file) for file in files)),
    ('Name', 'Nom seul', lambda files: '\n'.join(file.get_name() for file in files)),
    ('Shell', 'Pour le terminal', lambda files: ' '.join(shlex.quote(path(file)) for file in files)),
]


class CopyPathMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        return self.entry('Selection', files) if files else []

    def get_background_items(self, folder):
        """The open folder, unless it is a list that Files makes up (search, recent files, starred files)."""
        return self.entry('Open', [folder]) if folder.get_uri_scheme() == 'file' else []

    def entry(self, menu, files):
        # Files prepares the entries of both menus together, and tells them apart by their name only.
        item = Nautilus.MenuItem(name=f'CopyPath::{menu}', label='Copier le chemin')
        choices = Nautilus.Menu()
        item.set_submenu(choices)
        for name, label, text in KINDS:
            choice = Nautilus.MenuItem(name=f'CopyPath::{menu}{name}', label=label)
            choice.connect('activate', self.copy, text, files)
            choices.append_item(choice)
        return [item]

    def copy(self, _item, text, files):
        clipboard = Gdk.Display.get_default().get_clipboard()
        clipboard.set_content(Gdk.ContentProvider.new_for_value(text(files)))
