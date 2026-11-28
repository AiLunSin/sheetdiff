"""Value normalisation: the rules that decide whether two cells are "the same".

Design notes
------------
Spreadsheet diffs are noisy mostly for non-data reasons. The three biggest
sources in Chinese-language workbooks are:

1. full-width vs half-width characters (``ＡＢＣ`` / ``ABC``, ``１２３`` / ``123``)
2. numbers stored as text after a round-trip through a web form or copy/paste
3. whitespace drift (trailing spaces, non-breaking spaces, line breaks)

``unicodedata.normalize("NFKC", ...)`` handles (1), numeric coercion handles (2)
and explicit whitespace collapsing handles (3). Anything that survives all of
that is a real change and worth showing to a human.
"""

from __future__ import annotations

import datetime as _dt
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class CellOpts:
    """How strict the cell comparison should be."""

    case_sensitive: bool = True
    collapse_ws: bool = True
    tolerance: float = 1e-9
    strict_types: bool = False


#: Shared default for the public signatures that take ``opts``. ``CellOpts`` is
#: frozen, and a ``CellOpts()`` default would be evaluated once at def-time
#: anyway -- so this is the same object, just named instead of looking like an
#: accident.
DEFAULT_CELL_OPTS = CellOpts()


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def kind_of(value: Any) -> str:
    """Coarse storage kind. Used to explain *why* two cells differ."""
    if is_blank(value):
        return "blank"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return "date"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "text"
    return "other"


def normalize_name(name: Any) -> str:
    """Column identity: fold width/case and drop separators.

    ``"Item_ID"``, ``"item id"`` and ``"item-id"`` all collapse to ``"itemid"``.
    """
    text = unicodedata.normalize("NFKC", str(name))
    return _WS_RE.sub("", re.sub(r"[_\-·.\s]+", "", text)).strip().casefold()


def text_key(value: str, opts: CellOpts) -> str:
    text = unicodedata.normalize("NFKC", value)
    text = text.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    text = _WS_RE.sub(" ", text) if opts.collapse_ws else text
    text = text.strip()
    if not opts.case_sensitive:
        text = text.casefold()
    return text


def as_number(value: Any) -> float | None:
    """Best-effort numeric view of a cell. Returns None when it is not a number.

    Booleans are deliberately excluded: ``True`` is not ``1`` for our purposes.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("\u00a0", "").replace("\u3000", "")
        if text[:1] in ("¥", "￥", "$"):
            text = text[1:].strip()
        if text.endswith("%"):
            text = text[:-1].strip()
            number = as_number(text)
            return None if number is None else number / 100.0
        if _NUM_RE.match(text):
            try:
                return float(text)
            except ValueError:
                return None
    return None


def _date_key(value: Any) -> str:
    if isinstance(value, _dt.datetime):
        return value.replace(microsecond=0).isoformat()
    return value.isoformat()


def _round_number(number: float, tolerance: float) -> Any:
    if math.isnan(number) or math.isinf(number):
        return repr(number)
    if tolerance <= 0:
        return number
    try:
        digits = int(-math.floor(math.log10(tolerance)))
    except ValueError:
        return number
    return round(number, max(0, min(12, digits)))


def cell_key(value: Any, opts: CellOpts = DEFAULT_CELL_OPTS) -> tuple[str, Any]:
    """Hashable identity of a cell, used for row hashing and key grouping."""
    kind = kind_of(value)
    if kind == "blank":
        return ("blank", "")
    if kind == "bool":
        return ("bool", bool(value))
    if kind == "number":
        return ("number", _round_number(float(value), opts.tolerance))
    if kind == "date":
        return ("date", _date_key(value))
    if kind == "text":
        if not opts.strict_types:
            number = as_number(value)
            if number is not None:
                return ("number", _round_number(number, opts.tolerance))
        return ("text", text_key(value, opts))
    return ("other", str(value))


def compare_cells(a: Any, b: Any, opts: CellOpts = DEFAULT_CELL_OPTS) -> tuple[bool, str]:
    """Compare two cells.

    Returns ``(equal, reason)`` where reason is one of ``""``, ``"value"`` or
    ``"type"``. ``(True, "type")`` means the values agree but the storage kind
    changed (e.g. text ``"100"`` became the number ``100``) -- a real signal for
    config pipelines even though a human would call it "the same".
    """
    kind_a, kind_b = kind_of(a), kind_of(b)
    if kind_a == "blank" and kind_b == "blank":
        return True, ""
    if kind_a == "blank" or kind_b == "blank":
        return False, "value"

    if kind_a == "number" and kind_b == "number":
        return _numbers_equal(float(a), float(b), opts.tolerance), "value"

    if kind_a == "bool" and kind_b == "bool":
        return bool(a) == bool(b), "value"

    if kind_a == "date" and kind_b == "date":
        return _date_key(a) == _date_key(b), "value"

    if kind_a != kind_b:
        if not opts.strict_types:
            num_a, num_b = as_number(a), as_number(b)
            if num_a is not None and num_b is not None:
                return _numbers_equal(num_a, num_b, opts.tolerance), "type"
        return False, "type"

    # Same kind, text or other.
    return text_key(str(a), opts) == text_key(str(b), opts), "value"


def _numbers_equal(a: float, b: float, tolerance: float) -> bool:
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    if math.isinf(a) or math.isinf(b):
        return a == b
    return abs(a - b) <= abs(tolerance)


def similarity(a: Any, b: Any, opts: CellOpts = DEFAULT_CELL_OPTS) -> float:
    """0..1 cell similarity used for fuzzy row pairing (no primary key)."""
    equal, _ = compare_cells(a, b, opts)
    if equal:
        return 1.0
    text_a, text_b = str(a or ""), str(b or "")
    if not text_a or not text_b:
        return 0.0
    from difflib import SequenceMatcher

    return SequenceMatcher(None, text_a, text_b).ratio()
