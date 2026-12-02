"""Names for ingredient groups: "Meat", "Spices", "Sauce", "Topping"..."""
from __future__ import annotations

import re

# First match wins, so "beef stock" is a liquid before "beef" is meat.
_ROLES = [(role, re.compile(r"\b(?:" + words + r")(?:s|es)?\b", re.I)) for role, words in [
    ("seasoning", r"stock cube|bouillon|seasoning|peppercorn|(?:black|white|ground|cayenne) pepper|salt and pepper"
                  r"|pepper flake|crushed red pepper|chill?i (?:powder|flake)|(?:garlic|onion|curry) powder"),
    ("liquid", r"stock|broth|wine|beer|water|buttermilk|milk|juice|vinegar|coffee"),
    ("sauce", r"sauce|paste|passata|pur[eé]e|ketchup|mustard|mayo|mayonnaise|chutney|salsa|pesto|sriracha|tamari"
              r"|miso|tahini|(?:chopped|crushed|canned|tinned|diced|plum) tomato(?:e)?|cr[eè]me fra[iî]che"
              r"|(?:sour|soured|double|single|heavy|whipping) cream|cream|yogh?urt|honey|maple syrup"),
    ("mixin", r"chocolate|chip|walnut|pecan|almond|peanut|cashew|pistachio|hazelnut|nut|raisin|currant|sultana"
              r"|dried cranberr(?:y|ie)|coconut|marshmallow|sprinkle|sesame seed|chia seed"),
    ("fat", r"butter|oil|ghee|lard|shortening"),
    ("egg", r"egg|yolk|egg white"),
    ("pasta", r"pasta|spaghetti|noodle|lasagn[ea]|macaroni|penne|linguine|fettuccine|tagliatelle|orzo|ramen"),
    ("grain", r"rice|quinoa|couscous|bulgur|barley|farro"),
    ("bean", r"bean|lentil|chickpea"),
    ("cheese", r"cheese|parmesan|mozzarella|cheddar|feta|pecorino|gruy[eè]re|ricotta|mascarpone|halloumi"),
    ("fish", r"salmon|cod|tuna|shrimp|prawn|fish|haddock|mussel|clam|scallop|crab"),
    ("meat", r"beef|pork|chicken|turkey|lamb|veal|duck|sausage|bacon|steak|ham|mince|prosciutto|pancetta|chorizo"),
    ("herb", r"parsley|cilantro|coriander lea(?:f|ve)|basil|thyme|rosemary|oregano|marjoram|sage|dill|mint|chive"
             r"|bay lea(?:f|ve)|tarragon"),
    ("seasoning", r"salt|cumin|paprika|turmeric|cinnamon|nutmeg|allspice|cardamom|garam masala|coriander"
                  r"|ground (?:ginger|clove)"),
    ("aromatic", r"onion|garlic|shallot|ginger|scallion|leek|lemongrass|celery"),
    ("fruit", r"apple|banana|lemon|lime|orange|blueberr(?:y|ie)|strawberr(?:y|ie)|raspberr(?:y|ie)|mango|peach|pear"),
    ("veg", r"carrot|pepper|tomato(?:e)?|potato(?:e)?|zucchini|courgette|mushroom|spinach|kale|broccoli|cauliflower"
            r"|cabbage|pea|corn|avocado|jalape[nñ]o|chill?i|aubergine|eggplant|cucumber|lettuce|squash|pumpkin"),
    ("sugar", r"sugar|syrup|molasses"),
    ("dry", r"flour|cornstarch|cornflour|cornmeal|cocoa|oat|breadcrumb|panko|yeast|baking (?:powder|soda)"),
]]
_NAMES = {
    "liquid": "Liquids", "sauce": "Sauce", "mixin": "Mix-ins", "egg": "Eggs", "pasta": "Pasta", "grain": "Grains",
    "bean": "Beans", "cheese": "Cheese", "fish": "Seafood", "meat": "Meat", "aromatic": "Aromatics",
    "fruit": "Fruit", "veg": "Vegetables", "sugar": "Sugar", "dry": "Dry", "herb": "Herbs", "seasoning": "Seasoning",
}
# These don't name a group when something bigger is in it: beef + salt + oil is "Meat".
_MINOR = {"fat", "seasoning", "herb", "sugar", "dry"}

_TOPPING = re.compile(r"\b(?:scatter|sprinkle|garnish|top(?:ped)? with|drizzle)\b", re.I)
_SERVE = re.compile(r"\bserve[ds]?\b", re.I)
_BAKING = re.compile(r"\b(?:baking (?:powder|soda)|bicarb\w*|yeast|self-rais\w+|self-rising)\b", re.I)
_BAKING_STEP = re.compile(r"\b(?:(?:dry|wet) ingredients|batter|dough)\b", re.I)


def role(name: str) -> str | None:
    return next((r for r, pat in _ROLES if pat.search(name)), None)


def is_baking(names: list[str], steps: list[str]) -> bool:
    return any(_BAKING.search(n) for n in names) or any(_BAKING_STEP.search(s) for s in steps)


def finishing(before: str) -> str | None:
    """Is an ingredient a topping or a side, given the words ahead of it in its sentence?"""
    if _TOPPING.search(before):
        return "Topping"
    return "To serve" if _SERVE.search(before) else None


def group_label(names: list[str]) -> str:
    roles = [role(n) for n in names]
    known = [r for r in roles if r]
    major = [r for r in known if r not in _MINOR]
    if not major and None in roles:         # only an unrecognised ingredient to go on
        unknown = [n for n, r in zip(names, roles) if not r]
        return unknown[0][:1].upper() + unknown[0][1:] if len(unknown) == 1 and len(unknown[0]) <= 22 else "Main"
    kinds = list(dict.fromkeys(major or known))
    if "sauce" in kinds and "liquid" in kinds:
        kinds.remove("liquid")
    if "veg" in kinds and "aromatic" in kinds:
        kinds.remove("aromatic")
    if not major and "fat" in kinds:
        if len(kinds) > 1:
            kinds.remove("fat")
        else:
            butter = ["butter" in n.lower() for n in names]
            return "Butter" if all(butter) else "Butter & oil" if any(butter) else "Oil"
    if kinds == ["seasoning"] and len(names) > 1:
        return "Spices" if not all(re.search(r"salt|pepper", n, re.I) for n in names) else "Seasoning"
    if len(names) == 1 and kinds[0] in ("dry", "sugar") and len(names[0]) <= 22:
        return names[0][:1].upper() + names[0][1:]
    if len(names) == 1 and kinds == ["liquid"]:
        return "Liquid"
    # meat leads, then whatever there's most of (ties stay in recipe order)
    kinds.sort(key=lambda k: (k not in ("meat", "fish"), -known.count(k)))
    text = " & ".join(_NAMES[k] if i == 0 else _NAMES[k].lower() for i, k in enumerate(kinds[:2]))
    return text if len(kinds) <= 2 else _NAMES[kinds[0]] + " & more"
