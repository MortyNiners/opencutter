# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 OpenCutter contributors
"""The approximate metric weight (g/m²) of a paper material whose name gives a US basis weight.

Many presets files name paper with its US basis weight in pounds ("Card Stock 65 lb", "Copy
Paper (20lb)", "Cover, Heavy (105lb-122lb)"). The window shows the approximate grams per square
metre beside such a name (gui.materials); the name itself, which is the material's key, never
changes. Pure arithmetic, no GTK and no translations.

A US basis weight is the weight in pounds of a ream of 500 sheets of the grade's basis size, so
the same number means a different paper in each grade (BASIS_SIZES). The grade is read from the
words of the name (GRADE_WORDS):

  bond   copy, bond, writing; or, with no other grade word, printer, laser, inkjet
  text   text
  cover  cardstock, card stock, coverstock, cover, card

Words that say only what a paper looks like or is for (patterned, scrapbook) tell no grade:
patterned paper is sold in text and in cover weights. A word of a grade with a basis size of its
own (index, bristol, tag, newsprint: OTHER_GRADE_WORDS) gives no result, not a wrong one: an
"Index Card 110lb" is no 110 lb cover.

Nothing is guessed: a name without a grade word, with words of two grades, with more than one
weight, with a weight that gives less than MIN_GSM or more than MAX_GSM, or that already gives a
metric weight ("216 g/m²", "216gsm", "216 g") gives None.
"""
from __future__ import annotations

import math
import re

POUND_G = 453.59237                    # grams in an avoirdupois pound
SQUARE_INCH_M2 = 0.0254 ** 2           # square metres in a square inch
REAM = 500                             # sheets in a basis ream
# the basis size of each grade, in inches
BASIS_SIZES = {"bond": (17, 22), "text": (25, 38), "cover": (20, 26)}
# grams per square metre for one pound of basis weight: bond 3.76, text 1.48, cover 2.70
GSM_PER_POUND = {grade: POUND_G / (REAM * w * h * SQUARE_INCH_M2)
                 for grade, (w, h) in BASIS_SIZES.items()}
MIN_GSM, MAX_GSM = 30, 1000            # outside these it is no paper weight: no result
STEP = 5                               # the result is rounded to the nearest STEP g/m²
MATCH_TOLERANCE = 10                   # g/m² a searched weight may be off (matches_weight)

# Whole words (case-insensitive), a plural "s" allowed. Printer words say what a paper is for,
# not its grade: they count only when no other grade word is there ("Inkjet Cardstock" is cover).
GRADE_WORDS = {
    "bond": ("copy", "bond", "writing"),
    "text": ("text",),
    "cover": ("cardstock", "card stock", "coverstock", "cover", "card"),
}
PRINTER_WORDS = ("printer", "laser", "inkjet")
# grades with a basis size of their own, which this module does not convert: no result
OTHER_GRADE_WORDS = ("index", "bristol", "tag", "tagboard", "newsprint")

_NUMBER = r"(?<![\d.,])(\d+(?:\.\d+)?)"
_POUNDS = r"\s*lbs?\b"
_DASH = r"\s*[-–]\s*"                  # a hyphen or an en dash
# "105lb-122lb", "105-122lb", "105 – 122 lb"
_RANGE = re.compile(_NUMBER + rf"(?:{_POUNDS})?{_DASH}(\d+(?:\.\d+)?){_POUNDS}", re.IGNORECASE)
_SINGLE = re.compile(_NUMBER + _POUNDS, re.IGNORECASE)
# a metric weight already in the name: "216 g/m²", "216 g/m2", "216gsm", "216 g", "gsm"
_METRIC = re.compile(r"\d\s*(?:g|gr|grams?|gsm)\b|\bg\s*/\s*m|\bgsm\b", re.IGNORECASE)
# a searched weight: "180", "~180", "180 g", "180g/m²", "180 gsm"
_QUERY = re.compile(r"~?\s*(\d{2,4})\s*(?:g|gsm|g\s*/\s*m[²2]?)?", re.IGNORECASE)


def _words(words: tuple[str, ...]) -> re.Pattern:
    alternatives = "|".join(w.replace(" ", r"\s+") for w in words)
    return re.compile(rf"\b(?:{alternatives})s?\b", re.IGNORECASE)


_GRADES = {grade: _words(words) for grade, words in GRADE_WORDS.items()}
_PRINTER = _words(PRINTER_WORDS)
_OTHER_GRADES = _words(OTHER_GRADE_WORDS)


def basis_grade(name: str) -> str | None:
    """'bond', 'text' or 'cover' as the words of ``name`` tell it; None when they do not, or
    when they name two grades or a grade this module does not convert (OTHER_GRADE_WORDS)."""
    if _OTHER_GRADES.search(name):
        return None
    found = [grade for grade, pattern in _GRADES.items() if pattern.search(name)]
    if not found and _PRINTER.search(name):
        found = ["bond"]
    return found[0] if len(found) == 1 else None


def _pounds(name: str) -> tuple[float, float] | None:
    """The basis weight of ``name`` in pounds, (low, high); None for none or more than one."""
    found = [(float(m[1]), float(m[2])) for m in _RANGE.finditer(name)]
    rest = _RANGE.sub(" ", name)
    found += [(float(m[1]), float(m[1])) for m in _SINGLE.finditer(rest)]
    if len(found) != 1:
        return None
    low, high = found[0]
    return (low, high) if low <= high else None


def _rounded(gsm: float) -> int:
    return int(math.floor(gsm / STEP + 0.5)) * STEP


def metric_weight(name: str | None) -> tuple[int, int] | None:
    """The approximate weight in g/m² of the paper ``name`` names with a US basis weight, as
    (low, high), the same twice for a single weight; None when the name gives none, the grade
    cannot be told, the result is no sane paper weight, or the name already gives grams."""
    if not name or _METRIC.search(name):
        return None
    pounds = _pounds(name)
    grade = basis_grade(name)
    if pounds is None or grade is None:
        return None
    low, high = (_rounded(p * GSM_PER_POUND[grade]) for p in pounds)
    if low < MIN_GSM or high > MAX_GSM:
        return None
    return low, high


def weight_query(text: str) -> int | None:
    """The weight in g/m² a search text asks for ("180", "180 g", "~180 g/m²"), or None when
    the text is not a weight between MIN_GSM and MAX_GSM."""
    m = _QUERY.fullmatch(text.strip())
    if m is None:
        return None
    value = int(m[1])
    return value if MIN_GSM <= value <= MAX_GSM else None


def matches_weight(text: str, weight: tuple[int, int] | None) -> bool:
    """True when the search ``text`` is a weight within MATCH_TOLERANCE g/m² of ``weight``
    (a metric_weight() result), or inside its range."""
    value = weight_query(text)
    if value is None or weight is None:
        return False
    low, high = weight
    return low - MATCH_TOLERANCE <= value <= high + MATCH_TOLERANCE
