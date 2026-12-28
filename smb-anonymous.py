"""Remembers the SMB shares opened without an account: Files does not ask again how to connect to them.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
The first connection is made as usual. When « Anonyme » is chosen there, the choice is kept for this share alone, and
the next time the question is answered before it is shown. No password is involved. If the server refuses, the question
comes back. The menu of the open share forgets the choice.
"""

import gettext
import json
import os
import re
import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gio, GLib, GObject, Gtk, Nautilus  # noqa: E402

CHOICES = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'smb-anonymous.json')
# What the SMB service of GNOME asks for, in its own words: a share of a server, or the list of the shares.
QUESTIONS = ('Authentication Required\nEnter user and password for share “%s” on “%s”:',
             'Authentication Required\nEnter user and password for “%s”:')
# Only SMB offers both an anonymous connection and a domain.
SMB = Gio.AskPasswordFlags.ANONYMOUS_SUPPORTED | Gio.AskPasswordFlags.NEED_DOMAIN


def place_of(message):
    """The place that a question is about, as « server/share », or None."""
    translated = gettext.translation('gvfs', fallback=True).gettext
    for question in QUESTIONS:
        for words in (translated(question), question):
            # A language may put the server first.
            order = [int(number or place) for place, number in enumerate(re.findall(r'%(?:(\d)\$)?s', words), 1)]
            pattern = '(.+)'.join(map(re.escape, re.split(r'%(?:\d\$)?s', words)))
            found = re.fullmatch(pattern, message, re.DOTALL)
            if found:
                names = dict(zip(order, found.groups()))
                return key(names.get(2, names[1]), names[1] if 2 in names else '')
    return None


def key(server, share):
    # SMB names are the same in upper and lower case.
    return f'{server}/{share}'.casefold()


class Anonymous:
    """The places to open without an account."""

    def __init__(self):
        try:
            with open(CHOICES, encoding='utf-8') as file:
                self.places = {str(place) for place in json.load(file)}
        except FileNotFoundError:
            self.places = set()
        except (OSError, ValueError, TypeError) as error:
            print(f'nautilus-plus: no anonymous share is known, as {CHOICES} cannot be read: {error}', file=sys.stderr)
            self.places = set()
        # The signals of a class exist once it is used.
        Gio.MountOperation()
        GObject.add_emission_hook(Gio.MountOperation, 'ask-password', self.on_question)

    def on_question(self, operation, message, _user, _domain, flags):
        """Before Files shows its window."""
        try:
            place = place_of(message) if flags & SMB == SMB else None
            if place:
                self.follow(operation, message, place)
        except Exception as error:  # The question must be shown, whatever happens here.
            print(f'nautilus-plus: the SMB question is left as it is: {error!r}', file=sys.stderr)
        return True

    def follow(self, operation, message, place):
        if not hasattr(operation, 'nautilus_plus_place'):
            operation.connect('reply', self.on_reply)
        elif operation.nautilus_plus_place == place:
            # Asked again for the same connection: the server refused. Only the user can answer now.
            self.forget(place)
        operation.nautilus_plus_place = place
        if place in self.places:
            # The window is made right after this, and drawn later still: it is closed in between.
            GLib.idle_add(self.answer, message, priority=GLib.PRIORITY_HIGH)

    @staticmethod
    def answer(message):
        text = message.partition('\n')[2]
        for window in Gtk.Window.get_toplevels():
            # « Anonyme » is what this window proposes first.
            if isinstance(window, Gtk.Dialog) and find(window, lambda widget: isinstance(widget, Gtk.Label)
                                                               and widget.get_label() == text):
                window.response(Gtk.ResponseType.OK)
                break
        return GLib.SOURCE_REMOVE

    def on_reply(self, operation, result):
        if result != Gio.MountOperationResult.HANDLED:
            return
        if operation.get_anonymous():
            self.save(self.places | {operation.nautilus_plus_place})
        else:
            self.forget(operation.nautilus_plus_place)

    def forget(self, place):
        self.save(self.places - {place})

    def save(self, places):
        if places == self.places:
            return
        self.places = places
        try:
            os.makedirs(os.path.dirname(CHOICES), exist_ok=True)
            GLib.file_set_contents(CHOICES, json.dumps(sorted(places), ensure_ascii=False, indent=2).encode())
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the anonymous shares are not saved: {error}', file=sys.stderr)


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


class SmbMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_background_items(self, folder):
        if folder.get_uri_scheme() != 'smb':
            return []
        uri = GLib.Uri.parse(folder.get_uri(), GLib.UriFlags.NON_DNS)
        place = key(uri.get_host() or '', uri.get_path().strip('/').partition('/')[0])
        if place not in anonymous.places:
            return []
        item = Nautilus.MenuItem(name='SmbAnonymous::Forget', label='Redemander comment se connecter')
        item.connect('activate', self.forget, place)
        return [item]

    def forget(self, _item, place):
        anonymous.forget(place)
        window = Gio.Application.get_default().get_active_window()
        overlay = find(window, lambda widget: isinstance(widget, Adw.ToastOverlay))
        if overlay:
            overlay.add_toast(Adw.Toast(title='La question sera posée à la prochaine connexion', timeout=3))
        # Files keeps the menu of a folder until it reads it again.
        window.get_property('active-slot').activate_action('slot.reload', None)


anonymous = Anonymous()
