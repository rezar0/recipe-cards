"""Run with:  python -m pytest -q"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.labels import bucket, is_baking
from app.main import app, keep_units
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


@pytest.mark.parametrize("name, baking, group", [
    ("beef chuck", False, "Main"),
    ("beef broth", False, "Sauce & liquids"),
    ("yellow onion", False, "Main"),
    ("red peppers", False, "Main"),
    ("turmeric powder", False, "Seasoning"),
    ("black pepper", False, "Seasoning"),
    ("pepper", False, "Seasoning"),
    ("egg noodles", False, "Main"),
    ("coconut oil", True, "Wet"),
    ("peanut butter", True, "Wet"),
    ("cream of tartar", True, "Dry"),
    ("almond flour", True, "Dry"),
    ("milk chocolate chips", True, "Add-ins"),
    ("blueberries", True, "Add-ins"),
])
def test_ingredient_groups(name, baking, group):
    assert bucket(name, "other", name, baking) == group


def test_brownies_count_as_baking():
    assert is_baking(["dark chocolate", "butter", "plain flour", "cocoa powder", "eggs", "caster sugar"], [])
    assert not is_baking(["onion", "butter", "flour", "sugar", "chopped tomatoes"], [])
    assert not is_baking(["chicken thighs", "flour", "baking powder"], [])


def test_mashed_banana_is_wet():
    assert bucket("bananas", "produce", "3 bananas, mashed", True) == "Wet"
    assert bucket("bananas", "produce", "2 bananas, sliced", True) == "Add-ins"


def test_sample_groups():
    assert labels(card("cookies.txt")) == ["Dry", "Wet", "Add-ins", "To finish"]
    assert labels(card("stew.html")) == ["Main", "Seasoning", "Sauce & liquids", "To finish"]
    assert labels(card("cake.txt")) == ["Dry", "Wet", None]          # the frosting is short, so it stays whole


def test_dry_ingredients_reference_leaves_out_creamed_sugar():
    c = card("cookies.txt")
    ref = next(sg for sg in c["steps"][3] if sg.get("group_ref") == "dry")
    assert ref["ref_list"] == "all-purpose flour, baking soda, kosher salt"


def test_short_lists_are_not_split():
    c = build_card(recipe_from_text(
        "Dressing\nIngredients\n3 tbsp olive oil\n1 tbsp vinegar\n1 tsp salt\nInstructions\nWhisk everything."))
    assert labels(c) == [None]


def test_remaining_ingredients_go_in_that_step():
    c = build_card(recipe_from_text(
        "Sauce\nIngredients\n1 tbsp olive oil\n1 onion\n800 g crushed tomatoes\n2 tbsp tomato paste\n1 tsp salt\n"
        "Instructions\nHeat the oil and cook the onion.\nAdd the remaining ingredients. Simmer for 1 hour.\n"
        "Taste and add more salt if needed."))
    assert find(c, "salt").first_use[0] == 1
    ref = next(sg for sg in c["steps"][1] if "group_ref" in sg)
    assert "crushed tomatoes 800 g" in ref["ref_list"] and "salt 6 g" in ref["ref_list"]
    assert "[" not in step_text(c, 3)


def test_stock_cubes_are_not_the_meat():
    c = build_card(recipe_from_text(
        "Mince\nIngredients\n500 g beef mince\n2 beef bouillon cubes (, crumbled)\n1 garlic clove (, minced)\n"
        "Instructions\nBrown the beef with the garlic.\nCrumble in the bouillon cubes."))
    assert "beef[500 g]" in step_text(c, 1) and "[2]" not in step_text(c, 1)
    assert "(," not in "".join(f"{i.prep} {i.comment}" for i in c["ing"].values())


@pytest.mark.parametrize("line, primary, secondary, comment", [
    ("3 (medium/large) very ripe bananas, mashed (1 1/2 cups)", "3", "1½ cups, ≈ 354 g", "medium/large"),
    ("2 large eggs", "2 large", "≈ 100 g", None),
    ("2 to 3 medium carrots (about 1 cup), chopped", "128 g", "2–3 medium (1 cup)", None),
    ("1 (2-inch) piece fresh ginger", "1 piece", None, "2 inch"),
    ("3 heaping tablespoons sour cream", "3 heaping tbsp", None, None),
    ("2 (15-ounce) cans black beans", "850 g", "2 cans (15 oz)", None),
])
def test_amount_column_stays_short(line, primary, secondary, comment):
    i = build_ingredient(0, line, 0)
    assert (i.primary, i.secondary, i.comment) == (primary, secondary, comment)


def test_numbers_stay_with_their_units():
    assert keep_units("1½ cups (3 sticks)") == "1½\u00a0cups (3\u00a0sticks)"
    assert keep_units("2 tbsp + 1 tsp") == "2\u00a0tbsp + 1\u00a0tsp"
    assert keep_units("10–12 large cloves") == "10–\u206012 large cloves"
    assert keep_units(None) == ""
