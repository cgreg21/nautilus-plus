"""« Modifier l’image » in the menu of the images: convert, reduce, rotate, remove the metadata.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
The work is done by tools/image-work.py, with ImageMagick. Only a rotation replaces the image, and the original goes to the
trash; the other actions write a copy beside it.
"""

import json
import os
import shutil

import gi

gi.require_version('Adw', '1')
from gi.repository import Adw, Gio, GLib, GObject, Nautilus  # noqa: E402

# The link leads back to the project.
WORK = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools', 'image-work.py')
FORMATS = {f'image/{kind}': kind for kind in ('jpeg', 'png', 'webp', 'gif', 'tiff', 'bmp', 'heic')}
# The photos of an iPhone have either name.
FORMATS['image/heif'] = 'heic'
# Label, action and value.
ACTIONS = [
    ('Convertir en JPEG', 'convert', 'jpeg'),
    ('Convertir en PNG', 'convert', 'png'),
    ('Convertir en WebP', 'convert', 'webp'),
    ('Réduire à 1920 px', 'reduce', 1920),
    ('Réduire à 1080 px', 'reduce', 1080),
    ('Pivoter à gauche', 'rotate', -90),
    ('Pivoter à droite', 'rotate', 90),
    ('Retirer les métadonnées', 'clean', None),
]
# Shorter work is not announced, in milliseconds.
PATIENCE = 700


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


def images(number):
    return '1 image' if number == 1 else f'{number} images'


class Work:
    """One action on some images, from the menu to the message at the end."""

    def __init__(self, action, value, files):
        self.application = Gio.Application.get_default()
        self.window = self.application.get_active_window()
        self.number = len(files)
        self.toast = None
        # Files stays open until the end, even without a window.
        self.application.hold()
        self.waiting = GLib.timeout_add(PATIENCE, self.announce)
        self.process = Gio.Subprocess.new(
            ['/usr/bin/python3', WORK], Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        order = json.dumps({'action': action, 'value': value, 'files': files})
        self.process.communicate_utf8_async(order, None, self.end)

    def say(self, title, timeout):
        overlay = find(self.window, lambda widget: isinstance(widget, Adw.ToastOverlay)) if self.window else None
        toast = Adw.Toast(title=title, timeout=timeout, use_markup=False)
        if overlay:
            overlay.add_toast(toast)
        return toast

    def announce(self):
        self.waiting = 0
        self.toast = self.say(f'Traitement de {images(self.number)}…', 0)
        return GLib.SOURCE_REMOVE

    def end(self, process, result):
        if self.waiting:
            GLib.source_remove(self.waiting)
        if self.toast:
            self.toast.dismiss()
        try:
            answer = json.loads(process.communicate_utf8_finish(result)[1])
        except (GLib.Error, ValueError):
            answer = {'done': 0, 'failed': [['Images', 'le traitement s’est arrêté']]}
        # The window may be closed since then.
        if self.window and not self.window.get_mapped():
            self.window = self.application.get_active_window()
        if answer['failed'] and self.window:
            lines = [f'{name} : {why}' for name, why in answer['failed'][:10]]
            more = len(answer['failed']) - len(lines)
            dialog = Adw.AlertDialog(heading=f'{images(len(answer["failed"]))} sans changement',
                                     body='\n'.join(lines + ([f'… et {more} de plus'] if more else [])))
            dialog.add_response('close', 'Fermer')
            dialog.present(self.window)
        elif answer['done']:
            self.say(f'{images(answer["done"])} : terminé', 3)
        self.application.release()


class ImageMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        # Files asks at every change of the selection: with thousands of files, the details wait for the click.
        chosen = []
        for file in files:
            kind = FORMATS.get(file.get_mime_type())
            if not kind:
                return []
            chosen.append((file, kind))
        if not chosen or not files[0].get_location().get_path() or not shutil.which('magick'):
            return []
        item = Nautilus.MenuItem(name='ImageActions::Menu',
                                 label='Modifier l’image' if len(chosen) == 1 else 'Modifier les images')
        menu = Nautilus.Menu()
        item.set_submenu(menu)
        for label, action, value in ACTIONS:
            # An image is not converted to its own format.
            some = [pair for pair in chosen if action != 'convert' or pair[1] != value]
            if some:
                choice = Nautilus.MenuItem(name=f'ImageActions::{action}{value}', label=label)
                choice.connect('activate', self.start, action, value, some)
                menu.append_item(choice)
        return [item]

    def start(self, _item, action, value, chosen):
        paths = [(file.get_location().get_path(), kind) for file, kind in chosen]
        Work(action, value, [pair for pair in paths if pair[0]])
