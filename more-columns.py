"""Three more columns for the list view of Files: « Dimensions » of images, « Durée » of videos, and « Git ».

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
The values are found by tools/file-facts.py. A file is shown without them at first, and again once they are known.
"""

import json
import os
import sys
import time

from gi.repository import Gio, GLib, GObject, Nautilus

# The link leads back to the project.
FACTS = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools', 'file-facts.py')
# Name, label, description and alignment.
COLUMNS = [
    ('dimensions', 'Dimensions', 'Largeur et hauteur des images, en pixels', 1),
    ('duration', 'Durée', 'Durée des vidéos', 1),
    ('git', 'Git', 'Branche des dépôts et état des fichiers', 0),
]
NAMES = [column[0] for column in COLUMNS]
# A value is asked again after this, in seconds.
LIFE = 2
# How many files the process is given at once. The others wait here, as a full pipe would block Files.
AHEAD = 32


class Facts:
    """The process that finds the values, and what it said."""

    def __init__(self):
        self.process = None
        self.known = {}
        # The files to ask, and those asked, by path.
        self.waiting = {}
        self.asked = {}

    def get(self, file, path):
        values, when = self.known.get(path, (None, 0))
        if time.monotonic() - when > LIFE and path not in self.asked:
            self.waiting[path] = file
            self.ask()
        return values or dict.fromkeys(NAMES, '')

    def ask(self):
        while self.waiting and len(self.asked) < AHEAD:
            # The last one first: it is in the folder that was just opened.
            path, file = self.waiting.popitem()
            try:
                if not self.process:
                    self.start()
                order = json.dumps({'path': path, 'type': file.get_mime_type() or ''}) + '\n'
                self.process.get_stdin_pipe().write_all(order.encode(), None)
            except GLib.Error as error:
                print(f'nautilus-plus: no values for the columns: {error}', file=sys.stderr)
                self.waiting.clear()
                return
            self.asked[path] = file

    def start(self):
        self.process = Gio.Subprocess.new(
            ['/usr/bin/python3', FACTS], Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        lines = Gio.DataInputStream.new(self.process.get_stdout_pipe())
        lines.read_line_async(GLib.PRIORITY_LOW, None, self.on_line)

    def on_line(self, lines, result):
        try:
            line = lines.read_line_finish(result)[0]
        except GLib.Error:
            line = None
        if not line:
            # It stopped. Another one starts with the next file.
            self.process = None
            self.asked.clear()
            return
        values = json.loads(line)
        path = values.pop('path')
        file = self.asked.pop(path, None)
        if len(self.known) > 20000:
            self.known.clear()
        before = self.known.get(path, (dict.fromkeys(NAMES, ''), 0))[0]
        self.known[path] = values, time.monotonic()
        if file and values != before:
            # Files then asks again, and gets these values.
            file.invalidate_extension_info()
        self.ask()
        lines.read_line_async(GLib.PRIORITY_LOW, None, self.on_line)


class MoreColumns(GObject.GObject, Nautilus.ColumnProvider, Nautilus.InfoProvider):
    def __init__(self):
        super().__init__()
        self.facts = Facts()

    def get_columns(self):
        return [Nautilus.Column(name=f'NautilusPlus::{name}', attribute=f'nautilus_plus_{name}', label=label,
                                description=description, xalign=xalign)
                for name, label, description, xalign in COLUMNS]

    def update_file_info(self, file):
        # Neither a phone nor a server: finding the values would download the files.
        path = file.get_location().get_path() if file.get_uri_scheme() == 'file' else None
        try:
            values = self.facts.get(file, path) if path and path.encode() else dict.fromkeys(NAMES, '')
        except UnicodeEncodeError:  # A name that is not text.
            values = dict.fromkeys(NAMES, '')
        for name in NAMES:
            file.add_string_attribute(f'nautilus_plus_{name}', values[name])
