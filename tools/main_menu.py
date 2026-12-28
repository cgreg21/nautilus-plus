"""Adds the entries of the extensions to the main menu of Files, all in one group above « Préférences »."""

from gi.repository import Gio, GLib, Gtk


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


def sections_of(button):
    """The groups of the menu of a button, each with the names of its actions."""
    menu = button.get_menu_model() if isinstance(button, Gtk.MenuButton) else None
    sections = []
    for number in range(menu.get_n_items() if isinstance(menu, Gio.Menu) else 0):
        section = menu.get_item_link(number, 'section')
        actions = [section.get_item_attribute_value(place, 'action')
                   for place in range(section.get_n_items())] if section else []
        sections.append((section, [action.unpack() if action else '' for action in actions]))
    return sections


def add_entry(window, label, action):
    """Returns False when the menu of Files has changed too much."""
    button = find(window, lambda widget: any('app.preferences' in actions for _section, actions in sections_of(widget)))
    if not button:
        return False
    sections = sections_of(button)
    group = next((section for section, actions in sections
                  if actions and all('.nautilus-plus-' in name for name in actions)), None)
    if not group:
        group = Gio.Menu()
        place = next(number for number, (_section, actions) in enumerate(sections) if 'app.preferences' in actions)
        button.get_menu_model().insert_section(place, None, group)
    # Files loads the extensions in no particular order: the entries are sorted by name.
    labels = [group.get_item_attribute_value(place, 'label').unpack() for place in range(group.get_n_items())]
    group.insert(sum(GLib.utf8_collate(other, label) < 0 for other in labels), label, action)
    return True
