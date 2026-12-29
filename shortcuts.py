"""Keyboard shortcuts for the entries that nautilus-plus adds to Files, and a window to change them.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
A shortcut does what the entry of the menu does, and only where the menu offers it. The window opens from the main menu.
Files offers nothing for this to its extensions: its own widgets are used here, by the names it gives them. If a later
version renames them, the shortcuts or the entry are missing and Files works as usual.
"""

import json
import os
import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Nautilus  # noqa: E402

# Only what differs from the usual shortcuts. An empty one is removed.
CHOICES = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'shortcuts.json')
CONSOLE = 'view.current-directory-console'
OPEN = 'nautilus-plus-shortcuts'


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


class Command:
    """Something that a shortcut does: an entry of one of our menus, or an action of Files."""

    def __init__(self, key, label, usual='', provider=None, entries=(), action=None):
        self.key = key
        self.label = label
        self.usual = usual
        self.provider = provider
        # The names of the entry in the menu of the selection, and in the one of the open folder.
        self.entries = entries
        self.action = action

    def run(self, slot):
        """Returns False when there is nothing to do here."""
        view = find(slot, lambda widget: GObject.type_name(widget) == 'NautilusFilesView')
        if self.action:
            # The actions of the window work everywhere, even where there are no files.
            place = slot if self.action.startswith('win.') else view
            return bool(place) and place.activate_action(self.action, None)
        files, folder = selected(slot), slot.get_property('location')
        items = self.provider.get_file_items(files) if files and hasattr(self.provider, 'get_file_items') else []
        if folder and hasattr(self.provider, 'get_background_items'):
            items = items + self.provider.get_background_items(Nautilus.FileInfo.create_for_uri(folder.get_uri()))
        names = {item.get_property('name'): item for item in flat(items)}
        for entry in self.entries:
            if entry in names:
                names[entry].activate()
                return True
        return False


def flat(items):
    for item in items:
        yield item
        menu = item.get_property('menu')
        if menu:
            yield from flat(menu.get_items())


def selected(slot):
    view = find(slot, lambda widget: isinstance(widget, (Gtk.GridView, Gtk.ColumnView)))
    model = view.get_model() if view else None
    if model is None:
        return []
    selection = model.get_selection()
    rows = [model.get_item(selection.get_nth(number)) for number in range(selection.get_size())]
    # In the list view, a folder can be unfolded: the file is one level down.
    items = [row.get_item() if isinstance(row, Gtk.TreeListRow) else row for row in rows]
    return [item.get_property('file') for item in items if item and item.find_property('file')]


def commands():
    """By group. An extension that is not installed has no shortcuts."""
    def provider(module, name):
        return getattr(sys.modules.get(module), name, lambda: None)()

    copy, code = provider('copy-path', 'CopyPathMenu'), provider('open-in-code', 'OpenInCodeMenu')
    new, checksum = provider('new-file', 'NewFileMenu'), provider('checksum', 'ChecksumMenu')
    images, tags = provider('image-actions', 'ImageMenu'), provider('color-tags', 'TagMenu')
    search, move = provider('find-by-color', 'FindByColorMenu'), provider('move-to', 'MoveMenu')
    paste = provider('paste-text', 'PasteTextMenu')
    go = [Command('go-to-folder', 'Aller à un dossier', '<Control>g', action='win.nautilus-plus-go-to-folder')]
    groups = [
        ('Dossier', [
            *(go if 'go-to-folder' in sys.modules else []),
            Command('console', 'Ouvrir dans la console', 'F4', action=CONSOLE),
            Command('code', 'Ouvrir dans VS Code', '<Control><Alt>e', code,
                    ('OpenInCode::Selection', 'OpenInCode::Open')),
            Command('new-file', 'Nouveau fichier vide', '<Control><Alt>n', new, ('NewFile::Open',)),
            Command('paste-text', 'Coller le texte en fichier', '', paste, ('PasteText::Open',)),
            Command('find-by-color', 'Rechercher par couleur', '<Control><Alt>f', search, ('FindByColor::Open',)),
        ]),
        ('Sélection', [
            Command('copy-path', 'Copier le chemin complet', '<Control><Alt>c', copy,
                    ('CopyPath::SelectionPath', 'CopyPath::OpenPath')),
            Command('copy-name', 'Copier le nom', '', copy, ('CopyPath::SelectionName', 'CopyPath::OpenName')),
            Command('copy-shell', 'Copier le chemin pour le terminal', '', copy,
                    ('CopyPath::SelectionShell', 'CopyPath::OpenShell')),
            Command('move-to', 'Déplacer vers un autre dossier', '<Control><Alt>m', move, ('MoveTo::Other',)),
            Command('checksum', 'Somme de contrôle', '', checksum, ('Checksum::Selection',)),
        ]),
        ('Étiquettes', [Command(f'tag-{key}', label, '', tags, (f'ColorTags::{key}',))
                        for key, label in getattr(sys.modules.get('color-tags'), 'CHOICES', [])]),
        ('Images', [Command(f'image-{action}-{value}', label, '', images, (f'ImageActions::{action}{value}',))
                    for label, action, value in getattr(sys.modules.get('image-actions'), 'ACTIONS', [])]),
    ]
    groups = [(title, [one for one in group if one.provider or one.action]) for title, group in groups]
    return [(title, group) for title, group in groups if group]


def simple(keyval, state):
    """The same shortcut is always written the same way."""
    return Gdk.keyval_to_lower(keyval), state & Gtk.accelerator_get_default_mod_mask()


def keys_of(trigger):
    if isinstance(trigger, Gtk.AlternativeTrigger):
        return keys_of(trigger.get_first()) + keys_of(trigger.get_second())
    return [simple(trigger.get_keyval(), trigger.get_modifiers())] if isinstance(trigger, Gtk.KeyvalTrigger) else []


class Shortcuts:
    """The shortcuts of all the windows."""

    def __init__(self):
        self.application = Gio.Application.get_default()
        self.groups = commands()
        self.commands = [command for _title, group in self.groups for command in group]
        self.controllers = {}
        try:
            with open(CHOICES, encoding='utf-8') as file:
                self.choices = {key: str(value) for key, value in json.load(file).items()}
        except FileNotFoundError:
            self.choices = {}
        except (OSError, ValueError, AttributeError) as error:
            print(f'nautilus-plus: the usual shortcuts, as {CHOICES} cannot be read: {error}', file=sys.stderr)
            self.choices = {}
        self.application.connect('window-added', self.follow)
        for window in self.application.get_windows():
            self.follow(self.application, window)

    def follow(self, _application, window):
        if not window.find_property('active-slot'):
            return
        controller = Gtk.ShortcutController(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        window.add_controller(controller)
        self.controllers[window] = controller
        window.connect('destroy', lambda window: self.controllers.pop(window, None))
        self.fill(window)

        action = Gio.SimpleAction(name=OPEN)
        action.connect('activate', lambda *_: Settings(self, window))
        window.add_action(action)
        self.add_entry(window)

    def add_entry(self, window):
        """Under « Raccourcis clavier » in the main menu."""
        def section_of(button):
            menu = button.get_menu_model() if isinstance(button, Gtk.MenuButton) else None
            for number in range(menu.get_n_items() if menu else 0):
                section = menu.get_item_link(number, 'section')
                for place in range(section.get_n_items() if section else 0):
                    action = section.get_item_attribute_value(place, 'action')
                    if action and action.unpack() == 'app.shortcuts' and isinstance(section, Gio.Menu):
                        return section, place
            return None

        button = find(window, section_of)
        if button:
            section, place = section_of(button)
            section.insert(place + 1, 'Raccourcis de Nautilus Plus', f'win.{OPEN}')

    def keys(self, command):
        """The key and its modifiers, or None."""
        found, keyval, state = Gtk.accelerator_parse(self.choices.get(command.key, command.usual))
        return simple(keyval, state) if found and keyval else None

    def fill(self, window):
        controller = self.controllers[window]
        for shortcut in list(controller):
            controller.remove_shortcut(shortcut)
        for command in self.commands:
            keys = self.keys(command)
            if keys:
                controller.add_shortcut(Gtk.Shortcut(trigger=Gtk.KeyvalTrigger.new(*keys),
                                                     action=Gtk.CallbackAction.new(self.on_shortcut, command)))

    def on_shortcut(self, window, _arguments, command):
        focus = window.get_focus()
        # Not behind a dialog or a menu, nor while a file is being renamed.
        if window.get_visible_dialog() or focus and focus.get_ancestor(Gtk.Popover):
            return False
        slot = window.get_property('active-slot')
        if slot and not command.run(slot):
            overlay = find(window, lambda widget: isinstance(widget, Adw.ToastOverlay))
            if overlay:
                overlay.add_toast(Adw.Toast(title=f'{command.label} : impossible ici', timeout=2, use_markup=False))
        return True

    def choose(self, choices):
        self.choices = {command.key: choices[command.key] for command in self.commands
                        if choices.get(command.key, command.usual) != command.usual}
        for window in self.controllers:
            self.fill(window)
        try:
            os.makedirs(os.path.dirname(CHOICES), exist_ok=True)
            GLib.file_set_contents(CHOICES, json.dumps(self.choices, indent=2).encode())
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the shortcuts are not saved: {error}', file=sys.stderr)

    def refusal(self, window, command, keys):
        """Why a command cannot have these keys, or None."""
        name = Gtk.accelerator_get_label(*keys)
        strong = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK
        if not keys[1] & strong and not Gdk.KEY_F1 <= keys[0] <= Gdk.KEY_F35:
            return f'{name} sert à écrire ou à se déplacer : ajouter Ctrl, Alt ou Super, ou prendre une touche F1 à F12.'
        for other in self.commands:
            if other is not command and self.keys(other) == keys:
                return f'{name} sert déjà à « {other.label} ».'
        return f'{name} est déjà pris par Nautilus.' if self.is_taken(window, keys) else None

    def is_taken(self, window, keys):
        def takes(widget):
            return any(keys in keys_of(shortcut.get_trigger())
                       for controller in widget.observe_controllers()
                       if isinstance(controller, Gtk.ShortcutController) and controller != self.controllers[window]
                       for shortcut in controller)

        return find(window, takes) is not None


class Settings:
    """The window that shows the shortcuts and changes them."""

    def __init__(self, shortcuts, window):
        self.shortcuts = shortcuts
        self.window = window
        self.labels = {}
        page = Adw.PreferencesPage()
        for title, group in shortcuts.groups:
            box = Adw.PreferencesGroup(title=title)
            for command in group:
                row = Adw.ActionRow(title=command.label, use_markup=False, activatable=True)
                self.labels[command] = Gtk.Label(css_classes=['dim-label'])
                row.add_suffix(self.labels[command])
                row.connect('activated', self.record, command)
                box.add(row)
            page.add(box)
        box = Adw.PreferencesGroup()
        reset = Adw.ButtonRow(title='Rétablir les raccourcis d’origine')
        reset.connect('activated', lambda _row: self.choose({}))
        box.add(reset)
        page.add(box)
        self.show()
        self.dialog = Adw.PreferencesDialog(title='Raccourcis de Nautilus Plus', content_height=640)
        self.dialog.add(page)
        self.dialog.present(window)

    def show(self):
        for command, label in self.labels.items():
            keys = self.shortcuts.keys(command)
            label.set_label(Gtk.accelerator_get_label(*keys) if keys else 'Aucun')

    def choose(self, choices):
        self.shortcuts.choose(choices)
        self.show()

    def record(self, _row, command):
        dialog = Adw.AlertDialog(heading=command.label, body='Appuyer sur les touches du nouveau raccourci.')
        dialog.add_response('cancel', 'Annuler')
        dialog.add_response('none', 'Aucun raccourci')
        dialog.set_close_response('cancel')
        # Before the buttons. The window behind gets no key as long as a dialog is open.
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self.on_key, dialog, command)
        dialog.add_controller(keys)
        dialog.connect('response::none', lambda *_: self.choose({**self.shortcuts.choices, command.key: ''}))
        dialog.present(self.dialog)

    def on_key(self, controller, keyval, _keycode, state, dialog, command):
        state &= Gtk.accelerator_get_default_mod_mask()
        # These move between the buttons.
        if not state & ~Gdk.ModifierType.SHIFT_MASK and keyval in (
                Gdk.KEY_Escape, Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space, Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab,
                Gdk.KEY_Left, Gdk.KEY_Right):
            return Gdk.EVENT_PROPAGATE
        # Only a modifier, so far.
        if controller.get_current_event().is_modifier():
            return Gdk.EVENT_PROPAGATE
        keys = simple(keyval, state)
        why = self.shortcuts.refusal(self.window, command, keys)
        if why:
            dialog.set_body(why)
        else:
            self.choose({**self.shortcuts.choices, command.key: Gtk.accelerator_name(*keys)})
            dialog.close()
        return Gdk.EVENT_STOP


def start():
    global shortcuts
    # Every extension is loaded by now.
    shortcuts = Shortcuts()
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
