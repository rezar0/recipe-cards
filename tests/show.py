import sys
from app.pipeline import build_card, recipe_from_html, recipe_from_text
path = sys.argv[1]
src = open(path, encoding="utf-8").read()
raw = recipe_from_html(src, "https://example.com/r") if path.endswith(".html") else recipe_from_text(src)
c = build_card(raw)
print("#", c["title"], "|", c["yields"], "|", c["total_time"])
for s in c["sections"]:
    print("SECTION:", s["title"])
    for g in s["groups"]:
        print("  ==", g["label"], "|", g["caption"], "| color", g["color"])
        for i in g["items"]:
            print("      ", f"{i.primary:>14}", "|", i.name, "|", i.prep or "", i.comment or "", "|", i.secondary or "")
for n, segs in enumerate(c["steps"], 1):
    out = ""
    for sg in segs:
        out += sg["text"]
        for ch in sg.get("chips", []):
            out += f"[{ch['amt']}]"
        if "ref_list" in sg:
            out += f"[{sg['ref_list']}]"
    print(n, out)
print(c["notes"])
