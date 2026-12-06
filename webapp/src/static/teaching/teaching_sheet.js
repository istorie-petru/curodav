// A worksheet written as blocks (teaching_sheet.py, _teaching_sheet_blocks.html).
// - Clicking a card makes it the active one: it shows its inputs, the others show how they read.
// - Typing saves a moment after the last key (the card stays as it is, so the caret never jumps); a button that changes the shape of a
//   block (type, a ticked answer, an option added or removed, the answer space, a colour) saves at once and draws the card again.
// - Adding, moving, duplicating and deleting draw the column of blocks again and keep the right card active.
(function () {
  const page = document.querySelector(".sheet-page[data-sheet]");
  if (!page) return;
  const base = "/teaching/sheets/" + encodeURIComponent(page.getAttribute("data-sheet"));
  const HEADERS = { "Content-Type": "application/json", "X-Requested-With": "fetch" };
  const timers = new Map();

  function toast(message) { if (window.ccToast) window.ccToast({ message, variant: "error" }); }

  async function post(url, body) {
    const resp = await fetch(url, { method: "POST", headers: HEADERS, body: JSON.stringify(body || {}), keepalive: true });
    let data = {};
    try { data = await resp.json(); } catch (e) { data = {}; }
    if (!resp.ok) {
      const detail = data.detail && typeof data.detail === "object" ? data.detail.error : data.detail;
      toast(data.error || detail || "Could not save");
      return null;
    }
    return data;
  }

  function fresh(html, selector) {
    const doc = new DOMParser().parseFromString(html, "text/html");
    return doc.querySelector(selector);
  }

  function grow(area) {
    if (!(area instanceof HTMLTextAreaElement)) return;
    area.style.height = "auto";
    area.style.height = area.scrollHeight + 2 + "px";
  }
  function growAll(root) { root.querySelectorAll("textarea.sheet-input").forEach(grow); }

  function activate(card, focus) {
    if (!card) return;
    page.querySelectorAll(".sheet-card.is-active").forEach((c) => { if (c !== card) c.classList.remove("is-active"); });
    card.classList.add("is-active");
    growAll(card);
    if (focus) {
      const first = card.querySelector("[data-field], [data-opt-text]");
      if (first) { first.focus(); if (first.setSelectionRange && first.value) first.setSelectionRange(first.value.length, first.value.length); }
    }
  }

  function cardOf(el) { return el.closest(".sheet-card[data-block]"); }

  async function flush() {
    const pending = [...timers.values()];
    timers.clear();
    for (const p of pending) { clearTimeout(p.timer); await p.run(); }
  }

  function later(key, run) {
    const old = timers.get(key);
    if (old) clearTimeout(old.timer);
    const entry = { run, timer: setTimeout(() => { timers.delete(key); run(); }, 450) };
    timers.set(key, entry);
  }

  async function change(card, field, value, redraw) {
    const data = await post(base + "/blocks/" + card.getAttribute("data-block"), { field, value });
    if (!data) return;
    if (redraw) {
      const next = fresh(data.card, ".sheet-card");
      if (next) { card.replaceWith(next); activate(next, false); return next; }
    } else {
      const reading = card.querySelector("[data-reading]");
      const view = fresh("<div>" + data.view + "</div>", "div");
      if (reading && view) reading.innerHTML = view.innerHTML;
    }
    return card;
  }

  function options(card) {
    return [...card.querySelectorAll("[data-option]")].map((row) => ({
      text: row.querySelector("[data-opt-text]").value,
      correct: row.querySelector("[data-opt-correct]").checked,
    }));
  }

  async function redrawBlocks(html, activeId, focus) {
    const next = fresh(html, "#sheet-blocks");
    const here = document.getElementById("sheet-blocks");
    if (!next || !here) return;
    here.replaceWith(next);
    const card = activeId && next.querySelector('.sheet-card[data-block="' + activeId + '"]');
    if (card) { activate(card, focus); card.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
  }

  // Typing in a block, an option or the worksheet's own fields.
  page.addEventListener("input", (e) => {
    const el = e.target;
    grow(el);
    const sheetField = el.getAttribute && el.getAttribute("data-sheet-field");
    if (sheetField) {
      later("sheet:" + sheetField, async () => {
        const ok = await post(base + "/set", { field: sheetField, value: el.value });
        if (ok && sheetField === "title") document.title = el.value;
      });
      return;
    }
    const card = cardOf(el);
    if (!card) return;
    if (el.hasAttribute("data-opt-text")) {
      later(card.getAttribute("data-block") + ":options", () => change(card, "options", options(card), false));
    } else if (el.hasAttribute("data-field")) {
      const field = el.getAttribute("data-field");
      later(card.getAttribute("data-block") + ":" + field, () => change(card, field, el.value, false));
    }
  });

  page.addEventListener("change", async (e) => {
    const el = e.target;
    if (!el.hasAttribute || !el.hasAttribute("data-opt-correct")) return;
    const card = cardOf(el);
    await flush();
    await change(card, "options", options(card), true);
  });

  page.addEventListener("keydown", async (e) => {
    const el = e.target;
    if (e.key !== "Enter" || !el.hasAttribute || !el.hasAttribute("data-opt-text")) return;
    e.preventDefault();
    const card = cardOf(el);
    const list = options(card);
    const at = [...card.querySelectorAll("[data-opt-text]")].indexOf(el);
    list.splice(at + 1, 0, { text: "", correct: false });
    await flush();
    const next = await change(card, "options", list, true);
    const inputs = next ? next.querySelectorAll("[data-opt-text]") : [];
    if (inputs[at + 1]) inputs[at + 1].focus();
  });

  page.addEventListener("click", async (e) => {
    const el = e.target.closest("button, .sheet-card");
    if (!el) return;
    const card = cardOf(el);

    if (el.matches("[data-wrap]")) {
      const area = card && card.querySelector("textarea[data-field]");
      if (!area) return;
      const mark = el.getAttribute("data-wrap");
      const [a, b] = [area.selectionStart, area.selectionEnd];
      const picked = area.value.slice(a, b) || "text";
      area.setRangeText(mark + picked + mark, a, b, "select");
      area.focus();
      area.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    if (el.matches("[data-set]")) {
      await flush();
      const value = el.getAttribute("data-value");
      await change(card, el.getAttribute("data-set"), /^-?\d+$/.test(value) && el.getAttribute("data-set") !== "answer" ? Number(value) : value, true);
      return;
    }
    if (el.matches("[data-opt-add]")) {
      await flush();
      const next = await change(card, "options", options(card).concat([{ text: "", correct: false }]), true);
      const inputs = next ? next.querySelectorAll("[data-opt-text]") : [];
      if (inputs.length) inputs[inputs.length - 1].focus();
      return;
    }
    if (el.matches("[data-opt-remove]")) {
      el.closest("[data-option]").remove();
      await flush();
      await change(card, "options", options(card), true);
      return;
    }
    if (el.matches("[data-ask-delete]")) {
      el.hidden = true;
      el.parentElement.querySelector(".sheet-delete-ask").hidden = false;
      return;
    }
    if (el.matches("[data-ask-cancel]")) {
      const box = el.closest(".sheet-delete");
      box.querySelector(".sheet-delete-ask").hidden = true;
      box.querySelector("[data-ask-delete]").hidden = false;
      return;
    }
    if (el.matches("[data-add]")) {
      await flush();
      const bar = el.closest(".sheet-add");
      const data = await post(base + "/blocks", { kind: el.getAttribute("data-add"), type: el.getAttribute("data-type") || "", after: bar.getAttribute("data-after") || "" });
      if (data) await redrawBlocks(data.html, data.id, true);
      return;
    }
    if (el.matches("[data-act]")) {
      await flush();
      const act = el.getAttribute("data-act");
      const step = el.getAttribute("data-step") || "1";
      const data = await post(base + "/blocks/" + card.getAttribute("data-block") + "/" + act + "?step=" + step, {});
      if (data) await redrawBlocks(data.html, data.id, false);
      return;
    }
    if (el.matches(".sheet-card[data-block]") && !el.classList.contains("is-active")) activate(el, true);
  });

  window.addEventListener("beforeunload", () => { timers.forEach((p) => { clearTimeout(p.timer); p.run(); }); });

  const wanted = new URLSearchParams(location.search).get("block");
  const start = wanted && page.querySelector('.sheet-card[data-block="' + wanted + '"]');
  if (start) { activate(start, false); start.scrollIntoView({ block: "center" }); }
  else growAll(page);
})();
