"""Ingredient weight lookup: volume -> grams and item counts -> grams."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

DATA_FILE = Path(__file__).parent / "data" / "weights.json"

# millilitres per unit (US customary)
VOLUME_ML = {
    "cup": 236.588,
    "tablespoon": 14.787,
    "teaspoon": 4.929,
    "fluid_ounce": 29.574,
    "pint": 473.176,
    "quart": 946.353,
    "gallon": 3785.41,
    "milliliter": 1.0,
    "millilitre": 1.0,
    "centiliter": 10.0,
    "deciliter": 100.0,
    "liter": 1000.0,
    "litre": 1000.0,
    "pinch": 0.31,
    "dash": 0.62,
}

MASS_G = {
    "gram": 1.0,
    "kilogram": 1000.0,
    "milligram": 0.001,
    "ounce": 28.3495,
    "pound": 453.592,
}

DRY_KINDS = {"dry"}
WET_KINDS = {"wet", "fat", "egg"}


@dataclass
class WeightEntry:
    match: list[str]
    kind: str = "other"
    g_per_cup: float | None = None
    each: dict[str, float] = field(default_factory=dict)
    sizes: dict[str, float] = field(default_factory=dict)
    note: str | None = None
    prefer_volume: bool = False


def _norm(text: str) -> str:
    text = text.lower().replace("’", "'")
    text = re.sub(r"[^a-z0-9%'\- ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class WeightTable:
    def __init__(self, path: Path = DATA_FILE):
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.entries = [WeightEntry(**e) for e in raw["ingredients"]]
        # (term, entry) sorted longest first so "brown sugar" wins over "sugar"
        self._terms: list[tuple[str, re.Pattern, WeightEntry]] = []
        for entry in self.entries:
            for term in entry.match:
                t = _norm(term)
                pat = re.compile(r"(?<![a-z])" + re.escape(t) + r"(?:s|es)?(?![a-z])")
                self._terms.append((t, pat, entry))
        self._terms.sort(key=lambda x: len(x[0]), reverse=True)

    def lookup(self, name: str) -> WeightEntry | None:
        n = _norm(name)
        for _term, pat, entry in self._terms:
            if pat.search(n):
                return entry
        return None


TABLE = WeightTable()


def unit_key(unit) -> str:
    """Normalise a parser unit (pint Unit or plain string) to a simple key."""
    s = str(unit or "").strip().lower()
    return s


def volume_to_ml(unit: str) -> float | None:
    return VOLUME_ML.get(unit)


def mass_to_g(unit: str) -> float | None:
    return MASS_G.get(unit)


def each_grams(entry: WeightEntry, unit: str, size: str | None) -> float | None:
    """Grams for one counted item (egg, clove, stick...)."""
    if not entry.each:
        return None
    u = unit.lower().strip()
    # parser can give units like "large cloves"; pull a size word out of it
    size_words = ["extra-large", "extra large", "jumbo", "small", "medium", "large"]
    for sw in size_words:
        if u.startswith(sw):
            size = size or sw
            u = u[len(sw):].strip()
            break
    singular = u[:-1] if u.endswith("s") else u
    grams = None
    for key in (u, singular):
        if key in entry.each:
            grams = entry.each[key]
            break
    if grams is None:
        return None
    if size and u in ("", "egg", "eggs") and entry.sizes:
        grams = entry.sizes.get(size.lower(), grams)
    elif size and u == "":
        grams *= {"small": 0.7, "medium": 1.0, "large": 1.35, "extra-large": 1.6,
                  "extra large": 1.6, "jumbo": 1.8}.get(size.lower(), 1.0)
    return grams
