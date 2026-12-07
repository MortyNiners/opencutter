# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 OpenCutter contributors
"""The approximate metric weight of a paper named with a US basis weight (presets.weight).

Made-up material names only. The expected values are our own arithmetic: pounds per 500-sheet
ream of the grade's basis size, in g/m², rounded to 5."""
import ast
from pathlib import Path

import pytest

from opencutter.presets import weight
from opencutter.presets.weight import (GSM_PER_POUND, basis_grade, matches_weight,
                                       metric_weight, weight_query)

REPO = Path(__file__).resolve().parents[1]


def test_the_factors_come_from_the_basis_sizes():
    assert round(GSM_PER_POUND["bond"], 2) == 3.76
    assert round(GSM_PER_POUND["text"], 2) == 1.48
    assert round(GSM_PER_POUND["cover"], 2) == 2.70


@pytest.mark.parametrize("name, grams", [
    # cover: card, cardstock, card stock, coverstock, cover
    ("Test Card, Rough - Thick (80lb)", (215, 215)),          # 80 x 2.70 = 216.3
    ("Test Cardstock (65lb)", (175, 175)),                       # 175.8
    ("Test Card Stock 65 lb", (175, 175)),
    ("Test Patterned Cardstock (65lb)", (175, 175)),
    ("Test Coverstock 100 lb", (270, 270)),
    ("Test Cards 110LB", (295, 295)),                            # case and a plural
    # bond: copy, bond, writing; printer, laser, inkjet with no other grade word
    ("Test Copy Paper (20lb)", (75, 75)),                # 20 x 3.76 = 75.2
    ("Test Bond 24 lbs", (90, 90)),
    ("Test Writing Paper 28lb", (105, 105)),
    ("Test Laser Paper 32lb", (120, 120)),
    ("Test Printer Paper 20 LBS", (75, 75)),
    ("Test Inkjet Cardstock 110lb", (295, 295)),                 # a cardstock for inkjet: cover
    # text
    ("Test Text Weight 80lb", (120, 120)),                       # 80 x 1.48 = 118.4
    ("Test Text 100 lb", (150, 150)),
])
def test_a_single_weight(name, grams):
    assert metric_weight(name) == grams


@pytest.mark.parametrize("name", [
    "Test Cover, Thick (105lb-122lb)",
    "Test Cover 105-122lb",
    "Test Cover 105–122 lb",                                     # an en dash
    "Test Cover 105 - 122 lbs",
    "Test Cover 105lb – 122lb",
])
def test_a_range(name):
    assert metric_weight(name) == (285, 330)                    # 283.9, 329.9


def test_bond_and_cover_give_different_weights_for_the_same_pounds():
    assert metric_weight("Test Copy 65lb") == (245, 245)       # 244.4
    assert metric_weight("Test Card 65lb") == (175, 175)
    assert metric_weight("Test Text 65lb") == (95, 95)         # 96.2


@pytest.mark.parametrize("name", [
    "Test Paper (20lb)",                   # no grade word: never guessed
    "Test Vellum 30lb",
    "Test Card, Textured 65lb text",       # two grades
    "Test Copy Cover 20lb",
    "Test Textured 65lb",                  # "text" only as a whole word
    "Test Discover 65lb",                  # "cover" only as a whole word
    "Test Cardboard 65lb",
    # a look or a use is no grade: patterned paper comes in text and in cover weights
    "Test Patterned Paper (65lb)",
    "Test Scrapbook Paper 65lb",
    # grades with a basis size of their own are not converted, not taken for cover or bond
    "Test Index Card 110lb",
    "Test Index Cardstock 90lb",
    "Test Bristol Card 100lb",
    "Test Tag Card 100lb",
    "Test Newsprint Copy 30lb",
])
def test_no_grade_gives_none(name):
    assert metric_weight(name) is None


@pytest.mark.parametrize("name", [
    "Test Card 65lb 176 g/m²", "Test Card 65lb (176 g/m2)", "Test Card 176gsm 65lb",
    "Test Card 65lb 176 g", "Test Card 65lb 176g", "Test Card 65 lb, GSM 176",
])
def test_a_name_with_a_metric_weight_gives_none(name):
    assert metric_weight(name) is None


@pytest.mark.parametrize("name", [
    "Test Card 5lb", "Test Copy 2lb", "Test Card 400lb", "Test Card 10-400lb",
    "Test Card 0lb",
])
def test_an_absurd_weight_gives_none(name):
    assert metric_weight(name) is None


@pytest.mark.parametrize("name", [
    "Test Card 65lb / 80lb",               # two weights
    "Test Card 122-105lb",                 # a range the wrong way round
    "Test Card 65",                        # no unit
    "Test Card 65 pounds", "Test Card 65#", "Test Card 65 lbx",
    "Vinyl", "Sketch Pen", "", None,
])
def test_no_weight_gives_none(name):
    assert metric_weight(name) is None


def test_basis_grade():
    assert basis_grade("Test Card") == "cover"
    assert basis_grade("Test Copy Paper") == "bond"
    assert basis_grade("Test Laser Paper") == "bond"
    assert basis_grade("Test Laser Card") == "cover"
    assert basis_grade("Test Text") == "text"
    assert basis_grade("Test Paper") is None
    assert basis_grade("Test Bond Card") is None
    assert basis_grade("Test Index Card") is None
    assert basis_grade("Test Patterned Paper") is None


@pytest.mark.parametrize("text, value", [
    ("180", 180), ("~180", 180), ("180 g", 180), ("180g", 180), ("180 g/m²", 180),
    ("180 g/m2", 180), ("180 GSM", 180), (" 220 ", 220),
    ("1", None), ("20", None), ("1500", None), ("card", None), ("180 cm", None), ("", None),
])
def test_weight_query(text, value):
    assert weight_query(text) == value


def test_matches_weight():
    card = metric_weight("Test Card (65lb)")                      # 175
    assert matches_weight("180", card) and matches_weight("176", card)
    assert matches_weight("165", card) and matches_weight("185 g", card)
    assert not matches_weight("186", card) and not matches_weight("164", card)
    cover = metric_weight("Test Cover 105-122lb")                 # 285..330
    assert all(matches_weight(t, cover) for t in ("275", "300", "300 g", "340"))
    assert not matches_weight("270", cover) and not matches_weight("345", cover)
    assert not matches_weight("180", None)
    assert not matches_weight("card", card)


def test_the_module_needs_no_gtk_and_no_translations():
    tree = ast.parse((REPO / "src/opencutter/presets/weight.py").read_text())
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported <= {"__future__", "math", "re"}, imported
    assert weight.__name__ == "opencutter.presets.weight"
