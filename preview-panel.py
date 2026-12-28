"""A panel on the right of the files that shows the selected one: its image or its first lines, and what is known of it.

nautilus-python loads this file when Files starts; it is linked into ~/.local/share/nautilus-python/extensions.
It opens from the view menu, for all the windows, and stays as it was left. Images, PDFs, videos and documents go
through the thumbnails of GNOME, made in a closed process: a harmful file does not reach Files. Nothing is done while
the panel is closed.
Files offers nothing for this to its extensions: its own widgets are used here, by the names it gives them. If a later
version renames them, the entry is missing and Files works as usual.
"""

import json
import os
import sys

import gi

gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
gi.require_version('GnomeDesktop', '4.0')
gi.require_version('Gtk', '4.0')
from gi.repository import Adw, Gdk, Gio, GLib, GnomeDesktop, GObject, Gtk, Pango  # noqa: E402

CHOICE = os.path.join(GLib.get_user_config_dir(), 'nautilus-plus', 'preview-panel.json')
PANEL = 'nautilus-plus-preview-panel'
# The entry goes under this one, in the view menu.
NEIGHBOUR = 'view.show-hidden-files'
# In pixels.
WIDTH, LEAST = 300, 200
ICON = 96
# What the files keep, at least.
FILES = 240
# Going through the files with the arrows only shows the one where it stops, in milliseconds.
PATIENCE = 120
# How much of a text is shown, in bytes.
TEXT = 64 * 1024
# A file of a server is downloaded to be shown: not beyond this, in bytes.
REMOTE = 20 * 1024 * 1024
ASKED = 'standard::icon,standard::size,standard::target-uri,time::modified,metadata::custom-icon'
# These lists lead to files that are elsewhere.
LISTS = ('recent', 'starred', 'trash')
# What Files, or the other extensions when they are there, say of a file.
FACTS = [('Type', 'type'), ('Taille', 'size'), ('Modifié', 'date_modified'), ('Dimensions', 'nautilus_plus_dimensions'),
         ('Durée', 'nautilus_plus_duration'), ('Git', 'nautilus_plus_git'), ('Étiquettes', 'nautilus_plus_tags')]


def every(widget, kind):
    """The widgets of this kind, among this one and those it contains."""
    if isinstance(widget, kind):
        yield widget
    child = widget.get_first_child()
    while child:
        yield from every(child, kind)
        child = child.get_next_sibling()


def group_of(menu, action):
    """The group of the menu that has this action, or None."""
    for number in range(menu.get_n_items() if menu else 0):
        group = menu.get_item_link(number, 'section')
        for place in range(group.get_n_items() if group else 0):
            found = group.get_item_attribute_value(place, 'action')
            if found and found.unpack() == action:
                return group
    return None


class Preview(Gtk.Box):
    """What the panel shows of one file."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=12,
                         margin_start=12, margin_end=12, width_request=LEAST - 24)
        self.item = self.file = None
        self.asked = None
        self.handler = 0
        self.shown = None
        self.factory = GnomeDesktop.DesktopThumbnailFactory.new(GnomeDesktop.DesktopThumbnailSize.XXLARGE)

        self.icon = Gtk.Image(pixel_size=ICON)
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.SCALE_DOWN)
        self.text = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, left_margin=9, right_margin=9,
                                 top_margin=9, bottom_margin=9, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        scrolled = Gtk.ScrolledWindow(child=self.text, css_classes=['card'], overflow=Gtk.Overflow.HIDDEN)
        self.stack = Gtk.Stack(vexpand=True)
        for name, child in ('icon', self.icon), ('picture', self.picture), ('text', scrolled):
            self.stack.add_named(child, name)
        self.name = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, justify=Gtk.Justification.CENTER, lines=3,
                              ellipsize=Pango.EllipsizeMode.MIDDLE, css_classes=['heading'])
        self.facts = Gtk.Grid(column_spacing=12, row_spacing=6, halign=Gtk.Align.CENTER)
        self.append(self.stack)
        about = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        about.append(self.name)
        about.append(self.facts)
        # In a low window, they scroll rather than make it higher.
        self.append(Gtk.ScrolledWindow(child=about, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                       propagate_natural_height=True))

    def show(self, count, item=None):
        """How many files are selected, and the one of the view when there is only one."""
        if item and item == self.item:
            return
        self.release()
        if item:
            self.item, self.file = item, item.get_property('file')
            # Also when the other extensions have found their values. The file has a signal too, but nautilus-python
            # drops what is connected to it whenever it shows the file to an extension.
            self.handler = item.connect('file-changed', self.on_changed)
            self.name.set_label(self.file.get_name())
            self.show_facts()
            self.look()
            return
        self.show_icon(Gio.ThemedIcon.new('edit-select-all-symbolic' if count else 'document-open-symbolic'), 64)
        self.name.set_label(f'{count:n} éléments sélectionnés' if count else 'Aucun fichier sélectionné')
        self.show_facts()

    def release(self):
        if self.asked:
            self.asked.cancel()
        if self.handler:
            self.item.disconnect(self.handler)
        self.item = self.file = self.asked = self.shown = None
        self.handler = 0
        self.picture.set_paintable(None)
        self.text.get_buffer().set_text('')

    def on_changed(self, _item):
        if self.file.is_gone():
            return
        self.name.set_label(self.file.get_name())
        self.show_facts()
        self.look()

    def show_facts(self):
        while self.facts.get_first_child():
            self.facts.remove(self.facts.get_first_child())
        row = 0
        for label, name in FACTS:
            value = (self.file.get_string_attribute(name) or '').strip() if self.file else ''
            if not value or name == 'size' and value in ('—', '--'):
                continue
            if name == 'size' and self.file.is_directory():
                label = 'Contenu'
            self.facts.attach(Gtk.Label(label=label, xalign=1, css_classes=['dim-label', 'caption']), 0, row, 1, 1)
            self.facts.attach(Gtk.Label(label=value, xalign=0, ellipsize=Pango.EllipsizeMode.END, tooltip_text=value,
                                        css_classes=['caption']), 1, row, 1, 1)
            row += 1

    def look(self):
        if self.asked:
            self.asked.cancel()
        self.asked = Gio.Cancellable()
        self.ask(self.file.get_location())

    def ask(self, location):
        location.query_info_async(ASKED, Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_LOW, self.asked, self.on_info,
                                  self.asked)

    def on_info(self, location, result, asked):
        try:
            info = location.query_info_finish(result)
        except GLib.Error:
            # Gone, unreadable, or no longer wanted.
            if not asked.is_cancelled():
                self.show_icon(Gio.ThemedIcon.new('text-x-generic'))
            return
        if asked.is_cancelled():
            return
        target = info.get_attribute_string('standard::target-uri')
        if target and location.get_uri_scheme() in LISTS:
            self.ask(Gio.File.new_for_uri(target))
            return
        # A server may not say the type: Files knows it.
        kind, size = self.file.get_mime_type() or '', info.get_size()
        modified = info.get_attribute_uint64('time::modified')
        # The same content is not read again when only the labels change.
        state = location.get_uri(), modified, size, info.get_attribute_string('metadata::custom-icon')
        if state == self.shown:
            return
        self.shown = state
        icon = info.get_icon()
        custom = info.get_attribute_string('metadata::custom-icon')
        if custom:
            icon = Gio.FileIcon.new(Gio.File.new_for_uri(custom))
        if kind == 'inode/directory' or not size or not location.is_native() and size > REMOTE:
            self.show_icon(icon)
            return
        uri = location.get_uri()
        ready = self.factory.lookup(uri, modified)
        if ready:
            self.show_picture(ready, icon)
        elif self.factory.can_thumbnail(uri, kind, modified):
            self.show_icon(icon)
            self.factory.generate_thumbnail_async(uri, kind, asked, self.on_thumbnail, (location, kind, modified, icon))
        else:
            self.show_text(location, kind, icon)

    def show_icon(self, icon, size=ICON):
        self.icon.set_pixel_size(size)
        self.icon.set_from_gicon(icon)
        self.stack.set_visible_child_name('icon')

    def show_picture(self, source, icon):
        try:
            self.picture.set_paintable(Gdk.Texture.new_from_filename(source))
        except GLib.Error:
            self.show_icon(icon)
            return
        self.stack.set_visible_child_name('picture')

    def on_thumbnail(self, factory, result, about):
        location, kind, modified, icon = about
        uri = location.get_uri()
        try:
            image = factory.generate_thumbnail_finish(result)
        except GLib.Error as error:
            if not error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                # It is not tried again until the file changes.
                factory.create_failed_thumbnail_async(uri, modified, None, None)
                if self.shown and self.shown[0] == uri:
                    self.show_text(location, kind, icon)
            return
        # Kept for the next time, by Files too.
        factory.save_thumbnail_async(image, uri, modified, None, None)
        if self.shown and self.shown[0] == uri:
            self.picture.set_paintable(Gdk.Texture.new_for_pixbuf(image))
            self.stack.set_visible_child_name('picture')

    def show_text(self, location, kind, icon):
        self.show_icon(icon)
        if Gio.content_type_is_a(kind, 'text/plain'):
            location.read_async(GLib.PRIORITY_LOW, self.asked, self.on_open, self.asked)

    def on_open(self, location, result, asked):
        try:
            location.read_finish(result).read_bytes_async(TEXT, GLib.PRIORITY_LOW, asked, self.on_text, asked)
        except GLib.Error:  # Not readable: its icon stays.
            pass

    def on_text(self, stream, result, asked):
        try:
            data = stream.read_bytes_finish(result).get_data() or b''
        except GLib.Error:
            return
        if asked.is_cancelled() or b'\0' in data:
            return
        text = data.decode('utf-8', 'replace')
        # The last character may be cut in the middle.
        self.text.get_buffer().set_text(text.rstrip('\ufffd') + '\n…' if len(data) == TEXT else text)
        self.stack.set_visible_child_name('text')


class Panel:
    """The panel of one window. It follows the selection of the open tab."""

    def __init__(self, choice, window, toolbar, tabs, split, groups):
        self.choice = choice
        self.window = window
        self.split = split
        self.slot = self.model = None
        self.handlers = []
        self.waiting = 0
        self.is_open = False
        self.preview = None

        self.paned = Gtk.Paned(resize_start_child=True, resize_end_child=False, shrink_start_child=False,
                               shrink_end_child=False)
        toolbar.set_content(None)
        self.paned.set_start_child(tabs)
        toolbar.set_content(self.paned)
        self.paned.connect('notify::max-position', self.on_size)
        # Only the mouse chooses the width: a small window may reduce it for a while.
        for controller in self.paned.observe_controllers():
            if isinstance(controller, Gtk.GestureDrag):
                controller.connect('drag-end', self.on_drag)

        self.action = Gio.SimpleAction.new_stateful(PANEL, None, GLib.Variant('b', choice.is_open))
        self.action.connect('activate', lambda *_: choice.switch())
        window.add_action(self.action)
        for group in groups:
            group.append('Panneau d’aperçu', f'win.{PANEL}')

        window.connect('notify::active-slot', self.on_tab)
        # There is no room for it in a narrow window.
        split.connect('notify::collapsed', self.show)
        self.show()

    def show(self, *_):
        is_open = self.choice.is_open and not self.split.get_collapsed()
        self.action.set_state(GLib.Variant('b', self.choice.is_open))
        self.action.set_enabled(not self.split.get_collapsed())
        if is_open == self.is_open:
            return
        self.is_open = is_open
        if is_open:
            self.preview = Preview()
            self.paned.set_end_child(self.preview)
        else:
            self.close()
        self.on_tab()

    def close(self):
        if self.preview:
            self.preview.release()
            self.paned.set_end_child(None)
            self.preview = None

    def width(self):
        """The one of the panel, with its margins."""
        return self.paned.get_property('max-position') + LEAST - self.paned.get_position()

    def on_size(self, *_):
        if self.is_open and self.width() != self.choice.width:
            # Not while the window gives everything its place.
            GLib.idle_add(self.place, priority=GLib.PRIORITY_HIGH_IDLE)

    def place(self):
        if self.is_open:
            self.paned.set_position(max(self.paned.get_property('max-position') + LEAST - self.choice.width, FILES))
        return GLib.SOURCE_REMOVE

    def on_drag(self, *_):
        if self.is_open:
            self.choice.keep_width(max(self.width(), LEAST))

    def on_tab(self, *_):
        self.release()
        self.slot = self.window.get_property('active-slot') if self.is_open else None
        if self.slot:
            # The icon is the one of the button that changes the view.
            self.listen(self.slot, 'notify::location', 'notify::loading', 'notify::icon-name')
            self.later()

    def listen(self, source, *signals):
        self.handlers += [(source, source.connect(signal, self.later)) for signal in signals]

    def release(self):
        for source, handler in self.handlers:
            source.disconnect(handler)
        self.handlers = []
        self.slot = self.model = None
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0

    def on_destroy(self):
        self.release()
        self.is_open = False
        self.close()

    def later(self, *_):
        if self.waiting:
            GLib.source_remove(self.waiting)
        self.waiting = GLib.timeout_add(PATIENCE, self.update)

    def update(self):
        self.waiting = 0
        view = next(every(self.slot, (Gtk.GridView, Gtk.ColumnView)), None)
        # An empty list counts as false: it is only compared with None.
        model = view.get_model() if view else None
        if model != self.model:
            for source, handler in [pair for pair in self.handlers if pair[0] == self.model]:
                source.disconnect(handler)
            self.handlers = [pair for pair in self.handlers if pair[0] != self.model]
            self.model = model
            if model is not None:
                self.listen(model, 'selection-changed', 'items-changed')
        if model is None:
            self.preview.show(0)
        else:
            selection = model.get_selection()
            count = selection.get_size()
            self.preview.show(count, self.item(selection.get_nth(0)) if count == 1 else None)
        return GLib.SOURCE_REMOVE

    def item(self, position):
        # In the list view, a folder can be unfolded: the file is one level down.
        item = self.model.get_item(position)
        return item.get_item() if isinstance(item, Gtk.TreeListRow) else item


class Choice:
    """Whether the panel is open, and its width, in all the windows."""

    def __init__(self):
        self.panels = {}
        self.is_open, self.width = False, WIDTH
        try:
            with open(CHOICE, encoding='utf-8') as file:
                kept = json.load(file)
            self.is_open, self.width = kept.get('open') is True, max(int(kept.get('width', WIDTH)), LEAST)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f'nautilus-plus: the preview panel is closed, as {CHOICE} cannot be read: {error}', file=sys.stderr)
        application = Gio.Application.get_default()
        application.connect('window-added', self.follow)
        for window in application.get_windows():
            self.follow(application, window)

    def follow(self, _application, window):
        if GObject.type_name(window) != 'NautilusWindow':
            return
        tabs = next(every(window, Adw.TabView), None)
        toolbar = tabs.get_ancestor(Adw.ToolbarView) if tabs else None
        split = next(every(window, Adw.OverlaySplitView), None)
        # Files has this menu twice: at the top, and at the bottom of a narrow window.
        popovers = [button.get_popover() for button in every(window, Adw.SplitButton)]
        groups = [group_of(popover.get_menu_model(), NEIGHBOUR) for popover in popovers
                  if isinstance(popover, Gtk.PopoverMenu)]
        groups = [group for group in groups if isinstance(group, Gio.Menu)]
        if not (toolbar and toolbar.get_content() == tabs and split and groups):
            print('nautilus-plus: no preview panel, the window of Files has changed', file=sys.stderr)
            return
        self.panels[window] = Panel(self, window, toolbar, tabs, split, groups)
        window.connect('destroy', lambda window: self.panels.pop(window).on_destroy())

    def switch(self):
        self.is_open = not self.is_open
        for panel in self.panels.values():
            panel.show()
        self.save()

    def keep_width(self, width):
        if width != self.width:
            self.width = width
            self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(CHOICE), exist_ok=True)
            GLib.file_set_contents(CHOICE, json.dumps({'open': self.is_open, 'width': self.width}).encode())
        except (OSError, GLib.Error) as error:
            print(f'nautilus-plus: the state of the preview panel is not saved: {error}', file=sys.stderr)


def start():
    global choice
    choice = Choice()
    return GLib.SOURCE_REMOVE


# Once Files is ready, but before its first window.
GLib.idle_add(start, priority=GLib.PRIORITY_HIGH)
