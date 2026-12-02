import re
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .pipeline import RecipeError, card_from_html, card_from_text, card_from_url

BASE = Path(__file__).parent
MAX_PAGE_BYTES = 8 * 1024 * 1024  # recipe pages often pass the 1 MB form default
app = FastAPI(title="Recipe Cards")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


def fmt_minutes(m):
    if not m:
        return None
    m = int(m)
    h, mm = divmod(m, 60)
    if h and mm:
        return f"{h} hr {mm} min"
    return f"{h} hr" if h else f"{mm} min"


def keep_units(text):
    """Keep "3 sticks" and "10–12" on one line, so long amounts wrap in sensible places."""
    text = re.sub(r"(?<!–\d\d)(?<=[\d½⅓⅔¼¾⅛⅜⅝⅞≈]) (?=[\w(])", "\u00a0", text or "")
    return text.replace("–", "–\u2060")  # word joiner: no break after the dash


templates.env.filters["minutes"] = fmt_minutes
templates.env.filters["keep_units"] = keep_units


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, "index.html", {"error": None, "url": "", "text": ""})


@app.get("/card", response_class=HTMLResponse)
def card_get(request: Request, url: str = ""):
    if not url.strip():
        return RedirectResponse("/")
    try:
        card = card_from_url(url)
    except RecipeError as e:
        return templates.TemplateResponse(
            request, "index.html", {"error": str(e), "url": url, "text": "", "tab": "url"},
            status_code=422,
        )
    return templates.TemplateResponse(request, "card.html", {"c": card})


@app.post("/card", response_class=HTMLResponse)
def card_post(request: Request, text: str = Form("")):
    try:
        card = card_from_text(text)
    except RecipeError as e:
        return templates.TemplateResponse(
            request, "index.html", {"error": str(e), "url": "", "text": text, "tab": "paste"},
            status_code=422,
        )
    return templates.TemplateResponse(request, "card.html", {"c": card})


@app.post("/import", response_class=HTMLResponse)
async def import_page(request: Request):
    """The "Make card" bookmark posts the page the browser already has open."""
    form = await request.form(max_part_size=MAX_PAGE_BYTES)
    url, html = str(form.get("url", "")), str(form.get("html", ""))
    try:
        card = await run_in_threadpool(card_from_html, html, url)
    except RecipeError as e:
        return templates.TemplateResponse(
            request, "index.html", {"error": str(e), "url": "", "text": "", "tab": "paste"},
            status_code=422,
        )
    return templates.TemplateResponse(request, "card.html", {"c": card, "from_bookmark": True})


@app.get("/health")
def health():
    return {"ok": True}
