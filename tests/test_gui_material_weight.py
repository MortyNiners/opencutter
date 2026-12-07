# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 OpenCutter contributors
"""The approximate metric weight beside a paper named with a US basis weight: in the Material
list, in the caption under the Material, and in the list's search. The names (the materials'
keys) and every English text of a material without such a weight stay as they were.

Made-up material names only (tests/gui_fakes.imported_store plus a few renamed rows).

Needs a display: run headless with GDK_BACKEND=broadway and a private gtk4-broadwayd. The
module is skipped when GTK cannot open one."""
import importlib.util
import sys
from dataclasses import replace
from pathlib import Path

import pytest

import stubs

stubs.install()
import opencutter.gui  # noqa: E402,F401  (selects the GTK and libadwaita versions)
from gi.repository import Adw, Gdk, Gtk  # noqa: E402

if not Gtk.init_check() or Gdk.Display.get_default() is None:
    pytest.skip("GTK cannot open a display", allow_module_level=True)
Adw.init()

from opencutter import i18n  # noqa: E402
from opencutter.gui.materials import WEIGHT, WEIGHT_CONTEXT, WEIGHT_RANGE, weight_text  # noqa: E402
from opencutter.gui.settings import GuiSettings  # noqa: E402
from opencutter.gui.sidebar import SendPanel  # noqa: E402
from opencutter.presets.model import (BASIC_PRESETS, PresetStore, basic_source,  # noqa: E402
                                      file_source)
from gui_fakes import imported_store  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("translations",
                                               REPO / "build-aux" / "translations.py")
tr = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("translations", tr)   # dataclasses look it up
_spec.loader.exec_module(tr)

# imported rows renamed to names with a US basis weight: (old name, new name, shown weight)
RENAMED = (
    ("Test Card, Smooth", "Test Card (65lb)", "~175 g/m²"),
    ("Test Card, Textured", "Test Card Stock, Thick 80 lb", "~215 g/m²"),
    ("Test Card, Glitter", "Test Cover, Thick (105lb-122lb)", "~285–330 g/m²"),
    ("Test Copy Paper", "Test Copy Paper (20lb)", "~75 g/m²"),
)
PLAIN = ("Test Vellum", "Test Vinyl, Glossy", "Test Felt")        # no weight: unchanged


def weighted_store() -> PresetStore:
    names = {old: new for old, new, _shown in RENAMED}
    rows = [replace(p, material=names.get(p.material, p.material))
            for p in imported_store().presets]
    # a paper without a grade word keeps its plain name: no weight is guessed
    rows.append(replace(rows[-1], material="Test Paper (24lb)", material_type="Paper"))
    return PresetStore(rows, file_source("Imported presets"))


@pytest.fixture
def panel(tmp_path):
    store = weighted_store()
    made = SendPanel(store, GuiSettings.load(tmp_path / "gui.json"))
    made._picker.set_data(store, [], None, made.picker_line)
    yield made


def _rows(picker) -> dict:
    rows, index = {}, 0
    while (row := picker._list.get_row_at_index(index)) is not None:
        rows[row.material] = row
        index += 1
    return rows


def _labels(widget) -> list[str]:
    out, todo = [], [widget]
    while todo:
        w = todo.pop()
        if isinstance(w, Gtk.Label) and w.get_visible():
            out.append(w.get_text())
        child = w.get_first_child()
        while child is not None:
            todo.append(child)
            child = child.get_next_sibling()
    return out


def _search(picker, text: str) -> set[str]:
    picker._search.set_text(text)
    picker._on_search(picker._search)
    return {m for m, row in _rows(picker).items() if picker._filter(row)}


def test_the_material_list_shows_the_weight_beside_the_name(panel):
    rows = _rows(panel._picker)
    for _old, name, shown in RENAMED:
        row = rows[name]
        assert row.weight == shown and row._weight.get_visible()
        assert row._weight.get_text() == shown and row._weight.has_css_class("dim-label")
        assert name in _labels(row) and shown in _labels(row)      # the name stays as written
        assert row._weight.get_ellipsize() is not None             # never widens the list
    for name in (*PLAIN, "Test Paper (24lb)"):
        row = rows[name]
        assert row.weight == "" and not row._weight.get_visible()
        assert not [t for t in _labels(row) if "g/m²" in t]


def test_the_rows_line_and_tooltip_are_unchanged(panel):
    picker = panel._picker
    for name, row in _rows(picker).items():
        line = picker.line(name)
        assert row.line == line and line == panel.picker_line(name)[0]
        assert row.get_tooltip_text().startswith(f"{name}\n{line}")
    # the list keeps its width: the weight shrinks the name, not the popover
    natural = picker.get_child().measure(Gtk.Orientation.HORIZONTAL, -1)[1]
    assert 320 <= natural <= 420, natural


def test_the_caption_under_the_material_gives_the_weight(panel):
    panel.select_material("Test Card (65lb)")
    assert panel.material == "Test Card (65lb)"                    # the key is the name
    assert panel._material_label.get_text() == "Test Card (65lb)"
    assert panel._source.get_text() == "Cardstock · ~175 g/m² · Imported presets"
    assert panel._source.get_tooltip_text() == panel._source.get_text()
    assert panel._source.get_ellipsize() is not None
    panel.select_material("Test Cover, Thick (105lb-122lb)")
    assert panel._source.get_text() == "Cardstock · ~285–330 g/m² · Imported presets"
    panel.select_material("Test Copy Paper (20lb)")
    assert panel._source.get_text() == "Paper · ~75 g/m² · Imported presets"
    # no weight: the English caption as before
    panel.select_material("Test Vinyl, Glossy")
    assert panel._source.get_text() == "Vinyl · Imported presets"
    panel.select_material("Test Paper (24lb)")
    assert panel._source.get_text() == "Paper · Imported presets"
    panel.select_material(None)
    assert panel._source.get_text() == "Imported presets"


def test_the_basic_sets_caption_is_unchanged(tmp_path):
    panel = SendPanel(PresetStore(list(BASIC_PRESETS), basic_source()),
                      GuiSettings.load(tmp_path / "gui.json"))
    assert panel.material == "Vinyl" and panel._source.get_text() == "Vinyl · Basic set"
    panel._picker.set_data(panel.store, [], panel.material, panel.picker_line)
    assert not [r for r in _rows(panel._picker).values() if r.weight]


def test_the_search_finds_a_paper_by_its_metric_weight(panel):
    picker = panel._picker
    assert _search(picker, "180") == {"Test Card (65lb)"}                 # 175 g/m²
    assert _search(picker, "175 g") == {"Test Card (65lb)"}
    assert _search(picker, "220") == {"Test Card Stock, Thick 80 lb"}     # 215 g/m²
    assert _search(picker, "220 g") == {"Test Card Stock, Thick 80 lb"}
    assert _search(picker, "~215 g/m²") == {"Test Card Stock, Thick 80 lb"}
    assert _search(picker, "300") == {"Test Cover, Thick (105lb-122lb)"}  # inside 285..330
    assert _search(picker, "80 gsm") == {"Test Copy Paper (20lb)"}        # 75 g/m²
    assert _search(picker, "500") == set()
    # a plain number that a name has is found by name only, as before: "65" matches "(65lb)",
    # not the 75 g/m² copy paper; with its unit it is a weight
    assert _search(picker, "65") == {"Test Card (65lb)"}
    assert _search(picker, "65 g") == {"Test Copy Paper (20lb)"}
    assert _search(picker, "70") == {"Test Copy Paper (20lb)"}           # no name has "70"
    # the name search is unchanged
    assert _search(picker, "vinyl") == {m for m in panel.store.materials() if "Vinyl" in m}
    assert _search(picker, "cover") == {"Test Cover, Thick (105lb-122lb)"}
    # Enter picks the first match of a weight search
    picked = []
    picker.connect("picked", lambda _p, m: picked.append(m))
    picker._search.set_text("220")
    picker._search.emit("activate")
    assert picked == ["Test Card Stock, Thick 80 lb"]


def test_a_number_in_a_name_is_found_and_picked_as_before(tmp_path):
    """A name with a number ("Test Vinyl 70") in a group below a paper near that weight (the
    75 g/m² copy paper): the search and Enter give the name, never the paper."""
    rows = [replace(p, material="Test Vinyl 70" if p.material == "Test Vinyl, Matte"
                    else p.material) for p in weighted_store().presets]
    store = PresetStore(rows, file_source("Imported presets"))
    panel = SendPanel(store, GuiSettings.load(tmp_path / "gui.json"))
    picker = panel._picker
    picker.set_data(store, [], None, panel.picker_line)
    assert _search(picker, "70") == {"Test Vinyl 70"}
    picked = []
    picker.connect("picked", lambda _p, m: picked.append(m))
    picker._search.set_text("70")
    picker._search.emit("activate")
    assert picked == ["Test Vinyl 70"]
    assert _search(picker, "70 g") == {"Test Copy Paper (20lb)"}    # asked as a weight


def catalog(tmp_path: Path, lang: str = "xx") -> Path:
    """A made-up language (texts in brackets: nobody's translation)."""
    header = tr.Message(msgid="", msgstr=[tr.header_text(
        [*tr.HEADER_FIELDS, ("Language", lang), ("Plural-Forms", "nplurals=2; plural=(n != 1);")])])
    messages = [header,
                tr.Message(msgid=WEIGHT, context=WEIGHT_CONTEXT, msgstr=["[≈ {weight} g/m²]"]),
                tr.Message(msgid=WEIGHT_RANGE, context=WEIGHT_CONTEXT,
                           msgstr=["[≈ {low} to {high} g/m²]"])]
    path = tr.mo_path(lang, tmp_path / "locale")
    path.parent.mkdir(parents=True)
    path.write_bytes(tr.compile_mo(messages))
    return tmp_path / "locale"


def test_the_weight_is_shown_in_the_windows_language(tmp_path):
    assert weight_text("Test Card (65lb)") == "~175 g/m²"
    assert weight_text("Test Cover 105-122lb") == "~285–330 g/m²"
    assert weight_text("Test Vinyl") == "" and weight_text(None) == ""
    i18n.setup("xx", localedir=catalog(tmp_path))
    assert weight_text("Test Card (65lb)") == "[≈ 175 g/m²]"
    assert weight_text("Test Cover 105-122lb") == "[≈ 285 to 330 g/m²]"
    store = weighted_store()
    panel = SendPanel(store, GuiSettings.load(tmp_path / "gui.json"))
    panel._picker.set_data(store, [], None, panel.picker_line)
    assert _rows(panel._picker)["Test Card (65lb)"].weight == "[≈ 175 g/m²]"
    panel.select_material("Test Card (65lb)")
    assert panel._source.get_text() == "Cardstock · [≈ 175 g/m²] · Imported presets"
    # a translated weight is never taken for a service sentence
    assert i18n.translate_text("~175 g/m²") == "~175 g/m²"
