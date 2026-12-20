// Curodav's view rows (templates/_view_rows.html, static/view_inline.js) for pages drawn in the browser: Plack's item,
// Sound's song, Captures' photo and Pineart's picture show and edit their details with the same rows Curodav's own
// windows and right panel use (István 2026-12-17). A label on the left, the value on the right; clicking the value
// swaps in Curodav's own part for it and the change is saved at once:
//   while it saves the row says so quietly, then a small tick says Saved; a refused save puts the old value back and a
//   toast says why. Only the row repaints; the page updates the one card or row it shows for the item (no reload).
//
//   const rows = CCUI.inspector();                    // rows.el goes into the panel
//   rows.add({key, icon, label, value, show(value) -> text|node, empty, edit, choices, max, save(value) -> saved value})
//     quiet: no save sign (a choice the page keeps until it sends it)
//     edit: "text" | "long" | "number" | "date" | "choice" (one of `choices`) | "choices" (up to `max`) | a function(row)
//   rows.addDetail([{key, label, icon, add() -> row options}])  // "Add a detail": only filled rows show (calm rule)
//   rows.set(key, value)                              // repaint a row from outside
(function () {
  "use strict";
  const CCUI = (window.CCUI = window.CCUI || {});
  const t = (text, vars) => (window.t ? window.t(text, vars) : text);
  const h = (...a) => CCUI.h(...a);
  const icon = (name) => CCUI.icon(name);

  function fail(error) {
    const message = (error && error.message) || t("Could not save that change");
    if (CCUI.toast) CCUI.toast(message, { variant: "error" });
  }

  CCUI.inspector = function inspector() {
    const el = h("div", { class: "vi-rows" });
    const rows = new Map();
    let addLine = null;

    function shown(o, value) {
      const empty = Array.isArray(value) ? !value.length : value == null || String(value).trim() === "";
      if (empty) return h("span", { class: "vi-empty" }, o.empty || "");
      const made = o.show ? o.show(value) : String(value);
      return made && made.nodeType ? made : h("span", { class: "vi-text" }, made == null ? "" : String(made));
    }

    function add(o) {
      const editable = !!(o.edit && o.save);
      const display = h("span", { class: "vi-display" });
      const v = h("div", { class: "vi-v" + (editable ? " vi-editable" : ""), tabindex: editable ? "0" : null, role: editable ? "button" : null,
        "aria-label": editable ? t("Edit %(a)s", { a: String(o.label).toLowerCase() }) : null }, display);
      const row = h("div", { class: "vi-row", "data-key": o.key || null }, h("span", { class: "vi-k" }, o.icon ? icon(o.icon) : null, o.label), v);
      const state = { o, row, v, display, value: o.value };
      const paint = () => display.replaceChildren(shown(o, state.value));
      paint();

      async function commit(value) {
        const sign = o.quiet ? { done() {}, failed() {} } : CCUI.savingSign(v); // `quiet`: a choice kept on the page, nothing sent
        try {
          const saved = await o.save(value);
          state.value = saved === undefined ? value : saved;
          paint();
          sign.done();
          return true;
        } catch (error) {
          sign.failed();
          paint();
          fail(error);
          return false;
        }
      }
      state.commit = commit;

      function close() {
        const box = v.querySelector(":scope > .vi-edit");
        if (box) box.remove();
        display.hidden = false;
        v.classList.remove("is-editing");
      }

      function start() {
        if (!editable || v.classList.contains("is-editing") || v.classList.contains("is-saving")) return;
        if (typeof o.edit === "function") { o.edit(state); return; }
        if (o.edit === "choice" || o.edit === "choices") { menu(); return; }
        v.classList.add("is-editing");
        display.hidden = true;
        const box = h("div", { class: "vi-edit" });
        v.insertBefore(box, display);
        if (o.edit === "date") {
          const field = CCUI.dateField({ label: o.label, value: state.value || "", onChange: (value) => { close(); if (value !== (state.value || "")) commit(value || null); } });
          box.append(field.el);
          field.focus();
          requestAnimationFrame(() => field.open());
          // Closes when the pointer or the focus goes elsewhere (the day picker counts as inside).
          const away = (e) => {
            if (e.target.closest && (e.target.closest(".dtf-panel, .dtf-popover") || v.contains(e.target))) return;
            document.removeEventListener("pointerdown", away, true);
            close();
          };
          document.addEventListener("pointerdown", away, true);
          return;
        }
        const before = Array.isArray(state.value) ? state.value.join(o.join || ", ") : state.value == null ? "" : String(state.value);
        const input = o.edit === "long"
          ? h("textarea", { class: "vi-input", rows: "3", "aria-label": o.label })
          : h("input", { class: "vi-input", type: "text", inputmode: o.edit === "number" ? "numeric" : null, autocomplete: "off", "aria-label": o.label });
        input.value = before;
        box.append(input);
        if (o.edit === "long") {
          const grow = () => { input.style.height = "auto"; input.style.height = input.scrollHeight + "px"; };
          input.addEventListener("input", grow);
          requestAnimationFrame(grow);
        }
        let done = false;
        const finish = (keep) => {
          if (done) return;
          done = true;
          const now = input.value.trim();
          close();
          if (!keep || now === before.trim()) return;
          const value = o.split ? now.split(o.split).map((x) => x.trim()).filter(Boolean) : o.edit === "number" ? (now === "" ? null : Number(now)) : now;
          if (o.edit === "number" && value !== null && !Number.isFinite(value)) { fail({ message: t("%(label)s must be a number", { label: o.label }) }); return; }
          commit(value);
        };
        input.addEventListener("keydown", (e) => {
          if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(false); }
          else if (e.key === "Enter" && (o.edit !== "long" || e.ctrlKey || e.metaKey)) { e.preventDefault(); finish(true); }
        });
        input.addEventListener("blur", () => finish(true));
        input.focus();
        if (o.edit !== "long") input.select();
      }

      // One or several from a list: Curodav's floating menu, ticks saved one at a time.
      function menu() {
        const list = (typeof o.choices === "function" ? o.choices() : o.choices) || [];
        if (o.edit === "choice") {
          CCUI.menu.open({ anchor: v, align: "left", ariaLabel: o.label, find: list.length > 7 ? t("Search") : null,
            entries: list.map(([value, label, extra]) => ({ label, checked: value === state.value, ...(extra || {}), onSelect: () => { if (value !== state.value) commit(value); } })) });
          return;
        }
        const picked = new Set(state.value || []);
        CCUI.menu.open({ anchor: v, align: "left", ariaLabel: o.label, find: list.length > 7 ? t("Search") : null,
          entries: list.map(([value, label]) => ({ label, checked: picked.has(value), stay: true, onSelect: async () => {
            const was = new Set(picked);
            if (picked.has(value)) picked.delete(value);
            else if (o.max && picked.size >= o.max) { CCUI.toast(t("At most %(n)s", { n: o.max })); return false; }
            else picked.add(value);
            const ok = await commit([...picked]);
            if (!ok) { picked.clear(); was.forEach((x) => picked.add(x)); }
            return picked.has(value);
          } })) });
      }

      if (editable) {
        v.addEventListener("click", (e) => { if (!e.target.closest(".vi-edit, a[href], button")) start(); });
        v.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === v) { e.preventDefault(); start(); } });
      } else if (o.onClick) {
        v.classList.add("vi-editable");
        v.tabIndex = 0;
        v.setAttribute("role", "button");
        v.addEventListener("click", (e) => { if (!e.target.closest("a[href]")) o.onClick(state, e); });
        v.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target === v) o.onClick(state, e); });
      }
      state.start = start;
      state.paint = (value) => { state.value = value; paint(); };
      rows.set(o.key || String(rows.size), state);
      if (addLine) el.insertBefore(row, addLine); else el.append(row);
      return state;
    }

    // "Add a detail": the empty details, picked one at a time; the picked one opens at once.
    function addDetail(items) {
      if (addLine) addLine.remove();
      const left = items.filter((it) => !rows.has(it.key));
      if (!left.length) { addLine = null; return; }
      const button = h("button", { type: "button", class: "action-menu-trigger vf-add-detail-btn", "aria-haspopup": "menu" }, icon("plus"), h("span", {}, t("Add a detail")));
      addLine = h("div", { class: "vf-add-detail" }, button);
      button.addEventListener("click", () => CCUI.menu.open({ anchor: button, align: "left", ariaLabel: t("Add a detail"),
        entries: items.filter((it) => !rows.has(it.key)).map((it) => ({ label: it.label, icon: it.icon, onSelect: () => {
          const made = add(it.add());
          addDetail(items);
          made.start();
        } })) }));
      el.append(addLine);
    }

    return { el, add, addDetail, row: (key) => rows.get(key), set: (key, value) => { const r = rows.get(key); if (r) r.paint(value); } };
  };
})();
