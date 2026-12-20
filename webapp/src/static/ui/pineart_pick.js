// Pictures from Pineart for any app's picture field (István, 2026-12-17: Sound first, then Plack). A press on the field
// asks "From this computer" or "From Pineart". A Pineart picture is fetched, put into the field's own file input and sent
// through `change`, so the crop editor and the app's own code run exactly as for a picked file. Sensitive pictures never
// show here, whatever Pineart's own NSFW mode is. In a window the grid opens in place under the field (no window over a
// window); elsewhere the app gives it a window of its own.
(function () {
  "use strict";
  const STEP = 60;
  const t = (text) => (window.t ? window.t(text) : text);
  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
    }
    el.append(...kids.filter((k) => k != null && k !== false));
    return el;
  }
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    svg.setAttribute("class", "icon icon-sm");
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
  }
  const toast = (text) => window.CCUI && window.CCUI.toast(t(text), { variant: "error" });

  // Pineart's pictures, read once a page, newest first.
  let pictures = null;
  function pineart() {
    if (!pictures) {
      pictures = fetch("/pineart/data", { headers: { Accept: "application/json" }, cache: "no-store" }).then((resp) => {
        if (!resp.ok) throw new Error(resp.status);
        return resp.json();
      }).then((raw) => {
        const sensitive = new Set((raw.keywords || []).filter((k) => k.sensitive).map((k) => k.name.toLowerCase()));
        return (raw.items || []).filter((i) => !(i.tags || []).some((tag) => sensitive.has(tag.toLowerCase())))
          .sort((a, b) => String(b.added_at || "").localeCompare(String(a.added_at || "")));
      });
      pictures.catch(() => { pictures = null; });
    }
    return pictures;
  }
  const imageUrl = (i, size) => "/pineart/image/" + encodeURIComponent(i.uid) + "?size=" + size + "&v=" + encodeURIComponent(i.version || "");
  const fold = (text) => String(text || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

  async function take(input, item) {
    const resp = await fetch(imageUrl(item, 1600));
    if (!resp.ok) throw new Error(resp.status);
    const blob = await resp.blob();
    const type = blob.type || "image/jpeg";
    const name = (item.title || "picture").replace(/[\\/:*?"<>|]+/g, " ").trim().slice(0, 80) || "picture";
    const data = new DataTransfer();
    data.items.add(new File([blob], name + "." + (type.split("/")[1] || "jpg").replace("jpeg", "jpg"), { type }));
    input.files = data.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // A search field and a grid that fills in as it scrolls; `done()` runs once a picture is in the input.
  function panel(input, done) {
    const search = h("input", { type: "search", autocomplete: "off", "aria-label": t("Search Pineart") });
    const grid = h("div", { class: "pa-pick-grid", role: "list" });
    const note = h("p", { class: "pa-pick-note" }, t("Loading…"));
    const end = h("div", { class: "pa-pick-end" });
    let all = [], shown = [], drawn = 0, watch = null;
    const chosen = async (item, button) => {
      button.disabled = true;
      try { await take(input, item); done(); } catch (e) { toast("The picture could not be read"); } finally { button.disabled = false; }
    };
    const more = () => {
      shown.slice(drawn, drawn + STEP).forEach((i) => grid.insertBefore(h("button", { type: "button", class: "pa-pick-item", role: "listitem",
        title: i.title || "", "aria-label": i.title || t("Picture"), onclick: (e) => chosen(i, e.currentTarget) },
        h("img", { alt: "", loading: "lazy", decoding: "async", src: imageUrl(i, 480) })), end));
      drawn += STEP;
      if (drawn >= shown.length && watch) watch.disconnect();
    };
    const draw = () => {
      const words = fold(search.value).split(/\s+/).filter(Boolean);
      shown = words.length ? all.filter((i) => { const text = fold([i.title, ...(i.tags || [])].join(" ")); return words.every((w) => text.includes(w)); }) : all;
      grid.replaceChildren(end);
      drawn = 0;
      note.hidden = !!shown.length;
      note.textContent = t(all.length ? "No pictures fit this search" : "No pictures in Pineart yet");
      if (watch) watch.disconnect();
      watch = new IntersectionObserver((entries) => { if (entries[0].isIntersecting) more(); }, { root: grid, rootMargin: "300px" });
      more();
      if (drawn < shown.length) watch.observe(end);
    };
    search.addEventListener("input", draw);
    search.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
    pineart().then((list) => { all = list; draw(); }).catch(() => { note.textContent = t("Pineart could not be opened"); });
    requestAnimationFrame(() => search.focus());
    return h("div", { class: "pa-pick" }, h("span", { class: "search-field" }, icon("search"), search), note, grid);
  }

  // The choice for one file input. `after`: the element in a window to open the pictures under; without it,
  // `ownWindow(panelEl)` shows them and returns its close().
  function choose(input, anchor, { after, ownWindow } = {}) {
    const fromPineart = () => {
      if (after) {
        const open = after.nextElementSibling;
        if (open && open.classList.contains("pa-pick-inline")) { open.remove(); return; }
        const wrap = h("div", { class: "pa-pick-inline" });
        wrap.append(panel(input, () => wrap.remove()));
        after.after(wrap);
      } else {
        let close = () => {};
        close = ownWindow(panel(input, () => close()));
      }
    };
    window.CCUI.menu.open({ anchor, ariaLabel: t("Picture"), entries: [
      { label: t("From this computer"), icon: "upload", onSelect: () => { input.dataset.paDirect = "1"; input.click(); } },
      { label: t("From Pineart"), icon: "image", onSelect: fromPineart },
    ] });
  }
  // True once for a click that "From this computer" started, so a page's own click catcher lets it through.
  const direct = (input) => { if (!input.dataset.paDirect) return false; delete input.dataset.paDirect; return true; };

  window.CCPineartPick = { choose, direct };
})();
