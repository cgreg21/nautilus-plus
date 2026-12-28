"""Opens the SMB shares again when Files opens: those that were connected the last time.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
A share is remembered when it is connected, and forgotten when it is ejected in Files. Nothing is ever asked here: a
share opens again if its password is in the keyring of the session, or if smb-anonymous.py knows it as anonymous. The
others, and those of a server that does not answer, are left alone until the next time. No password is stored here.
An entry of the main menu turns this off. It is found by the names that Files gives to its widgets: if a later version
renames them, the entry is missing and the shares still open.
"""

import json
import os
import sys

import gi

gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, GObject  # noqa: E402

CHOICES = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'smb-reconnect.json')
RECONNECT = 'nautilus-plus-smb-reconnect'
# The service of GNOME that holds the shares open.
SERVICE = 'org.gtk.vfs.Daemon'
# In milliseconds. When this service stops, at the end of the session, all its shares go away at once.
PATIENCE = 1500
# The link leads back to the project.
TOOLS = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools')
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
from main_menu import add_entry  # noqa: E402


def share_of(mount):
    """The address of a share, or None for another disk and for the list of the shares of a server."""
    root = mount.get_root()
    if root.get_uri_scheme() != 'smb':
        return None
    uri = root.get_uri()
    return uri if uri.removeprefix('smb://').strip('/').partition('/')[2] else None


class Connection(Gio.MountOperation):
    """Answers the questions of a server without showing them."""

    def __init__(self):
        super().__init__()
        self.is_asked = self.is_refused = False
        self.connect('ask-password', self.on_password)
        self.connect('ask-question', lambda *_: self.reply(Gio.MountOperationResult.ABORTED))

    def on_password(self, _operation, message, *_):
        module = sys.modules.get('smb-anonymous')
        # Asked twice: the server refused.
        is_known = module and not self.is_asked and module.place_of(message) in module.anonymous.places
        self.is_asked = True
        self.is_refused = not is_known
        self.set_anonymous(bool(is_known))
        self.reply(Gio.MountOperationResult.HANDLED if is_known else Gio.MountOperationResult.ABORTED)


class Shares:
    """The shares to open again."""

    def __init__(self):
        self.is_on, self.shares = True, set()
        try:
            with open(CHOICES, encoding='utf-8') as file:
                saved = json.load(file)
            self.is_on, self.shares = saved.get('on') is not False, {str(uri) for uri in saved.get('shares', [])}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f'nautilus-plus: no share to open again, as {CHOICES} cannot be read: {error}', file=sys.stderr)
        self.opening = {}
        self.closing = set()
        self.is_service_lost = False
        Gio.bus_watch_name(Gio.BusType.SESSION, SERVICE, Gio.BusNameWatcherFlags.NONE, None, self.on_service_lost)

        self.monitor = Gio.VolumeMonitor.get()
        self.monitor.connect('mount-added', lambda _monitor, mount: self.remember(mount))
        self.monitor.connect('mount-removed', self.on_removed)
        for mount in self.monitor.get_mounts():
            self.remember(mount)

        self.application = Gio.Application.get_default()
        self.action = Gio.SimpleAction.new_stateful(RECONNECT, None, GLib.Variant('b', self.is_on))
        self.action.connect('activate', self.switch)
        self.application.add_action(self.action)
        self.application.connect('window-added', self.follow)
        for window in self.application.get_windows():
            self.follow(self.application, window)

    def follow(self, application, window):
        if GObject.type_name(window) != 'NautilusWindow':
            return
        if not add_entry(window, 'Reconnecter les partages SMB', f'app.{RECONNECT}'):
            print('nautilus-plus: no entry to reconnect the shares, the menu of Files has changed', file=sys.stderr)
        # Files can stay in the background without a window: opening one again counts too.
        if sum(GObject.type_name(one) == 'NautilusWindow' for one in application.get_windows()) == 1:
            self.reconnect()

    def switch(self, *_):
        self.is_on = not self.is_on
        self.action.set_state(GLib.Variant('b', self.is_on))
        self.save()
        self.reconnect()

    def reconnect(self):
        if not self.is_on:
            return
        connected = {share_of(mount) for mount in self.monitor.get_mounts()}
        for uri in self.shares - connected - self.opening.keys():
            self.opening[uri] = Connection()
            Gio.File.new_for_uri(uri).mount_enclosing_volume(Gio.MountMountFlags.NONE, self.opening[uri], None,
                                                             self.on_connected, uri)

    def on_connected(self, file, result, uri):
        connection = self.opening.pop(uri)
        try:
            file.mount_enclosing_volume_finish(result)
            if connection.is_refused:
                # The password is missing and the server let us in as a guest, perhaps with fewer rights: better closed,
                # so that Files asks for the password when the share is opened.
                self.closing.add(uri)
                file.find_enclosing_mount().unmount_with_operation(Gio.MountUnmountFlags.NONE, None, None,
                                                                   self.on_closed, uri)
        except GLib.Error as error:
            if not error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.ALREADY_MOUNTED):
                print(f'nautilus-plus: {uri} is not connected again: {error.message}', file=sys.stderr)

    def on_closed(self, mount, result, uri):
        try:
            mount.unmount_with_operation_finish(result)
        except GLib.Error as error:
            self.closing.discard(uri)
            print(f'nautilus-plus: {uri} stays open as a guest: {error.message}', file=sys.stderr)

    def remember(self, mount):
        uri = share_of(mount)
        if uri:
            self.is_service_lost = False
            self.keep(self.shares | {uri})

    def on_service_lost(self, *_):
        self.is_service_lost = True

    def on_removed(self, _monitor, mount):
        uri = share_of(mount)
        if uri in self.closing:
            self.closing.remove(uri)
        elif uri:
            GLib.timeout_add(PATIENCE, self.forget, uri)

    def forget(self, uri):
        """Ejected, unless the service stopped or the share is back."""
        if not self.is_service_lost and uri not in {share_of(mount) for mount in self.monitor.get_mounts()}:
            self.keep(self.shares - {uri})
        return GLib.SOURCE_REMOVE

    def keep(self, shares):
        if shares != self.shares:
            self.shares = shares
            self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(CHOICES), exist_ok=True)
            text = json.dumps({'on': self.is_on, 'shares': sorted(self.shares)}, ensure_ascii=False, indent=2)
            GLib.file_set_contents(CHOICES, text.encode())
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the shares to connect again are not saved: {error}', file=sys.stderr)


def start():
    global shares
    shares = Shares()
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
