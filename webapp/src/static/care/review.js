// Library care's Review, one proposal at a time, for Plack and Sound alike (István 2026-12-21: "make it easier to review").
// A window shows one proposal big: what it changes, what is there now beside what would be written, and why it is not sure.
// Apply (Enter or A) and Skip (S) move on to the next by themselves; ← and → step without deciding. One toast with Undo per
// decision stays the app's own (`apply` may return a function that undoes it).
//
//   cdCareReview.open({ title, items, start, onDone })
//     items: [{ key, title, sub, why, rows: [{ label, now, found, name, on }], picture: {now, found}, body: () => Node,
//              applyLabel, apply: async (ticked names) => void, skip: async () => void }]
//   rows with a `name` get a tick (on unless on === false) and only the ticked are passed to apply.
//   A row with `edit` (true, or the name to pass it under) shows what would be written in a field the owner can type over
//   (István 2026-12-22: "good manual intervention"); apply gets the typed values as its second argument, by name.
//   `more`: [{ label, icon, onSelect }] in a ⋯ beside the title; `onSelect` may return true to take the item off the list.
(function () {
  "use strict";
  const { h, icon } = cd;
  const t = (s, v) => (window.t ? window.t(s, v) : String(s).replace(/%\((\w+)\)s/g, (_, k) => (v || {})[k]));
  const text = (v) => (Array.isArray(v) ? v.join(", ") : v == null ? "" : String(v));

  function cell(value, cls) {
    if (value instanceof Node) return h("div", { class: "cr-cell " + cls }, value);
    const words = text(value);
    return h("div", { class: "cr-cell " + cls + (words ? "" : " cr-none") }, words || t("Nothing"));
  }

  function open({ title, items, start = 0, onDone }) {
    const list = items.slice();
    let at = Math.min(start, list.length - 1), busy = false, decided = 0;
    const count = h("span", { class: "cr-count" });
    const stage = h("div", { class: "cr-stage", "aria-live": "polite" });
    const back = h("button", { type: "button", class: "icon-btn", title: t("Previous"), "aria-label": t("Previous"), onclick: () => step(-1) }, icon("chevron-left"));
    const forward = h("button", { type: "button", class: "icon-btn", title: t("Next"), "aria-label": t("Next"), onclick: () => step(1) }, icon("chevron-right"));
    const skipBtn = h("button", { type: "button", class: "btn ghost", title: t("Skip (S)"), onclick: () => decide("skip") }, t("Skip"));
    const applyBtn = h("button", { type: "button", class: "btn primary", title: t("Apply (Enter)"), onclick: () => decide("apply") }, icon("check"), h("span", {}, t("Apply")));
    const w = cd.window({ title, className: "cr-window", wide: true, body: [stage],
      footer: [h("span", { class: "cr-nav" }, back, count, forward), h("span", { class: "spacer" }), skipBtn, applyBtn],
      onClose: () => { document.removeEventListener("keydown", keys, true); if (onDone) onDone(decided); } });
    let ticks = new Map(), typed = new Map();

    function paint() {
      if (!list.length) { w.close(true); return; }
      const p = list[at];
      count.textContent = t("%(a)s of %(b)s", { a: at + 1, b: list.length });
      count.parentNode.hidden = list.length < 2;
      back.disabled = at === 0;
      forward.disabled = at === list.length - 1;
      applyBtn.querySelector("span").textContent = p.applyLabel || t("Apply");
      applyBtn.hidden = !p.apply;
      ticks = new Map();
      typed = new Map();
      const rows = (p.rows || []).map((r) => {
        const key = r.edit === true ? r.name : r.edit;
        if (key && r.found !== undefined && !(r.found instanceof Node)) {
          const was = text(r.found), long = was.length > 120 || r.long;
          const field = h(long ? "textarea" : "input", { class: "cr-edit", "aria-label": r.label, ...(long ? { rows: 4 } : { type: "text" }) });
          field.value = was;
          typed.set(key, { field, was, list: Array.isArray(r.found) });
          const box = r.name ? h("input", { type: "checkbox", class: "row-select", checked: r.on !== false, "aria-label": r.label }) : null;
          if (box) { ticks.set(r.name, box); field.addEventListener("input", () => { box.checked = true; }); }
          return h("label", { class: "cr-row" }, h("span", { class: "cr-tick" }, box), h("span", { class: "cr-label" }, r.label), cell(r.now, "cr-now"), icon("arrow-right"), h("div", { class: "cr-cell cr-found" }, field));
        }
        const box = r.name ? h("input", { type: "checkbox", class: "row-select", checked: r.on !== false, "aria-label": r.label }) : null;
        if (box) ticks.set(r.name, box);
        return h("label", { class: "cr-row" }, h("span", { class: "cr-tick" }, box), h("span", { class: "cr-label" }, r.label), cell(r.now, "cr-now"), icon("arrow-right"), cell(r.found, "cr-found"));
      });
      const pics = p.picture ? h("div", { class: "cr-pics" },
        h("figure", {}, p.picture.now ? h("img", { src: p.picture.now, alt: "" }) : h("div", { class: "cr-pic-none" }, icon("image-off")), h("figcaption", {}, t("Now"))),
        icon("arrow-right"),
        h("figure", {}, p.picture.found ? h("img", { src: p.picture.found, alt: "" }) : h("div", { class: "cr-pic-none" }, icon("image-off")), h("figcaption", {}, t("Found")))) : null;
      stage.replaceChildren(...[
        h("div", { class: "cr-head" }, h("div", { class: "cr-head-text" }, h("strong", { class: "cr-title" }, p.title), p.sub ? h("span", { class: "cr-sub" }, p.sub) : null),
          p.more && p.more.length ? (() => {
            const b = h("button", { type: "button", class: "icon-btn", title: t("More"), "aria-label": t("More"), onclick: () => cd.menu(b, p.more.map((m) => ({ label: m.label, icon: m.icon,
              onSelect: async () => { try { if (await m.onSelect()) { decided += 1; list.splice(at, 1); if (at >= list.length) at = list.length - 1; paint(); } } catch (e) { cd.toast(t("That did not work. Please try again."), { variant: "error" }); } } }))) }, icon("more-horizontal"));
            return b;
          })() : null),
        p.why ? h("p", { class: "cr-why" }, p.why) : null,
        pics,
        rows.length ? h("div", { class: "cr-rows" }, ...rows) : null,
        p.body ? p.body(() => w.close(true)) : null].filter(Boolean));
    }
    function step(by) {
      const next = at + by;
      if (next < 0 || next >= list.length) return;
      at = next;
      paint();
    }
    async function decide(how) {
      const p = list[at];
      if (busy || !p || (how === "apply" && !p.apply)) return;
      busy = true;
      skipBtn.disabled = applyBtn.disabled = true;
      try {
        if (how === "apply") {
          const values = {};
          for (const [name, { field, was, list: many }] of typed) {
            const now = field.value.trim();
            if (now !== was) values[name] = many ? now.split(",").map((x) => x.trim()).filter(Boolean) : now;
          }
          await p.apply([...ticks].filter(([, b]) => b.checked).map(([n]) => n), values);
        }
        else if (p.skip) await p.skip();
        decided += 1;
        list.splice(at, 1);
        if (at >= list.length) at = list.length - 1;
        paint();
      } catch (e) {
        cd.toast(e && e.message ? e.message : t("That did not work. Please try again."), { variant: "error" });
      } finally {
        busy = false;
        skipBtn.disabled = applyBtn.disabled = false;
      }
    }
    function keys(e) {
      if (!document.body.contains(w.el) || e.target.closest("input[type=text], textarea, [contenteditable]")) return;
      if (e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.key === "Enter" && e.target.closest("button, a")) return; // a focused button does its own
      if (e.key === "Enter" || e.key === "a" || e.key === "A") { e.preventDefault(); e.stopPropagation(); decide("apply"); }
      else if (e.key === "s" || e.key === "S") { e.preventDefault(); decide("skip"); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
      else if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
    }
    document.addEventListener("keydown", keys, true);
    paint();
    return w;
  }

  window.cdCareReview = { open };
})();
