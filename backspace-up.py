"""Backspace opens the parent folder in Files, like Alt+Up.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
Files offers nothing for this to its extensions: its own action is used here, by the name it gives it. If a later version
renames it, Backspace does nothing and Files works as usual.
"""

import gi

gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

PARENT = 'slot.up'


class BackspaceUp:
    """The Backspace key of one window."""

    def __init__(self, window):
        self.window = window
        self.held = self.repeated = False
        # Before the focused widget: only looks whether the key is held down.
        watch = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        watch.connect('key-pressed', self.on_press)
        watch.connect('key-released', self.on_release)
        window.add_controller(watch)
        # After the focused widget, which gets the key first.
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.on_key)
        window.add_controller(keys)
        # A key released in another window is not seen here.
        window.connect('notify::is-active', self.on_active)

    def on_press(self, _keys, keyval, _keycode, _state):
        if keyval == Gdk.KEY_BackSpace:
            self.repeated, self.held = self.held, True
        return Gdk.EVENT_PROPAGATE

    def on_release(self, _keys, keyval, _keycode, _state):
        if keyval == Gdk.KEY_BackSpace:
            self.held = False

    def on_active(self, _window, _property):
        self.held = False

    def on_key(self, _keys, keyval, _keycode, state):
        if keyval != Gdk.KEY_BackSpace or state & Gtk.accelerator_get_default_mod_mask():
            return Gdk.EVENT_PROPAGATE
        # Held down to clear the search, the key must not go on through the parent folders once the search closes.
        if self.repeated:
            return Gdk.EVENT_STOP
        # In a text field (renaming, search, location bar), Backspace erases, even when nothing is left to erase.
        if isinstance(self.window.get_focus(), (Gtk.Editable, Gtk.TextView)):
            return Gdk.EVENT_PROPAGATE
        return self.window.activate_action(PARENT, None)


def follow(_application, window):
    # The signals connected above keep it alive as long as the window.
    BackspaceUp(window)


def start():
    application = Gio.Application.get_default()
    application.connect('window-added', follow)
    for window in application.get_windows():
        follow(application, window)
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
