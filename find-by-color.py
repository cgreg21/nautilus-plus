"""« Rechercher par couleur… » in the menu of the open folder: a window that lists the files with a color tag.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
Files does not let extensions add to its own search. The tags are those of color-tags.py, found by tools/find-tags.py.
"""

import json
import os
import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Nautilus  # noqa: E402

# The link leads back to the project.
FIND = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'tools', 'find-tags.py')
HOME = GLib.get_home_dir()
# More would be slow to show, and nobody reads that far.
MOST = 1000


def colors():
    """Name of the icon, tag and sign, as color-tags.py has them."""
    return getattr(sys.modules.get('color-tags'), 'COLORS', [])


def short(path):
    return '~' + path[len(HOME):] if path == HOME or path.startswith(HOME + '/') else path


class Search:
    """The window of one search. All the colors are found at once: changing the color does not search again."""

    def __init__(self, folder):
        self.found = []
        self.process = None
        self.stop = None
        self.color = colors()[0][1]
        self.icons = {tag: f'nautilus-plus-{key}' for key, tag, _sign in colors()}

        choices = Gtk.Box(css_classes=['linked'], halign=Gtk.Align.CENTER)
        first = None
        for _key, tag, _sign in colors():
            button = Gtk.ToggleButton(child=Gtk.Image(icon_name=self.icons[tag]), tooltip_text=tag, group=first)
            button.update_property([Gtk.AccessibleProperty.LABEL], [tag])
            first = first or button
            button.connect('toggled', self.on_color, tag)
            choices.append(button)

        # Everywhere at home, or only in the folder that was open.
        self.places = [HOME] + ([folder] if folder and folder != HOME else [])
        names = ['Dossier personnel'] + [GLib.path_get_basename(place) for place in self.places[1:]]
        place = Gtk.DropDown(model=Gtk.StringList.new(names), tooltip_text='Où chercher', halign=Gtk.Align.CENTER,
                             visible=len(names) > 1)
        place.connect('notify::selected', lambda place, _property: self.start(self.places[place.get_selected()]))

        self.rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=['boxed-list'],
                                valign=Gtk.Align.START)
        self.rows.connect('row-activated', lambda _rows, row: self.open(row.path))
        self.count = Gtk.Label(css_classes=['dim-label'])
        self.spinner = Adw.Spinner()
        state = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        state.append(self.spinner)
        state.append(self.count)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=18,
                          margin_start=12, margin_end=12)
        for widget in (choices, place, state, self.rows):
            content.append(widget)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=Adw.Clamp(child=content, maximum_size=700),
                                                          hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        self.window = Adw.Window(title='Recherche par couleur', content=view, default_width=620, default_height=640,
                                 application=Gio.Application.get_default())
        self.window.connect('close-request', self.on_close)
        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string('Escape|<Control>w'),
                                       action=Gtk.NamedAction.new('window.close')))
        self.window.add_controller(keys)
        first.set_active(True)
        self.start(HOME)
        self.window.present()

    def on_close(self, _window):
        self.end()
        return False

    def end(self):
        if self.process:
            self.stop.cancel()
            self.process.force_exit()
            self.process = None

    def start(self, place):
        self.end()
        self.found = []
        self.rows.remove_all()
        self.stop = Gio.Cancellable()
        self.process = Gio.Subprocess.new(['/usr/bin/python3', FIND, place], Gio.SubprocessFlags.STDOUT_PIPE)
        lines = Gio.DataInputStream.new(self.process.get_stdout_pipe())
        lines.read_line_async(GLib.PRIORITY_DEFAULT_IDLE, self.stop, self.on_line, self.stop)
        self.tell()

    def on_line(self, lines, result, stop):
        try:
            line = lines.read_line_finish(result)[0]
        except GLib.Error:
            line = None
        # Closed, or another place was chosen since then.
        if stop.is_cancelled():
            return
        # At the end, it is empty.
        if not line:
            self.process = None
        else:
            item = json.loads(line)
            self.found.append(item)
            if self.color in item['tags']:
                self.add(item)
            lines.read_line_async(GLib.PRIORITY_DEFAULT_IDLE, stop, self.on_line, stop)
        self.tell()

    def on_color(self, button, tag):
        if button.get_active() and tag != self.color:
            self.color = tag
            self.rows.remove_all()
            for item in [item for item in self.found if tag in item['tags']][:MOST]:
                self.add(item)
            self.tell()

    def tell(self):
        number = sum(self.color in item['tags'] for item in self.found)
        self.spinner.set_visible(bool(self.process))
        self.rows.set_visible(number > 0)
        if number:
            text = '1 élément' if number == 1 else f'{number} éléments'
            self.count.set_label(text + (f', dont les {MOST} premiers' if number > MOST else ''))
        else:
            self.count.set_label('Recherche…' if self.process else f'Aucun élément avec l’étiquette « {self.color} »')

    def add(self, item):
        if self.rows.get_last_child() and self.rows.get_last_child().get_index() + 1 >= MOST:
            return
        path = item['path']
        row = Adw.ActionRow(title=GLib.path_get_basename(path), subtitle=short(os.path.dirname(path)), use_markup=False,
                            activatable=True, title_lines=1, subtitle_lines=1, tooltip_text=short(path))
        row.path = path
        kind = 'inode/directory' if item['is_folder'] else Gio.content_type_guess(path, None)[0]
        row.add_prefix(Gtk.Image(gicon=Gio.content_type_get_icon(kind), pixel_size=32))
        for tag in item['tags']:
            if tag in self.icons:
                row.add_suffix(Gtk.Image(icon_name=self.icons[tag], tooltip_text=tag))
        show = Gtk.Button(icon_name='folder-open-symbolic', tooltip_text='Afficher dans le dossier',
                          valign=Gtk.Align.CENTER, css_classes=['flat'])
        show.connect('clicked', lambda _button: self.show(path))
        row.add_suffix(show)
        self.rows.append(row)

    def open(self, path):
        context = Gdk.Display.get_default().get_app_launch_context()
        Gio.AppInfo.launch_default_for_uri_async(Gio.File.new_for_path(path).get_uri(), context, None, self.on_opened)

    def on_opened(self, _source, result):
        try:
            Gio.AppInfo.launch_default_for_uri_finish(result)
        except GLib.Error as error:
            dialog = Adw.AlertDialog(heading='Ouverture impossible', body=error.message)
            dialog.add_response('close', 'Fermer')
            dialog.present(self.window)

    def show(self, path):
        """Files answers this itself: it opens the folder with the file selected."""
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call(
            'org.freedesktop.FileManager1', '/org/freedesktop/FileManager1', 'org.freedesktop.FileManager1',
            'ShowItems', GLib.Variant('(ass)', ([Gio.File.new_for_path(path).get_uri()], '')), None,
            Gio.DBusCallFlags.NONE, -1, None, None)


class FindByColorMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_background_items(self, folder):
        if not colors():
            return []
        item = Nautilus.MenuItem(name='FindByColor::Open', label='Rechercher par couleur…')
        path = folder.get_location().get_path() if folder.get_uri_scheme() == 'file' else None
        item.connect('activate', lambda _item: Search(path))
        return [item]
