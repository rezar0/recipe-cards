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

// Remember recently opened link recipes (this browser only)
const KEY = "recipe-cards-recent";
function readRecent() {
  try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; }
}
const card = document.querySelector("[data-card]");
if (card && card.dataset.url) {
  try {
    const list = readRecent().filter((r) => r.url !== card.dataset.url);
    list.unshift({ title: card.dataset.title, url: card.dataset.url });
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
      a.href = "/card?url=" + encodeURIComponent(r.url);
      a.textContent = r.title;
      const host = document.createElement("span");
      try { host.textContent = new URL(r.url).hostname.replace(/^www\./, ""); } catch {}
      a.appendChild(host);
      li.appendChild(a);
      ul.appendChild(li);
    });
  }
}
