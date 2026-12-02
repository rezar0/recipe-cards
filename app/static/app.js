// Tabs on the home page
document.querySelectorAll("[data-tab]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const name = btn.dataset.tab;
    document.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
    document.querySelectorAll("[data-panel]").forEach((p) => p.classList.toggle("hidden", p.dataset.panel !== name));
  });
});

// Tap to check off ingredients and steps
document.querySelectorAll("[data-check]").forEach((el) => {
  const toggle = () => {
    const done = el.classList.toggle("done");
    el.setAttribute("aria-checked", String(done));
  };
  el.addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    toggle();
  });
  el.addEventListener("keydown", (e) => {
    if (e.key === " " || e.key === "Enter") { e.preventDefault(); toggle(); }
  });
});

// Keep the screen awake while cooking
const wakeBtn = document.querySelector("[data-wake]");
if (wakeBtn && "wakeLock" in navigator) {
  wakeBtn.hidden = false;
  let lock = null;
  const set = (on) => wakeBtn.setAttribute("aria-pressed", String(on));
  wakeBtn.addEventListener("click", async () => {
    try {
      if (lock) { await lock.release(); lock = null; set(false); return; }
      lock = await navigator.wakeLock.request("screen");
      set(true);
      lock.addEventListener("release", () => { lock = null; set(false); });
    } catch (err) { set(false); }
  });
}

// "Make card" bookmark. This function runs on the recipe site, not here: it posts the
// page you already have open to /import, so the server never has to fetch it.
function sendPage(target) {
  const page = document.documentElement.cloneNode(true);
  page.querySelectorAll("script:not([type='application/ld+json']), style, svg, iframe, input, textarea")
    .forEach((el) => el.remove());
  const form = document.createElement("form");
  form.action = target;
  form.method = "post";
  form.enctype = "multipart/form-data";
  form.acceptCharset = "utf-8";
  form.target = "_self"; // new tabs get blocked or stay blank on some sites
  form.style.display = "none";
  const fields = { url: location.href, html: page.outerHTML };
  for (const name in fields) {
    const field = document.createElement("textarea");
    field.name = name;
    field.value = fields[name];
    form.appendChild(field);
  }
  document.body.appendChild(form);
  form.submit();
  form.remove();
}
const bookmark = document.querySelector("[data-bookmark]");
if (bookmark) {
  const target = JSON.stringify(location.origin + "/import");
  bookmark.href = "javascript:" + encodeURIComponent("(" + sendPage + ")(" + target + ")");
  bookmark.addEventListener("click", (e) => e.preventDefault()); // it's for dragging
  const copy = document.querySelector("[data-copy-bookmark]");
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(bookmark.href);
      copy.textContent = "Copied";
    } catch { copy.textContent = "Couldn't copy"; }
  });
}

// Remember recently opened link recipes (this browser only)
const KEY = "recipe-cards-recent";
function readRecent() {
  try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; }
}
const card = document.querySelector("[data-card]");
if (card && card.dataset.url) {
  try {
    const list = readRecent().filter((r) => r.url !== card.dataset.url);
    list.unshift({ title: card.dataset.title, url: card.dataset.url, bookmark: "fromBookmark" in card.dataset });
    localStorage.setItem(KEY, JSON.stringify(list.slice(0, 12)));
  } catch {}
}
const recent = document.querySelector("[data-recent]");
if (recent) {
  const list = readRecent();
  if (list.length) {
    recent.hidden = false;
    const ul = recent.querySelector("ul");
    list.forEach((r) => {
      const li = document.createElement("li");
      const a = document.createElement("a");
      // the server can't fetch bookmarked ones, so go back to the recipe page itself
      a.href = r.bookmark ? r.url : "/card?url=" + encodeURIComponent(r.url);
      a.textContent = r.title;
      const host = document.createElement("span");
      try { host.textContent = new URL(r.url).hostname.replace(/^www\./, ""); } catch {}
      a.appendChild(host);
      li.appendChild(a);
      ul.appendChild(li);
    });
  }
}
