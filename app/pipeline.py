"""Turn a recipe URL or pasted text into a card-ready structure.

Steps: get raw recipe -> parse each ingredient -> convert to grams ->
find ingredients in each step -> group ingredients by where they're used.
No AI services: recipe-scrapers reads the site's structured data and
ingredient-parser-nlp is a small local model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from urllib.parse import urlparse

import httpx
from ingredient_parser import parse_ingredient

from .labels import finishing, group_label, is_baking
from .weights import (
    DRY_KINDS, TABLE, WET_KINDS, each_grams, mass_to_g, unit_key, volume_to_ml,
)

# ---------------------------------------------------------------- raw input


@dataclass
class RawRecipe:
    title: str = "Untitled recipe"
    url: str | None = None
    host: str | None = None
    image: str | None = None
    yields: str | None = None
    total_time: int | None = None
    groups: list[tuple[str | None, list[str]]] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)


class RecipeError(Exception):
    pass


BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch_html(url: str) -> str:
    if not re.match(r"^https?://", url):
        url = "https://" + url
    try:
        r = httpx.get(url, headers=BROWSER_HEADERS, follow_redirects=True, timeout=20)
    except httpx.HTTPError as e:
        raise RecipeError(f"Couldn't reach that site ({e.__class__.__name__}).") from e
    if r.status_code in (401, 403, 429, 503):
        raise RecipeError(
            "That site blocked the request (it does this to servers). "
            "Open the recipe in your browser and use the Make card bookmark (below), "
            "or copy the recipe text and use Paste."
        )
    if r.status_code >= 400:
        raise RecipeError(f"The site returned an error ({r.status_code}).")
    return r.text


def _safe(fn, default=None):
    try:
        v = fn()
        return v if v not in ("", [], None) else default
    except Exception:
        return default


def recipe_from_html(html: str, url: str) -> RawRecipe:
    from recipe_scrapers import scrape_html

    try:
        s = scrape_html(html, org_url=url, supported_only=False)
    except Exception as e:
        raise RecipeError(
            "Couldn't find a recipe on that page. Copy the recipe text and use Paste instead."
        ) from e

    ingredients = _safe(s.ingredients, [])
    steps = _safe(s.instructions_list, [])
    if not steps:
        text = _safe(s.instructions, "")
        steps = [ln for ln in text.split("\n") if ln.strip()]
    if not ingredients:
        raise RecipeError(
            "Found the page but no ingredient list in it. Copy the recipe text and use Paste instead."
        )

    groups: list[tuple[str | None, list[str]]] = []
    src_groups = _safe(s.ingredient_groups, [])
    if src_groups and len(src_groups) > 1 and any(g.purpose for g in src_groups):
        groups = [(g.purpose, list(g.ingredients)) for g in src_groups]
    else:
        groups = [(None, ingredients)]

    return RawRecipe(
        title=_safe(s.title, "Untitled recipe"),
        url=url,
        host=urlparse(url).netloc.removeprefix("www."),
        image=_safe(s.image),
        yields=_safe(s.yields),
        total_time=_safe(s.total_time),
        groups=groups,
        steps=[clean_step(x) for x in steps if clean_step(x)],
    )


ING_HEADER = re.compile(r"^\s*ingredients?\s*:?\s*$", re.I)
STEP_HEADER = re.compile(
    r"^\s*(instructions?|directions?|method|steps|preparation|how to make( it)?)\s*:?\s*$", re.I
)
OTHER_HEADER = re.compile(r"^\s*(notes?|nutrition|equipment|tips?)\s*:?\s*$", re.I)
SUBGROUP = re.compile(r"^\s*(for (the )?[^\d].{0,40}|[A-Za-z][A-Za-z '&-]{1,40}):\s*$", re.I)
STARTS_QTY = re.compile(r"^\s*([\d½⅓⅔¼¾⅛⅜⅝⅞]|a |an |one |two |three |pinch|dash|handful)", re.I)


def clean_step(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text)).strip()
    text = re.sub(r"^(step\s*\d+[:.)]?|\d+[.)]|[-•*])\s*", "", text, flags=re.I)
    return text.strip()


def recipe_from_text(text: str) -> RawRecipe:
    lines = [ln.strip() for ln in text.replace("\r", "").split("\n")]
    lines = [ln for ln in lines if ln]
    if not lines:
        raise RecipeError("Paste a recipe first.")

    title = None
    ing_lines: list[tuple[str | None, str]] = []
    step_lines: list[str] = []
    has_headers = any(ING_HEADER.match(l) for l in lines) or any(STEP_HEADER.match(l) for l in lines)

    if has_headers:
        mode = "pre"
        purpose = None
        for ln in lines:
            if ING_HEADER.match(ln):
                mode = "ing"
                continue
            if STEP_HEADER.match(ln):
                mode = "step"
                continue
            if OTHER_HEADER.match(ln):
                mode = "skip"
                continue
            if mode == "pre":
                if title is None:
                    title = ln
                continue
            if mode == "ing":
                if SUBGROUP.match(ln) and not STARTS_QTY.match(ln):
                    purpose = ln.rstrip(":").strip()
                    continue
                ing_lines.append((purpose, re.sub(r"^[-•*▢☐]\s*", "", ln)))
            elif mode == "step":
                if re.match(r"^\s*step\s*\d+\s*:?\s*$", ln, re.I):
                    continue
                c = clean_step(ln)
                if c:
                    step_lines.append(c)
    else:
        for i, ln in enumerate(lines):
            looks_ing = STARTS_QTY.match(ln) and len(ln) < 90 and not ln.endswith(".")
            if i == 0 and not looks_ing:
                title = ln
            elif looks_ing:
                ing_lines.append((None, ln))
            else:
                step_lines.append(clean_step(ln))

    if not ing_lines:
        raise RecipeError(
            "Couldn't tell which lines are ingredients. Try adding a line that says "
            "'Ingredients' above them and 'Instructions' above the steps."
        )

    groups: list[tuple[str | None, list[str]]] = []
    for purpose, line in ing_lines:
        if groups and groups[-1][0] == purpose:
            groups[-1][1].append(line)
        else:
            groups.append((purpose, [line]))
    if len(groups) == 1:
        groups = [(None, groups[0][1])]

    return RawRecipe(title=title or "Pasted recipe", groups=groups, steps=step_lines)


# ---------------------------------------------------------------- ingredients

UNIT_ABBR = {
    "cup": ("cup", "cups"), "tablespoon": ("tbsp", "tbsp"), "teaspoon": ("tsp", "tsp"),
    "fluid_ounce": ("fl oz", "fl oz"), "ounce": ("oz", "oz"), "pound": ("lb", "lb"),
    "gram": ("g", "g"), "kilogram": ("kg", "kg"), "milliliter": ("ml", "ml"),
    "liter": ("l", "l"), "pint": ("pint", "pints"), "quart": ("quart", "quarts"),
    "gallon": ("gallon", "gallons"), "pinch": ("pinch", "pinches"), "dash": ("dash", "dashes"),
}
FRAC_CHARS = {Fraction(1, 2): "½", Fraction(1, 3): "⅓", Fraction(2, 3): "⅔",
              Fraction(1, 4): "¼", Fraction(3, 4): "¾", Fraction(1, 8): "⅛",
              Fraction(3, 8): "⅜", Fraction(5, 8): "⅝", Fraction(7, 8): "⅞"}


def fmt_qty(q) -> str:
    if q is None:
        return ""
    q = Fraction(q).limit_denominator(16)
    whole, rem = divmod(q.numerator, q.denominator)
    rem = Fraction(rem, q.denominator)
    if rem == 0:
        return str(whole)
    if rem in FRAC_CHARS:
        return (str(whole) if whole else "") + FRAC_CHARS[rem]
    return f"{float(q):.2f}".rstrip("0").rstrip(".")


def fmt_amount(a) -> str:
    """Tidy display of one parser amount, e.g. '2¼ cups', '1–2 tbsp'."""
    if hasattr(a, "amounts"):  # composite: "1 lb 2 oz"
        return " + ".join(fmt_amount(x) for x in a.amounts)
    q, qmax = a.quantity, a.quantity_max
    qtxt = fmt_qty(q)
    if getattr(a, "RANGE", False) and qmax and qmax != q:
        qtxt = f"{fmt_qty(q)}–{fmt_qty(qmax)}"
    u = unit_key(a.unit)
    if u in UNIT_ABBR:
        one, many = UNIT_ABBR[u]
        ref = qmax or q or 1
        utxt = one if ref <= 1 else many
    else:
        utxt = re.sub(r"\btablespoons?\b", "tbsp", str(a.unit or ""))  # "heaping tablespoons"
        utxt = re.sub(r"\bteaspoons?\b", "tsp", utxt)
    return f"{qtxt} {utxt}".strip()


def fmt_g(g: float) -> str:
    if g < 10:
        v = round(g * 2) / 2
        return (f"{v:.1f}".rstrip("0").rstrip(".")) + " g"
    return f"{int(round(g)):,} g"


def fmt_g_range(lo: float, hi: float | None) -> str:
    if hi and abs(hi - lo) > 0.01:
        return f"{fmt_g(lo).removesuffix(' g')}–{fmt_g(hi)}"
    return fmt_g(lo)


@dataclass
class Ingredient:
    id: int
    line: str
    name: str
    names: list[str]
    prep: str | None
    comment: str | None
    size: str | None
    section: int
    kind: str = "other"
    grams: float | None = None
    grams_max: float | None = None
    source: str | None = None  # mass | volume | count
    primary: str = ""
    secondary: str | None = None
    note: str | None = None
    first_use: tuple[int, int] | None = None
    color: int = 0
    group: int = -1

    @property
    def amount_label(self) -> str:
        """What gets shown inline in the steps."""
        if self.grams and self.source in ("mass", "volume") and self.primary.endswith(" g"):
            return fmt_g_range(self.grams, self.grams_max)
        return self.primary or ""


def _sum_grams(amount, entry) -> tuple[float | None, float | None, str | None]:
    """Grams for one parser amount -> (min, max, source)."""
    if hasattr(amount, "amounts"):
        total, src = 0.0, None
        for part in amount.amounts:
            g, _, s = _sum_grams(part, entry)
            if g is None:
                return None, None, None
            total += g
            src = src or s
        return total, None, src
    u = unit_key(amount.unit)
    q = float(amount.quantity) if amount.quantity is not None else None
    qmax = float(amount.quantity_max) if amount.quantity_max is not None else None
    if q is None:
        return None, None, None
    mg = mass_to_g(u)
    if mg:
        return q * mg, (qmax * mg if qmax and qmax != q else None), "mass"
    ml = volume_to_ml(u)
    if ml and entry and entry.g_per_cup:
        per_ml = entry.g_per_cup / 236.588
        return q * ml * per_ml, (qmax * ml * per_ml if qmax and qmax != q else None), "volume"
    return None, None, None


# "90g pack prosciutto", "2 x 125g balls mozzarella": the parser reads "g packs" as one
# unit for these words, so work out the total ourselves.
PACK_SIZE = re.compile(
    r"^\s*(?:(?P<n>\d+)\s*(?:[x×]\s*|\s))?\(?(?P<size>\d+(?:\.\d+)?)\s*(?P<unit>kg|g|ml)\)?\s+"
    r"(?P<word>pack|packet|ball|tub|bar|pot(?! barley)|punnet|pouch|carton|log|slab|wheel|wedge|tray|tube)"
    r"(?:s|es)?\s+(?:of\s+)?(?=\w)", re.I)


def split_pack(line: str) -> tuple[str, str | None]:
    """'2 x 90g packs ham' -> ('180 g ham', '2 packs'); other lines come back unchanged."""
    m = PACK_SIZE.match(line)
    if not m:
        return line, None
    n, word = int(m["n"] or 1), m["word"].lower()
    total = f"{n * float(m['size']):.2f}".rstrip("0").rstrip(".")
    label = f"{n} {word if n == 1 else _plural(word)}"
    if m["unit"].lower() == "ml":
        label += f" ({m['size']} ml)"
    return f"{total} {m['unit'].lower()} {line[m.end():]}", label


STEP_UNIT = r"(tablespoons?|tbsps?|teaspoons?|tsps?|cups?|ml|g)"


def add_missing_unit(ing: Ingredient, steps: list[str]) -> Ingredient:
    """Some sites drop the unit ('2 olive oil'). Take it from a step that says
    '2 tbsp olive oil', but only if the steps agree on one unit."""
    m = re.match(r"^([\d½⅓⅔¼¾⅛⅜⅝⅞./]+) (?=[A-Za-z])", ing.line)
    entry = TABLE.lookup(ing.name)
    if not m or ing.grams or re.search(r"[A-Za-z]", ing.primary) or not entry or entry.each:
        return ing
    pat = re.compile(rf"(?<![\d./½⅓⅔¼¾⅛⅜⅝⅞]){re.escape(m[1])}\s*{STEP_UNIT}\s+(?:of\s+)?"
                     rf"(?:the\s+)?{re.escape(ing.name)}\b", re.I)
    units = {u.lower().rstrip("s") for step in steps for u in pat.findall(step)}
    if len(units) != 1:
        return ing
    fixed = build_ingredient(ing.id, f"{m[1]} {units.pop()} {ing.line[m.end():]}", ing.section)
    fixed.line = ing.line
    return fixed


def build_ingredient(idx: int, line: str, section: int) -> Ingredient:
    parse_line, pack = split_pack(line)
    p = parse_ingredient(parse_line)
    names = [n.text for n in (p.name or [])]
    name = " and ".join(names) if names else line
    def _low(t):
        return t[0].lower() + t[1:] if t and not t[:2].isupper() else t
    prep = _low(p.preparation.text) if p.preparation else None
    extras = [x.text for x in (p.comment, getattr(p, "purpose", None)) if x]
    comment = _low(", ".join(extras)) if extras else None
    size = p.size.text if p.size else None
    entry = TABLE.lookup(name) if names else None

    ing = Ingredient(id=idx, line=line, name=name, names=names or [line], prep=prep,
                     comment=comment, size=size, section=section,
                     kind=entry.kind if entry else "other")
    amounts = list(p.amount or [])
    if not amounts:
        ing.primary = ""
        return ing

    # pick the best amount to convert: real mass > volume > count
    container = next((a for a in amounts if not hasattr(a, "amounts") and not a.SINGULAR
                      and mass_to_g(unit_key(a.unit)) is None
                      and volume_to_ml(unit_key(a.unit)) is None), None)
    grams = gmax = src = None
    for a in amounts:
        g, gx, s = _sum_grams(a, entry)
        if s == "mass":
            mult = float(container.quantity) if (getattr(a, "SINGULAR", False) and container
                                                  and container.quantity) else 1.0
            grams, gmax, src = g * mult, (gx * mult if gx else None), "mass"
            break
    if grams is None:
        for a in amounts:
            g, gx, s = _sum_grams(a, entry)
            if s == "volume":
                grams, gmax, src = g, gx, s
                break
    if grams is None and entry and entry.each and not (prep and re.search(r"juice|zest", prep, re.I)):
        a = amounts[0]
        if not hasattr(a, "amounts") and a.quantity is not None:
            each = each_grams(entry, unit_key(a.unit), size)
            if each:
                grams = float(a.quantity) * each
                gmax = float(a.quantity_max) * each if a.RANGE and a.quantity_max else None
                src = "count"

    # original measure (minus any gram amounts the site already gave)
    parts, counted = [], 0  # counted: which part a size like "large" describes
    for a in amounts:
        if not hasattr(a, "amounts") and unit_key(a.unit) in ("gram", "kilogram"):
            continue
        t = fmt_amount(a)
        if not hasattr(a, "amounts") and not unit_key(a.unit):
            counted = len(parts)
        parts.append(t)
    size = size.strip("() ") if size else None
    if size and src != "mass" and parts:
        if len(f"{parts[counted]} {size}") <= 13:
            parts[counted] += f" {size}"
        else:  # too long for the amount column, so it goes after the name
            ing.comment = f"{size}, {ing.comment}" if ing.comment else size
    if pack:
        parts = [pack]
    main, others = (parts[0], parts[1:]) if parts else ("", [])
    orig = " ".join([main] + [f"({t})" for t in others]).strip()

    ing.grams, ing.grams_max, ing.source = grams, gmax, src
    if entry and entry.note and src == "volume":
        ing.note = f"{name[:1].upper() + name[1:]}: {entry.note}"

    if src == "mass":
        ing.primary = fmt_g_range(grams, gmax)
        ing.secondary = orig or None
    elif src == "volume":
        if grams >= 5 and not (entry and entry.prefer_volume):
            ing.primary, ing.secondary = fmt_g_range(grams, gmax), orig
        else:
            ing.primary, ing.secondary = orig, fmt_g_range(grams, gmax)
    elif src == "count":
        ing.primary = main
        ing.secondary = ", ".join(others + ["≈ " + fmt_g_range(grams, gmax)])
    else:
        ing.primary, ing.secondary = main, ", ".join(others) or None
    return ing


# ---------------------------------------------------------------- matching

GENERIC_ALONE = {
    "powder", "extract", "sauce", "juice", "leaves", "chips", "pieces", "chunks", "seeds",
    "flakes", "paste", "mix", "mixture", "fresh", "large", "small", "whole", "ground",
    "dried", "chopped", "cloves", "clove", "leaf", "bay",
}
HEAD_NOUNS = {
    "beef", "pork", "chicken", "turkey", "lamb", "veal", "duck", "salmon", "shrimp", "fish",
    "cod", "tuna", "tofu", "sausage", "bacon", "steak", "ham", "garlic", "chocolate", "tomato",
    "tomatoes", "potatoes", "potato", "mushrooms", "beans", "lemon", "lime", "orange", "cheese",
}
NOT_A_HEAD_FOR = {"broth", "stock", "bouillon", "fat", "sauce", "juice", "zest", "paste",
                  "powder", "extract", "drippings", "base", "puree", "purée"}
TRAILING_GENERIC = {"chips", "chunks", "morsels", "pieces", "extract", "powder"}
CREAM_VERB_AFTER = re.compile(r"^\s+(the|together|until|it|them|butter)\b", re.I)


def _singular(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("oes"):
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _plural(w: str) -> str:
    if w.endswith("y") and not w.endswith(("ey", "ay", "oy")):
        return w[:-1] + "ies"
    if w.endswith(("o", "ch", "sh")):
        return w + "es"
    if w.endswith("s"):
        return w
    return w + "s"


_TABLE_TERMS = {t for e in TABLE.entries for t in e.match if " " not in t}


def ingredient_terms(names: list[str]) -> set[str]:
    terms: set[str] = set()
    for nm in names:
        toks = re.sub(r"[^a-z0-9' -]", " ", nm.lower()).split()
        if not toks:
            continue
        for i in range(len(toks)):
            t = " ".join(toks[i:])
            if i == len(toks) - 1 and toks[i] in GENERIC_ALONE and len(toks) > 1:
                continue
            terms.add(t)
        # "beef chuck" -> "beef", "garlic cloves" -> "garlic"
        # (but "beef stock cubes" aren't "beef")
        what = toks[-2] if len(toks) > 2 and toks[-1] in {"cube", "cubes", "granules"} else toks[-1]
        if len(toks) >= 2 and what not in NOT_A_HEAD_FOR:
            for j in range(len(toks) - 1):
                if toks[j] in HEAD_NOUNS or TABLE.lookup(toks[j]) and toks[j] in _TABLE_TERMS:
                    terms.add(toks[j])
        if len(toks) >= 2 and toks[-1] in TRAILING_GENERIC:
            terms.add(" ".join(toks[:-1]))
            if len(toks) >= 3:
                terms.add(toks[-2])
    out = set()
    for t in terms:
        words = t.split()
        last = words[-1]
        out.add(t)
        out.add(" ".join(words[:-1] + [_singular(last)]))
        out.add(" ".join(words[:-1] + [_plural(last)]))
    return {t for t in out if len(t) >= 3}


FRACTION_BEFORE = re.compile(
    r"(half|one[- ]half|1/2|½|a third|one[- ]third|1/3|⅓|a quarter|one[- ]quarter|1/4|¼|"
    r"two[- ]thirds|2/3|⅔|three[- ]quarters|3/4|¾)\s+(?:of\s+)?(?:the\s+)?(?:\w+\s+)?$",
    re.I,
)
FRACTION_VALUE = {
    "half": 0.5, "one half": 0.5, "one-half": 0.5, "1/2": 0.5, "½": 0.5,
    "a third": 1 / 3, "one third": 1 / 3, "one-third": 1 / 3, "1/3": 1 / 3, "⅓": 1 / 3,
    "a quarter": 0.25, "one quarter": 0.25, "one-quarter": 0.25, "1/4": 0.25, "¼": 0.25,
    "two thirds": 2 / 3, "two-thirds": 2 / 3, "2/3": 2 / 3, "⅔": 2 / 3,
    "three quarters": 0.75, "three-quarters": 0.75, "3/4": 0.75, "¾": 0.75,
}
REST_BEFORE = re.compile(r"(remaining|rest of the|reserved)\s+(?:\w+\s+)?$", re.I)
MIXTURE_AFTER = re.compile(r"^\s*(mixture|mix|batter|dough)\b", re.I)
GROUP_PHRASE = re.compile(
    r"\b(dry ingredients|dry mixture|flour mixture|wet ingredients|wet mixture)\b", re.I
)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(])")


def annotate_steps(steps: list[str], ings: list[Ingredient], section_titles=None):
    """Return per-step segment lists and set first_use on ingredients."""
    form_to_ids: dict[str, list[int]] = {}
    full_names = {i.id: {n.lower() for n in i.names} for i in ings}
    for ing in ings:
        for t in ingredient_terms(ing.names):
            form_to_ids.setdefault(t, []).append(ing.id)
    forms = sorted(form_to_ids, key=len, reverse=True)
    patterns = [(f, re.compile(r"(?<![\w-])" + re.escape(f) + r"(?![\w-])", re.I)) for f in forms]
    by_id = {i.id: i for i in ings}

    # words that point a step at a section, e.g. "frosting" -> section 1
    section_words: list[tuple[re.Pattern, int]] = []
    for sec, title in enumerate(section_titles or []):
        if not title:
            continue
        for w in re.findall(r"[a-z]{4,}", title.lower()):
            if w not in {"for", "the", "with", "optional", "topping"} or w == "topping":
                section_words.append((re.compile(r"\b" + w + r"s?\b", re.I), sec))

    used_before: set[int] = set()
    prev_section = None
    out = []
    for s_idx, step in enumerate(steps):
        # sentence boundaries for grouping
        bounds, pos = [], 0
        for sent in SENT_SPLIT.split(step):
            start = step.find(sent, pos)
            bounds.append(start)
            pos = start + len(sent)

        def sent_of(ch: int) -> int:
            k = 0
            for j, b in enumerate(bounds):
                if ch >= b:
                    k = j
            return k

        spans: list[tuple[int, int, str]] = []
        taken = [False] * len(step)
        for m in GROUP_PHRASE.finditer(step):
            spans.append((m.start(), m.end(), "__group__"))
            for k in range(m.start(), m.end()):
                taken[k] = True
        for f, pat in patterns:
            for m in pat.finditer(step):
                if any(taken[m.start():m.end()]):
                    continue
                spans.append((m.start(), m.end(), f))
                for k in range(m.start(), m.end()):
                    taken[k] = True
        spans.sort()

        # which section is this step about? explicit words first, then unambiguous matches
        votes: dict[int, int] = {}
        for pat, sec in section_words:
            if pat.search(step):
                votes[sec] = votes.get(sec, 0) + 10
        for _st, _en, f in spans:
            if f != "__group__" and len(form_to_ids[f]) == 1:
                sec = by_id[form_to_ids[f][0]].section
                votes[sec] = votes.get(sec, 0) + 1
        step_section = max(votes, key=votes.get) if votes else prev_section

        segs = []
        cursor = 0
        in_step: set[int] = set()
        for start, end, form in spans:
            if start > cursor:
                segs.append({"text": step[cursor:start]})
            text = step[start:end]
            cursor = end
            if form == "__group__":
                kind = "dry" if text.lower().startswith(("dry", "flour")) else "wet"
                segs.append({"text": text, "group_ref": kind})
                continue

            cands = form_to_ids[form]
            if form == "cream" and CREAM_VERB_AFTER.match(step[end:end + 12]):
                segs.append({"text": text})
                continue
            if len(cands) == 1:
                ing_id = cands[0]
                multi = [ing_id]
            else:
                fresh = [c for c in cands if c not in used_before and c not in in_step]
                same = [c for c in fresh if by_id[c].section == step_section]
                if same:
                    fresh = same
                exact = [c for c in fresh if form.lower() in full_names[c]]
                is_plural_shared = form.endswith("s") and not any(
                    form.lower() in full_names[c] for c in cands)
                if is_plural_shared and len(fresh) > 1:
                    multi = fresh
                elif exact:
                    multi = [exact[0]]
                elif fresh:
                    multi = [fresh[0]]
                else:
                    multi = [cands[0]]
                ing_id = multi[0]

            before = step[max(0, start - 30):start]
            after = step[end:end + 12]
            if MIXTURE_AFTER.match(after):
                segs.append({"text": text})
                continue
            fm = FRACTION_BEFORE.search(before)
            rest = REST_BEFORE.search(before)

            chips = []
            for iid in multi:
                ing = by_id[iid]
                label = None
                if fm:
                    f = FRACTION_VALUE.get(fm.group(1).lower().replace("  ", " "), None)
                    if f and ing.grams and ing.source in ("mass", "volume"):
                        label = fmt_g(ing.grams * f)
                    elif f:
                        label = f"{fm.group(1)} of {ing.primary}".strip()
                elif rest:
                    label = "the rest" if iid in used_before or iid in in_step else ing.amount_label
                elif iid in used_before or iid in in_step:
                    label = None
                else:
                    label = ing.amount_label or None
                if ing.first_use is None:
                    ing.first_use = (s_idx, sent_of(start))
                if label:
                    chips.append({"ing": iid, "amt": label})
                in_step.add(iid)
            segs.append({"text": text, "chips": chips, "ing": multi[0]})
        if cursor < len(step):
            segs.append({"text": step[cursor:]})
        used_before |= in_step
        if in_step:
            secs = [by_id[i].section for i in in_step]
            prev_section = max(set(secs), key=secs.count)
        out.append(segs)
    return out


REMAINING = re.compile(
    r"\b(?:(?:all (?:of )?)?(?:the )?(?:remaining|other) ingredients|(?:the )?rest of the ingredients"
    r"|all (?:of )?(?:the )?ingredients)\b", re.I)
SERVING_SECTION = re.compile(r"\b(serv\w*|garnish\w*|topping\w*)\b", re.I)


def assign_remaining(steps, ings, segments, section_titles) -> None:
    """Give ingredients no step names to the step that says "add the remaining ingredients"."""
    found = next(((n, m) for n, step in enumerate(steps) if (m := REMAINING.search(step))), None)
    if not found:
        return
    n, m = found
    main = {i.section for i in ings if not SERVING_SECTION.search(section_titles[i.section] or "")}
    earlier = [i for i in ings if i.first_use and i.first_use[0] <= n and i.section in main]
    if earlier and len(main) > 1:
        main = {max(earlier, key=lambda i: i.first_use).section}

    def only_topped_up(ing) -> bool:  # "add more salt" later on means it already went in
        if ing.first_use[0] <= n:
            return False
        sentence = SENT_SPLIT.split(steps[ing.first_use[0]])[ing.first_use[1]]
        return any(re.search(rf"\bmore {re.escape(t)}\b", sentence, re.I) for t in ingredient_terms(ing.names))

    rest = [i for i in ings if i.section in main and (i.first_use is None or only_topped_up(i))]
    if not rest:
        return
    ids = {i.id for i in rest}
    for segs in segments[n:]:
        for seg in segs:
            if "chips" in seg:
                seg["chips"] = [c for c in seg["chips"] if c["ing"] not in ids]
    sent = len(SENT_SPLIT.split(steps[n][:m.start()] + "x")) - 1
    for i in rest:
        i.first_use = (n, sent)

    # split the phrase into its own segment so the card can list what it covers
    pos = 0
    for k, seg in enumerate(segments[n]):
        a, b = m.start() - pos, m.end() - pos
        text = seg["text"]
        if 0 <= a and b <= len(text) and "chips" not in seg and "group_ref" not in seg:
            segments[n][k:k + 1] = [x for x in (
                {"text": text[:a]}, {"text": text[a:b], "group_ref": "remaining", "ids": ids},
                {"text": text[b:]}) if x["text"]]
            break
        pos += len(text)


# ---------------------------------------------------------------- grouping

def classify(items: list[Ingredient]) -> str:
    d = sum(1 for i in items if i.kind in DRY_KINDS)
    w = sum(1 for i in items if i.kind in WET_KINDS)
    solid = sum(1 for i in items if i.kind not in DRY_KINDS | WET_KINDS | {"sugar"})
    if solid:
        return "mixed"
    if d >= 2 and w == 0:
        return "dry"
    if w >= 2 and d == 0:
        return "wet"
    if d + w >= 3 and d / (d + w) >= 0.75:
        return "dry"
    if d + w >= 3 and w / (d + w) >= 0.75:
        return "wet"
    return "mixed"


def finish_label(ing: Ingredient, steps: list[str]) -> str | None:
    """"Topping" or "To serve" if a late step scatters it on or serves it alongside."""
    step, sent = ing.first_use
    if step < len(steps) * 0.6:
        return None
    sentence = SENT_SPLIT.split(steps[step])[sent]
    for term in sorted(ingredient_terms(ing.names), key=len, reverse=True):
        m = re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", sentence, re.I)
        if m:
            return finishing(sentence[:m.start()])
    return None


def used_in(first: int, last: int) -> str:
    return f"Used in step {first}" if first == last else f"Used in steps {first}–{last}"


def group_section(items: list[Ingredient], steps: list[str], baking: bool) -> list[dict]:
    by_step: dict[int, dict[int, list[Ingredient]]] = {}
    unused = []
    for ing in items:
        if ing.first_use is None:
            unused.append(ing)
        else:
            s, sent = ing.first_use
            by_step.setdefault(s, {}).setdefault(sent, []).append(ing)

    groups = []
    for s in sorted(by_step):
        sents = by_step[s]
        finish: dict[str, list[Ingredient]] = {}
        for k in list(sents):
            for ing in list(sents[k]):
                if label := finish_label(ing, steps):
                    finish.setdefault(label, []).append(ing)
                    sents[k].remove(ing)
            if not sents[k]:
                del sents[k]
        clusters = [(k, sents[k], classify(sents[k])) for k in sorted(sents)]
        kinds = {c[2] for c in clusters}
        if len(clusters) > 1 and {"dry", "wet"} <= kinds:
            merged: list[list] = []
            for k, its, kind in clusters:
                if merged and merged[-1][2] == kind:
                    merged[-1][1].extend(its)
                else:
                    merged.append([k, list(its), kind])
            parts = merged
        else:
            allits = [i for _, its, _ in clusters for i in its]
            parts = [[clusters[0][0], allits, classify(allits)]] if allits else []
        named = [(its, kind, {"dry": "Dry", "wet": "Wet"}[kind] if baking and kind != "mixed"
                  else group_label([i.name for i in its])) for _k, its, kind in parts if its]
        named += [(its, "mixed", label) for label, its in finish.items()]
        for its, kind, label in named:
            prev = groups[-1] if groups else None
            if prev and prev["label"] == label and "mixed" in (kind, prev["kind"]):
                prev["items"] += its
                prev["last"] = s + 1
                prev["caption"] = used_in(prev["step"], s + 1)
            else:
                groups.append({"kind": kind, "step": s + 1, "last": s + 1, "items": its,
                               "label": label, "caption": used_in(s + 1, s + 1)})

    if unused:
        if groups:
            groups.append({"kind": "other", "step": None, "items": unused,
                           "label": "Extras",
                           "caption": "Not in the steps: for serving or as needed"})
        else:
            groups.append({"kind": "other", "step": None, "items": unused,
                           "label": None, "caption": None})
    return groups


# ---------------------------------------------------------------- assemble

def build_card(raw: RawRecipe) -> dict:
    ings: list[Ingredient] = []
    for sec_idx, (_purpose, lines) in enumerate(raw.groups):
        for line in lines:
            line = re.sub(r"\s+", " ", line).strip()
            line = re.sub(r"\(\s*,\s*", "(", line)  # some sites write "garlic (, minced)"
            if line:
                ings.append(build_ingredient(len(ings), line, sec_idx))

    ings = [add_missing_unit(i, raw.steps) for i in ings]

    titles = [g[0] for g in raw.groups]
    step_segments = annotate_steps(raw.steps, ings, titles)
    assign_remaining(raw.steps, ings, step_segments, titles)
    baking = is_baking([i.name for i in ings], raw.steps)

    sections = []
    color = 0
    all_groups = []
    for sec_idx, (purpose, _lines) in enumerate(raw.groups):
        items = [i for i in ings if i.section == sec_idx]
        if not items:
            continue
        groups = group_section(items, raw.steps, baking)
        if purpose and (len(items) < 5 or len(groups) < 2):
            groups = [{"kind": classify(items), "step": None, "items": sorted(
                items, key=lambda i: (i.first_use or (999, 0), i.id)),
                "label": None, "caption": None}]
        for g in groups:
            g["color"] = color % 8
            for it in g["items"]:
                it.color = g["color"]
            color += 1
            all_groups.append(g)
        sections.append({"title": purpose, "groups": groups})

    # fill "dry ingredients"/"wet ingredients" references in steps
    for segs in step_segments:
        for seg in segs:
            if seg.get("group_ref") == "remaining":
                rest = [i for i in ings if i.id in seg["ids"]]
                seg["ref_color"] = rest[0].color
                seg["ref_list"] = ", ".join(f"{i.name} {i.amount_label}".strip() for i in rest)
            elif "group_ref" in seg:
                g = next((g for g in all_groups if g["kind"] == seg["group_ref"]), None)
                if g:
                    seg["ref_color"] = g["color"]
                    seg["ref_list"] = ", ".join(i.name for i in g["items"])

    by_id = {i.id: i for i in ings}
    notes = sorted({i.note for i in ings if i.note})
    converted = sum(1 for i in ings if i.source == "volume")
    return {
        "title": raw.title,
        "url": raw.url,
        "host": raw.host,
        "image": raw.image,
        "yields": raw.yields,
        "total_time": raw.total_time,
        "sections": sections,
        "steps": step_segments,
        "ing": by_id,
        "notes": notes,
        "converted": converted,
        "count": len(ings),
    }


def card_from_url(url: str) -> dict:
    url = url.strip()
    if not re.match(r"^https?://", url):
        url = "https://" + url
    html = fetch_html(url)
    return build_card(recipe_from_html(html, url))


def card_from_html(html: str, url: str) -> dict:
    """Build a card from a page the visitor's own browser sent us."""
    if not re.match(r"^https?://[^/]", url) or not html.strip():
        raise RecipeError("The bookmark didn't send a recipe page. Open a recipe first, then use it.")
    return build_card(recipe_from_html(html, url))


def card_from_text(text: str) -> dict:
    return build_card(recipe_from_text(text))
