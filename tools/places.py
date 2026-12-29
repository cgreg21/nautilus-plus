"""The folders that the user keeps at hand, and how to write their names."""

import os

from gi.repository import Gio, GLib

BOOKMARKS = os.path.join(GLib.get_user_config_dir(), 'gtk-3.0', 'bookmarks')
HOME = GLib.get_home_dir()


def path_of(file):
    """As it is shown: the home folder is « ~ »."""
    path = file.get_path() if file.is_native() else None
    if path is None:
        return file.get_parse_name()
    if path == HOME:
        return '~'
    return GLib.filename_display_name(f'~{path[len(HOME):]}' if path.startswith(HOME.rstrip('/') + '/') else path)


def bookmarks():
    """The address of each bookmark, with its name when it has one of its own."""
    try:
        with open(BOOKMARKS, encoding='utf-8') as file:
            lines = file.read().splitlines()
    except (OSError, ValueError):
        return
    for line in lines:
        uri, _space, label = line.strip().partition(' ')
        if '://' in uri and Gio.File.new_for_uri(uri).get_path() != HOME:
            # Files writes the addresses in one way, the file of the bookmarks may have another.
            yield Gio.File.new_for_uri(uri).get_uri(), label or None


def usual():
    """Documents, Music and the like."""
    for number in range(GLib.UserDirectory.N_DIRECTORIES):
        path = GLib.get_user_special_dir(number)
        if path and path.rstrip('/') != HOME.rstrip('/'):
            yield Gio.File.new_for_path(path).get_uri()
