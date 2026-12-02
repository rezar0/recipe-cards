"""Run with:  python -m pytest -q"""
from pathlib import Path

from app.pipeline import build_card, recipe_from_html, recipe_from_text

SAMPLES = Path(__file__).parent / "samples"


def card(name):
    src = (SAMPLES / name).read_text(encoding="utf-8")
    raw = recipe_from_html(src, "https://example.com/r") if name.endswith(".html") else recipe_from_text(src)
    return build_card(raw)


def step_text(c, n):
    out = ""
    for sg in c["steps"][n - 1]:
        out += sg["text"] + "".join(f"[{ch['amt']}]" for ch in sg.get("chips", []))
    return out


def find(c, name):
    return next(i for i in c["ing"].values() if i.name == name)


def labels(c):
    return [g["label"] for s in c["sections"] for g in s["groups"]]


def test_cookies_weights_and_groups():
    c = card("cookies.txt")
    assert find(c, "unsalted butter").primary == "227 g"
    assert find(c, "unsalted butter").secondary == "1 cup (2 sticks)"
    assert find(c, "all-purpose flour").primary == "270 g"
    assert find(c, "vanilla extract").primary == "2 tsp"        # extracts stay in spoons
    assert find(c, "eggs").secondary == "≈ 100 g"
    assert "Dry" in labels(c) and "Wet" in labels(c)
    assert "flour[270 g]" in step_text(c, 2)


def test_stew_fractions_and_head_nouns():
    c = card("stew.html")
    assert c["yields"] == "6 servings"
    assert "beef[907 g]" in step_text(c, 1)                     # "beef chuck" found as "beef"
    assert "half the olive oil[19 g]" in step_text(c, 2)
    assert "remaining oil[the rest]" in step_text(c, 2)
    assert "Dry" not in labels(c)                   # beef + seasoning isn't "dry"


def test_cake_sections_pick_the_right_duplicate():
    c = card("cake.txt")
    assert [s["title"] for s in c["sections"]] == ["For the cake", "For the frosting"]
    assert "salt[¾ tsp]" in step_text(c, 2)                     # cake salt, not frosting pinch
    s6 = step_text(c, 6)
    assert "butter[114 g]" in s6 and "cocoa[56 g]" in s6 and "cream[79 g]" in s6


def test_paste_without_headers():
    c = build_card(recipe_from_text(
        "Simple Vinaigrette\n3 tablespoons olive oil\n1 tablespoon red wine vinegar\n"
        "1 teaspoon dijon mustard\nWhisk the mustard and vinegar together, then slowly whisk in the oil."
    ))
    assert c["title"] == "Simple Vinaigrette"
    assert c["count"] == 3 and len(c["steps"]) == 1
