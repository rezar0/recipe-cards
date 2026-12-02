# Recipe Cards

Paste a recipe link or recipe text. Get back a clean card that:

- shows **weights in grams** where weight makes sense (flour, sugar, butter, liquids...), with the original cup/spoon amount in grey beside it
- puts the **amount next to every ingredient inside the steps** ("Whisk the flour **(270 g)**, baking soda **(6 g)**...")
- **sorts ingredients into a few groups**, each labeled on a strip of masking tape: *Dry*, *Wet*, *Add-ins* for baking, *Main*, *Seasoning*, *Sauce & liquids* for cooking, and *To finish* for toppings and sides. Short lists aren't split up. Each group has its own marker color, and ingredients in the steps use the same color.

No AI or outside APIs. Recipe pages are read from the structured recipe data most sites embed for Google ([recipe-scrapers](https://github.com/hhursev/recipe-scrapers)). Ingredient lines are parsed by a small local model ([ingredient-parser-nlp](https://github.com/strangetom/ingredient-parser)).

## Run it on your computer (Windows)

Needs Python 3.11+.

```powershell
cd C:\dev\recipes
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m nltk.downloader averaged_perceptron_tagger_eng
uvicorn app.main:app --reload
```

Open http://localhost:8000.

Run the tests with `pip install pytest` then `python -m pytest -q`.

## Deploy to Railway

The `Dockerfile` and `railway.json` are already set up.

1. Push this folder to a GitHub repo.
2. In Railway: **New Project → Deploy from GitHub repo** → pick the repo. It builds from the Dockerfile.
3. In the service's **Settings → Networking**, click **Generate Domain**.

Or with the Railway CLI from this folder: `railway init` then `railway up`.

## The "Make card" bookmark

Many recipe sites block the server from opening their links. The home page has a **Make card** button you drag to your bookmarks bar. Open a recipe, click the bookmark, and your browser sends the page it already has to `/import`, which shows the card in the same tab. Back returns to the recipe page. The page isn't stored.

The bookmark points at the address you dragged it from, so drag it from the live site, not localhost.

## Changing ingredient weights

Everything lives in `app/data/weights.json`:

```json
{"match": ["brown sugar", "light brown sugar"], "g_per_cup": 213, "kind": "sugar"}
```

- `match`: names to recognize. The longest matching phrase wins, so "brown sugar" beats "sugar".
- `g_per_cup`: grams in one US cup. Spoons and ml are worked out from this.
- `each`: grams per counted item, e.g. `{"": 50}` for an egg or `{"clove": 5}` for garlic. These show as "≈" estimates.
- `kind`: a fallback for grouping (`dry`, `wet`, `fat`, `egg`, `sugar`) when the word lists in `app/labels.py` don't recognise the name.
- `prefer_volume: true` keeps spoons as the main measure (used for vanilla, fish sauce...).

Anything under 5 g also stays in spoons, with grams shown in grey.

## How it decides things

| Problem | What it does |
|---|---|
| Site gives grams already ("1½ cups (190 g)") | Uses the site's grams |
| "1 cup (2 sticks) butter" | 227 g, original shown as "1 cup (2 sticks)" |
| "2 (14.5 oz) cans tomatoes" | 822 g |
| "Heat half the oil..." / "the remaining oil" | Chip shows half the weight / "the rest" |
| Same ingredient twice (butter in cake *and* frosting) | Picks the one from the section the step is about ("For the frosting, beat the butter...") |
| "Stir in the dry ingredients" | Chip lists what's in the dry group |
| "the butter mixture" | Not annotated (it's a mixture, not the ingredient) |
| "Add the remaining ingredients" | Everything not used yet goes in that step, with amounts listed |
| Ingredient never mentioned in the steps | Stays in its usual group, listed last |

## Known limits

- Many big sites block automated requests. For those, use the **Make card** bookmark (see above) or **Paste**.
- Pasted text works best with lines saying **Ingredients** and **Instructions**. Lines like **For the sauce:** become sections.
- Weights for chopped vegetables and whole items are estimates.
- Kosher salt assumes Diamond Crystal (Morton is ~1.7× heavier per spoon). The card notes this when it applies.

## Project layout

```
app/
  main.py            web routes
  pipeline.py        scrape -> parse -> convert -> match steps -> group
  weights.py         weight lookup
  labels.py          sorts ingredients into groups
  data/weights.json  the weight table (edit me)
  templates/         page HTML
  static/            CSS + JS (check-off, keep-screen-on, recent recipes) and fonts
tests/               sample recipes + tests
```
