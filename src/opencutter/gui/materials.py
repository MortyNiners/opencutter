# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 OpenCutter contributors
"""The Material list: searchable, grouped by Material Type, with Recent on top.

Each row shows, on a dim second line, the settings of the preset that picking the material
selects (the Send panel computes the line with the rule it then applies). The Basic set's note
says what it holds; on a machine where none of its rows was cut (the CAMEO 4 Plus and Pro get
the CAMEO 4's rows, not verified on them) it says where the rows come from and to start light
instead (BASIC_NOTE_UNTESTED), and nothing about testing.

A machine whose view of the presets is empty (no Basic set for it, no rows for it in the
presets file) gets the empty state instead: "No materials for this machine yet", which points to
Cut Settings, and the button Use Cut Settings (the signal ``use-cut-settings``): the Send panel
then takes its settings from Cut Settings, which the user sets, starting light.

The Basic set's material names and types are shown in the window's language (a presets file's
own names stay as written), and the search finds a material by either name.

A paper named with a US basis weight ("Card Stock 65 lb") shows its approximate metric weight
beside the name ("~175 g/m²", presets.weight: our own conversion, rounded to 5 g/m²); the name
itself is the material's key and stays as written. The search also finds such a paper by its
weight in g/m² (within 10 g/m², or inside its range): always for a weight with its unit ("180 g",
"~180 g/m²"), and for a plain number ("180") only when no name has it, so that a number in a
name is found, and picked with Enter, exactly as before."""
from __future__ import annotations

from collections.abc import Callable

from gi.repository import GObject, Gtk, Pango

from opencutter.i18n import N_, NC_, _, material_label, pgettext
from opencutter.presets.model import PresetStore
from opencutter.presets.weight import matches_weight, metric_weight

from .sending import NO_MATERIALS, NO_MATERIALS_HINT
from .widgets import label

USE_CUT_SETTINGS = N_("Use Cut Settings")
RECENT = N_("Recent")                  # the group of the materials used last
OTHER = N_("Other")                    # the group of a material without a Material Type

BASIC_NOTE = N_("Basic set: one vinyl cut setting and a Sketch Pen starting point. For other "
                "materials, start from the closest one and adjust Speed, Force and Blade Depth "
                "in Cut Settings, then make a Test Cut.")
# The Basic set on a machine where none of its settings was cut (the CAMEO 4 Plus and Pro get
# the CAMEO 4's rows, not verified on them): where they come from, and to start light
BASIC_NOTE_UNTESTED = N_("Basic set from the CAMEO 4. Start light: adjust Speed, Force and "
                         "Blade Depth in Cut Settings, then make a Test Cut.")

# The approximate metric weight of a paper named with a US basis weight (presets.weight)
WEIGHT_CONTEXT = "paper weight"
# Translators: the approximate weight of a paper in grams per square metre, beside its name
# ("Card Stock 65 lb  ~175 g/m²"). Keep it short: the list has little room.
WEIGHT = NC_("paper weight", "~{weight} g/m²")
# Translators: like "~{weight} g/m²", for a paper sold in a range of weights ("~285–330 g/m²")
WEIGHT_RANGE = NC_("paper weight", "~{low}–{high} g/m²")


def weight_text(material: str | None) -> str:
    """The approximate metric weight shown beside ``material`` ("~175 g/m²", "~285–330 g/m²"),
    or '' when its name gives none."""
    weight = metric_weight(material)
    if weight is None:
        return ""
    low, high = weight
    if low == high:
        return pgettext(WEIGHT_CONTEXT, WEIGHT).format(weight=low)
    return pgettext(WEIGHT_CONTEXT, WEIGHT_RANGE).format(low=low, high=high)


class MaterialPicker(Gtk.Popover):
    """Searchable material list grouped by Material Type, with Recent on top."""

    __gtype_name__ = "OpenCutterMaterialPicker"
    __gsignals__ = {
        "picked": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "use-cut-settings": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        """Create the (empty) popover; ``set_data`` fills it."""
        super().__init__(has_arrow=False)
        self.add_css_class("material-picker")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_size_request(320, -1)
        self._search = Gtk.SearchEntry(placeholder_text=_("Search materials"))
        self._search.update_property([Gtk.AccessibleProperty.LABEL], [_("Search materials")])
        self._search.connect("search-changed", self._on_search)
        self._search.connect("activate", self._on_search_activate)
        box.append(self._search)

        self._basic = Gtk.Box(spacing=8)
        self._basic.add_css_class("inline-alert")
        self._basic.add_css_class("info")
        self._basic.append(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        note = label(_(BASIC_NOTE), "caption", wrap=True)
        note.set_max_width_chars(40)      # wrap inside the 320 px list, not widen the popover
        note.set_hexpand(True)
        self._basic.append(note)
        self._basic_note = note           # BASIC_NOTE_UNTESTED where no row was cut (set_data)
        box.append(self._basic)

        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self._list.add_css_class("material-list")
        self._list.set_header_func(self._header)
        self._list.set_filter_func(self._filter)
        self._list.connect("row-activated", lambda _l, row: self._pick(row.material))
        self._scroller = Gtk.ScrolledWindow(child=self._list,
                                            hscrollbar_policy=Gtk.PolicyType.NEVER,
                                            propagate_natural_height=True, max_content_height=420)
        box.append(self._scroller)

        # no materials for this machine: say so, and point to Cut Settings
        self._empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._empty.append(label(_(NO_MATERIALS), "heading", wrap=True))
        hint = label(_(NO_MATERIALS_HINT), "caption", "dim-label", wrap=True)
        hint.set_max_width_chars(40)
        self._empty.append(hint)
        self._use = Gtk.Button(label=_(USE_CUT_SETTINGS), halign=Gtk.Align.START)
        self._use.add_css_class("pill-sm")
        self._use.connect("clicked", lambda *_: self._use_cut_settings())
        self._empty.append(self._use)
        self._empty.set_visible(False)
        box.append(self._empty)
        self.set_child(box)
        self._matches: set[str] | None = None      # None: no search, show everything
        self._store: PresetStore | None = None
        self._describe: Callable[[str], tuple[str, str]] | None = None
        self.connect("show", lambda *_: (self._search.set_text(""), self._search.grab_focus()))

    def set_data(self, store: PresetStore, recent: list[str], current: str | None,
                 describe: Callable[[str], tuple[str, str]] | None = None) -> None:
        """Fill the list from the store; ``recent`` materials come first. ``describe(material)``
        gives each row's settings line and its tooltip ('' for none)."""
        self._store = store
        self._describe = describe
        empty = not store.presets
        self._empty.set_visible(empty)
        self._search.set_visible(not empty)
        self._scroller.set_visible(not empty)
        self._basic.set_visible(store.source.get("kind") == "basic" and not empty)
        verified = any(p.verified for p in store.presets)
        self._basic_note.set_text(_(BASIC_NOTE if verified else BASIC_NOTE_UNTESTED))
        while (row := self._list.get_row_at_index(0)) is not None:
            self._list.remove(row)
        known = set(store.materials())
        groups = [(RECENT, m) for m in recent if m in known]
        for material in store.materials():
            presets = store.presets_for(material)
            groups.append((presets[0].material_type if presets else OTHER, material))
        order = {t: i for i, t in enumerate(store.material_types())}
        groups.sort(key=lambda g: -1 if g[0] == RECENT else order.get(g[0], len(order)))
        for group, material in groups:
            self._list.append(_MaterialRow(group, material, material == current))
        self.refresh_lines()

    def refresh_lines(self) -> None:
        """Recompute every row's settings line (e.g. after the machine reported other tools)."""
        index = 0
        while (row := self._list.get_row_at_index(index)) is not None:
            row.set_line(*(self._describe(row.material) if self._describe else ("", "")))
            index += 1

    def line(self, material: str) -> str:
        """The settings line shown for ``material`` (its first row)."""
        index = 0
        while (row := self._list.get_row_at_index(index)) is not None:
            if row.material == material:
                return row.line
            index += 1
        raise KeyError(material)

    def _on_search(self, entry: Gtk.SearchEntry) -> None:
        text = entry.get_text().strip()
        if text and self._store:
            folded = text.casefold()
            names = set(self._store.search(text)) | {
                m for m in self._store.materials() if folded in material_label(m).casefold()}
            # by the metric weight: a plain number only when no name has it ("65" finds
            # "(65lb)" and nothing else, as before), a weight with its unit always
            if not names or not text.isdigit():
                names |= {m for m in self._store.materials()
                          if matches_weight(text, metric_weight(m))}
            self._matches = names
        else:
            self._matches = None
        self._list.invalidate_filter()

    def _filter(self, row: "_MaterialRow") -> bool:
        if self._matches is None:
            return True
        return row.group != RECENT and row.material in self._matches

    def _header(self, row: "_MaterialRow", before: "_MaterialRow | None") -> None:
        if before is not None and before.group == row.group:
            row.set_header(None)
            return
        group = _(row.group) if row.group in (RECENT, OTHER) else material_label(row.group)
        header = label(group, "material-group")
        row.set_header(header)

    def _on_search_activate(self, entry: Gtk.SearchEntry) -> None:
        """Enter picks the first match of a search. With nothing typed it picks nothing: the
        field has the focus as the list opens, and a stray Enter must never choose a material
        (the first row would be an untested preset)."""
        if not entry.get_text().strip():
            return
        self._on_search(entry)        # what is typed now, even before the search delay ran out
        index = 0
        while (row := self._list.get_row_at_index(index)) is not None:
            if self._filter(row):
                self._pick(row.material)
                return
            index += 1

    def _pick(self, material: str) -> None:
        self.popdown()
        self.emit("picked", material)

    def _use_cut_settings(self) -> None:
        self.popdown()
        self.emit("use-cut-settings")


class _MaterialRow(Gtk.ListBoxRow):
    def __init__(self, group: str, material: str, current: bool):
        super().__init__()
        self.group, self.material = group, material
        box = Gtk.Box(spacing=8)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        name = label(material_label(material))
        name.set_ellipsize(Pango.EllipsizeMode.END)
        # the approximate metric weight beside a name with a US basis weight: the name gives
        # way (ellipsized) before the weight does
        self.weight = weight_text(material)
        self._weight = label(self.weight, "caption", "dim-label", "numeric")
        self._weight.set_ellipsize(Pango.EllipsizeMode.END)
        self._weight.set_visible(bool(self.weight))
        title = Gtk.Box(spacing=6)
        name.set_hexpand(True)
        title.append(name)
        title.append(self._weight)
        self._line = label("", "caption", "dim-label", "numeric")
        # two lines when one is too short (a longer translation), then an ellipsis
        self._line.set_ellipsize(Pango.EllipsizeMode.END)
        self._line.set_wrap(True)
        self._line.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self._line.set_natural_wrap_mode(Gtk.NaturalWrapMode.NONE)
        self._line.set_lines(2)
        texts.append(title)
        texts.append(self._line)
        box.append(texts)
        if current:
            box.append(Gtk.Image(icon_name="object-select-symbolic", valign=Gtk.Align.CENTER))
            self.add_css_class("current")
        self.set_child(box)
        self.set_line("", "")

    @property
    def line(self) -> str:
        """The settings line shown under the name."""
        return self._line.get_text()

    def set_line(self, line: str, tooltip: str) -> None:
        """Show the settings line; the tooltip carries the whole line (it may be ellipsized)."""
        self._line.set_text(line)
        self._line.set_visible(bool(line))
        shown = material_label(self.material)
        self.set_tooltip_text(f"{shown}\n{tooltip}" if tooltip else shown)
        self.update_property([Gtk.AccessibleProperty.DESCRIPTION], [line])
