"""Run with:  python -m pytest -q"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.pipeline import build_card, build_ingredient, recipe_from_html, recipe_from_text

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


@pytest.mark.parametrize("line, name, primary, secondary", [
    ("90g pack prosciutto", "prosciutto", "90 g", "1 pack"),
    ("2 x 90g packs prosciutto", "prosciutto", "180 g", "2 packs"),
    ("125g ball mozzarella torn into thin strips", "mozzarella", "125 g", "1 ball"),
    ("100g bar dark chocolate", "dark chocolate", "100 g", "1 bar"),
    ("250g pack of cherry tomatoes", "cherry tomatoes", "250 g", "1 pack"),
    ("2 x 400g cans chopped tomatoes", "chopped tomatoes", "800 g", "2 cans"),  # parser handles cans
])
def test_pack_sizes(line, name, primary, secondary):
    i = build_ingredient(0, line, 0)
    assert (i.name, i.primary, i.secondary) == (name, primary, secondary)


def oil_card(*steps):
    return build_card(recipe_from_text(
        "Pasta\nIngredients\n2 olive oil plus extra for the dish\n2 eggs\n"
        "Instructions\n" + "\n".join(steps)))


def test_missing_unit_comes_from_the_steps():
    c = oil_card("Heat 2 tbsp olive oil in a pan.", "Add the eggs.")
    oil = find(c, "olive oil")
    assert (oil.primary, oil.secondary) == ("25 g", "2 tbsp")
    assert oil.line == "2 olive oil plus extra for the dish"
    assert find(c, "eggs").primary == "2"


def test_missing_unit_is_not_guessed():
    assert find(oil_card("Heat the olive oil."), "olive oil").primary == "2"
    assert find(oil_card("Heat 12 tbsp olive oil."), "olive oil").primary == "2"
    assert find(oil_card("Heat 2 tbsp olive oil.", "Add 2 tsp olive oil."), "olive oil").primary == "2"


def send_page(html, url="https://example.com/stew"):
    # files= with no filename makes a multipart form, like the bookmark sends
    return TestClient(app).post("/import", files={"url": (None, url), "html": (None, html)})


def test_bookmark_import():
    page = (SAMPLES / "stew.html").read_text(encoding="utf-8")
    r = send_page(page)
    assert r.status_code == 200
    assert "data-from-bookmark" in r.text and "907 g" in r.text
    big = page + "<!--" + "x" * 2_000_000 + "-->"       # real pages can pass 1 MB
    assert send_page(big).status_code == 200


def test_bookmark_import_rejects_bad_input():
    page = (SAMPLES / "stew.html").read_text(encoding="utf-8")
    assert send_page(page, url="javascript:alert(1)").status_code == 422
    assert send_page("").status_code == 422
    assert send_page("<html><body>No recipe here</body></html>").status_code == 422
