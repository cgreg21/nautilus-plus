"""« Somme de contrôle… » in the menu of the files: computes it, and compares it with the one in the clipboard.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
"""

import re

import gi

gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Nautilus  # noqa: E402

# By length: what the clipboard holds tells which one is expected.
KINDS = {32: ('MD5', 'md5sum'), 40: ('SHA-1', 'sha1sum'), 64: ('SHA-256', 'sha256sum'), 128: ('SHA-512', 'sha512sum')}
USUAL = 64
SUM = re.compile(r'(?<![0-9a-z])[0-9a-f]{32,128}(?![0-9a-z])', re.IGNORECASE)


def expected(text):
    """The length of the sums in a text, and these sums. The text may be a whole list of them."""
    sums = [found.lower() for found in SUM.findall(text or '') if len(found) in KINDS]
    length = len(sums[0]) if sums else USUAL
    return length, {one for one in sums if len(one) == length}


class Checksum:
    """The window of one request."""

    def __init__(self, window, paths):
        self.paths = paths
        self.sums = {}
        self.stop = Gio.Cancellable()
        self.process = None

        self.dialog = Adw.AlertDialog(heading='Somme de contrôle', body='Calcul en cours…', prefer_wide_layout=True)
        self.dialog.add_response('close', 'Fermer')
        self.dialog.add_response('copy', 'Copier')
        self.dialog.set_response_enabled('copy', False)
        self.dialog.set_close_response('close')
        self.dialog.connect('response', self.on_response)

        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=['boxed-list'])
        self.rows = {}
        for path in paths:
            row = Adw.ActionRow(title=GLib.path_get_basename(path), use_markup=False, subtitle_selectable=True)
            self.rows[path] = row
            rows.append(row)
        self.dialog.set_extra_child(Gtk.ScrolledWindow(
            child=rows, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=320,
            width_request=420))
        self.dialog.present(window)

        self.clipboard = window.get_clipboard()
        self.clipboard.read_text_async(self.stop, self.on_clipboard)

    def on_clipboard(self, clipboard, result):
        try:
            text = clipboard.read_text_finish(result)
        except GLib.Error:  # Empty, or not a text.
            text = ''
        if self.stop.is_cancelled():
            return
        length, self.expected = expected(text)
        name, command = KINDS[length]
        self.dialog.set_heading(f'Somme {name}' if len(self.paths) == 1 else f'Sommes {name}')
        self.process = Gio.Subprocess.new([command, '--zero', '--', *self.paths], Gio.SubprocessFlags.STDOUT_PIPE)
        self.process.communicate_async(None, self.stop, self.on_sums)

    def on_sums(self, process, result):
        try:
            output = process.communicate_finish(result)[1].get_data() or b''
        except GLib.Error:  # Closed before the end.
            return
        for line in filter(None, output.split(b'\0')):
            # Between them, a space and a star or another space.
            self.sums[GLib.filename_to_utf8(line[line.index(b' ') + 2:], -1)[0]] = line[:line.index(b' ')].decode()
        for path, row in self.rows.items():
            one = self.sums.get(path)
            row.set_subtitle(one or 'Fichier illisible')
            if one and self.expected:
                same = one in self.expected
                row.add_suffix(Gtk.Image(icon_name='object-select-symbolic' if same else 'dialog-warning-symbolic',
                                         tooltip_text='Identique' if same else 'Différente',
                                         css_classes=['success' if same else 'error']))
        self.dialog.set_body(self.verdict())
        self.dialog.set_response_enabled('copy', bool(self.sums))

    def verdict(self):
        if not self.expected:
            return 'Pour comparer, copier la somme attendue avant d’ouvrir cette fenêtre.'
        same = sum(one in self.expected for one in self.sums.values())
        if len(self.paths) > 1:
            return f'{same} sur {len(self.paths)} dans le presse-papiers.'
        return 'Identique à celle du presse-papiers.' if same else 'Différente de celle du presse-papiers !'

    def on_response(self, _dialog, response):
        self.stop.cancel()
        if response == 'copy':
            # One sum alone, or a list that sha256sum --check reads.
            text = (next(iter(self.sums.values())) if len(self.paths) == 1 else
                    ''.join(f'{one}  {GLib.path_get_basename(path)}\n' for path, one in self.sums.items()))
            self.clipboard.set_content(Gdk.ContentProvider.new_for_value(text))
        elif self.process and not self.sums:
            self.process.force_exit()


class ChecksumMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        # Files asks at every change of the selection: with thousands of files, the details wait for the click.
        if not files or not files[0].get_location().get_path() or any(file.is_directory() for file in files):
            return []
        item = Nautilus.MenuItem(name='Checksum::Selection',
                                 label='Somme de contrôle…' if len(files) == 1 else 'Sommes de contrôle…')
        item.connect('activate', self.open, files)
        return [item]

    def open(self, _item, files):
        paths = [file.get_location().get_path() for file in files]
        Checksum(Gio.Application.get_default().get_active_window(), [path for path in paths if path])
