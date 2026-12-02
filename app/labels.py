"""Sorts ingredients into a few fixed groups.

Baking:  Dry, Wet, Add-ins, To finish
Cooking: Main, Seasoning, Sauce & liquids, To finish
"""
from __future__ import annotations

import re

DRY, WET, ADD_INS = "Dry", "Wet", "Add-ins"
MAIN, SEASONING, SAUCE = "Main", "Seasoning", "Sauce & liquids"
FINISH = "To finish"
ORDER = [DRY, WET, ADD_INS, MAIN, SEASONING, SAUCE, FINISH]

# First match wins, so "beef stock" is a liquid before "beef" is meat.
_ROLES = [(role, re.compile(r"\b(?:" + words + r")(?:s|es)?\b", re.I)) for role, words in [
    ("dry", r"flour(?! tortilla)|corn ?starch|cornflour|cornmeal|cocoa(?! butter)|yeast|baking (?:powder|soda)"
            r"|bicarb\w*|bicarbonate of soda|cream of tartar|milk powder|dry milk"),
    ("crumb", r"oat|breadcrumb|bread crumb|panko|graham cracker crumb"),
    ("produce", r"(?:red|green|yellow|orange|bell|sweet|romano|jalape[nñ]o) pepper(?! flake)"),
    ("seasoning", r"stock cube|bouillon|seasoning|spice|peppercorn|^pepper$|(?:black|white|ground|cayenne) pepper"
                  r"|salt and pepper|pepper flake|crushed red pepper|chill?i (?:powder|flake)"
                  r"|\w+ powder"),
    ("liquid", r"stock|broth|wine|beer|water|buttermilk|milk(?! chocolate)|juice|vinegar|coffee|extract|vanilla"),
    ("sauce", r"sauce|paste|passata|pur[eé]e|ketchup|mustard|mayo|mayonnaise|chutney|salsa|pesto|sriracha|tamari"
              r"|miso|tahini|(?:chopped|crushed|canned|tinned|diced|plum) tomato(?:e)?|cr[eè]me fra[iî]che"
              r"|cream|yogh?urt|honey|syrup|molasses|(?:peanut|almond|cashew|nut) butter"),
    ("fat", r"butter(?! bean)|oil|ghee|lard|shortening"),
    ("pasta", r"pasta|spaghetti|noodle|lasagn[ea]|macaroni|penne|linguine|fettuccine|tagliatelle|orzo|ramen"),
    ("egg", r"egg|yolk|egg white"),
    ("meat", r"beef|pork|chicken|turkey|lamb|veal|duck|sausage|bacon|steak|ham|mince|prosciutto|pancetta|chorizo"
             r"|salmon|cod|tuna|shrimp|prawn|fish|haddock|mussel|clam|scallop|crab"),
    ("herb", r"parsley|cilantro|coriander|basil|thyme|rosemary|oregano|marjoram|sage|dill|mint|chive"
             r"|bay lea(?:f|ve)|tarragon"),
    ("seasoning", r"salt|cumin|paprika|turmeric|cinnamon|nutmeg|allspice|cardamom|garam masala"
                  r"|ground (?:ginger|clove)"),
    ("sugar", r"sugar"),
    ("fruit", r"apple|banana|lemon|lime|orange|pumpkin"),
]]
_FROM_KIND = {"dry": "seasoning", "wet": "liquid", "fat": "fat", "egg": "egg", "sugar": "sugar"}

_FINISH = re.compile(r"\b(?:scatter|sprinkle|garnish|top(?:ped)? with|drizzle|serve[ds]?)\b", re.I)
_BAKING = re.compile(r"\b(?:baking (?:powder|soda)|bicarb\w*|yeast|self-rais\w+|self-rising)\b", re.I)
_BAKING_STEP = re.compile(r"\b(?:(?:dry|wet) ingredients|batter|dough)\b", re.I)


def role(name: str, kind: str = "other") -> str | None:
    return next((r for r, pat in _ROLES if pat.search(name)), _FROM_KIND.get(kind))


def is_baking(names: list[str], steps: list[str]) -> bool:
    roles = {role(n) for n in names}
    if "meat" in roles:
        return False
    if any(_BAKING.search(n) for n in names) or any(_BAKING_STEP.search(s) for s in steps):
        return True
    # brownies, shortbread: no baking powder, but flour, sugar and eggs or butter
    savoury = any(re.search(r"\b(?:onion|garlic)", n, re.I) for n in names)
    return {"dry", "sugar"} <= roles and bool(roles & {"egg", "fat"}) and not savoury


def is_finishing(before: str) -> bool:
    """Is an ingredient a topping or a side, given the words ahead of it in its sentence?"""
    return bool(_FINISH.search(before))


def bucket(name: str, kind: str, line: str, baking: bool) -> str:
    r = role(name, kind)
    if baking:
        if r in ("dry", "crumb", "seasoning", "sugar"):
            return DRY
        if r in ("liquid", "sauce", "fat", "egg"):
            return WET
        if r == "fruit" and re.search(r"\b(?:mashed|pur[eé]ed?|juiced?)\b", line, re.I):
            return WET
        return ADD_INS
    if r in ("seasoning", "herb", "sugar"):
        return SEASONING
    if r in ("liquid", "sauce", "fat", "dry"):  # flour and cornstarch thicken the sauce
        return SAUCE
    return MAIN
