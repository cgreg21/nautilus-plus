"""The real size of the folders, for the status bar and the « Taille réelle » column, which share it.

Measuring a folder reads all of it: this is done by du, a few folders at a time, only for those that somebody waits for.
"""

import sys
import time

from gi.repository import Gio, GLib

# Behind everything else. Not into other disks or servers that are mounted in the folder.
MEASURE = ['nice', '-n', '19', 'ionice', '-c', '3', 'du', '--summarize', '--bytes', '--one-file-system', '--null', '--']
TOGETHER = 2
# A size is measured again after this, in seconds, or later when it took long.
LIFE = 10


class Size:
    def __init__(self, number, is_partial, cost):
        self.number = number
        # Some of its folders cannot be read.
        self.is_partial = is_partial
        self.end = time.monotonic() + max(LIFE, 20 * cost)

    def __str__(self):
        return ('≥ ' if self.is_partial else '') + GLib.format_size(self.number)


class Sizes:
    def __init__(self):
        self.known = {}
        # By path: who waits, and what to call then.
        self.waiting = {}
        self.running = {}

    def get(self, path, who, then):
        """The last known size, or None. If it is old, it is measured again, and then() is called."""
        size = self.known.get(path)
        if not size or time.monotonic() > size.end:
            if path in self.running:
                self.running[path][1][who] = then
            else:
                self.waiting.setdefault(path, {})[who] = then
                self.next()
        return size

    def keep(self, who, wanted):
        """Somebody only waits for these paths now. What nobody waits for stops."""
        for path in [path for path in self.waiting if not wanted(path)]:
            self.waiting[path].pop(who, None)
            if not self.waiting[path]:
                del self.waiting[path]
        for path in [path for path in self.running if not wanted(path)]:
            process, calls = self.running[path]
            if calls.pop(who, None) and not calls:
                process.force_exit()

    def next(self):
        while self.waiting and len(self.running) < TOGETHER:
            # The last one first: it was just selected, or is in the folder that was just opened.
            path, calls = self.waiting.popitem()
            try:
                process = Gio.Subprocess.new([*MEASURE, path],
                                             Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            except GLib.Error as error:
                print(f'nautilus-plus: no size of the folders: {error}', file=sys.stderr)
                self.waiting.clear()
                return
            self.running[path] = process, calls
            process.communicate_async(None, None, self.end, path, time.monotonic())

    def end(self, process, result, path, begun):
        calls = self.running.pop(path)[1]
        output = process.communicate_finish(result)[1].get_data() or b''
        # Stopped, or gone since then: there is no size.
        if process.get_if_exited() and output:
            if len(self.known) > 20000:
                self.known.clear()
            self.known[path] = Size(int(output.split(b'\t')[0]), process.get_exit_status() != 0,
                                    time.monotonic() - begun)
            for then in calls.values():
                then()
        self.next()


sizes = Sizes()
