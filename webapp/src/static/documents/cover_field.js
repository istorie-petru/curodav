// One cover detail: a dropdown of what it can be (as in Settings, a rule, a usual value, typed or a day) and, when typed, the box.
// The designer's Document settings and Settings > Documents > Cover details use it; a value that starts with "=" is a rule.
(function () {
  const t = (s, v) => (window.t ? window.t(s, v) : s);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const TYPED = "\u0000typed";

  function dateBox(value, label, onChange) {
    const f = el("div", "dtf dtf-date"); f.dataset.dtf = "date";
    const shown = el("input", "dtf-input"); shown.type = "text"; shown.value = value; shown.autocomplete = "off"; shown.spellcheck = false; shown.setAttribute("aria-label", label);
    const b = el("button", "dtf-btn"); b.type = "button"; b.tabIndex = -1; b.setAttribute("aria-label", t("Choose %(a)s", { a: label.toLowerCase() })); b.setAttribute("aria-haspopup", "dialog");
    b.append(window.CCUI.icon("chevron-down"));
    const hidden = el("input", "dtf-value"); hidden.type = "hidden"; hidden.value = value;
    hidden.addEventListener("change", () => onChange(hidden.value));
    f.append(shown, b, hidden);
    return f;
  }

  // opts: {value, label, rules: [{uid, name}], presets: [text], inherit: fallback text or null, emptyName: the empty choice's name, date: true for a day, onChange(value)}
  function coverField(opts) {
    const rules = opts.rules || [], presets = opts.presets || [];
    const box = el("span", "cover-field");
    const pick = el("button", "cover-field-pick"); pick.type = "button"; pick.setAttribute("aria-label", opts.label);
    const shown = el("span");
    pick.append(shown, window.CCUI.icon("chevron-down"));
    let value = opts.value || "", typing = false, extra = null;
    const typedName = opts.date ? t("On a day") : t("Type it");
    const inheritName = opts.emptyName ? opts.emptyName : opts.inherit ? t("As in Settings: %(a)s", { a: opts.inherit }) : t("As in Settings");
    const mode = () => {
      if (typing) return TYPED;
      if (!value && opts.inherit !== null && opts.inherit !== undefined) return "";
      if (rules.some((r) => r.uid === value) || presets.includes(value)) return value;
      return TYPED;
    };
    const set = (v) => { value = v; opts.onChange(v); };
    function draw() {
      const m = mode();
      shown.textContent = m === "" ? inheritName : m === TYPED ? typedName : (rules.find((r) => r.uid === m) || { name: m }).name;
      if (extra) { extra.remove(); extra = null; }
      if (m !== TYPED) return;
      const own = value.startsWith("=") ? "" : value;
      if (opts.date) {
        extra = dateBox(/^\d{4}-\d{2}-\d{2}$/.test(own) ? own : new Date().toISOString().slice(0, 10), opts.label, set);
        if (!/^\d{4}-\d{2}-\d{2}$/.test(own)) set(extra.querySelector(".dtf-value").value);
      } else {
        extra = el("input", "cover-field-text"); extra.type = "text"; extra.maxLength = 200; extra.autocomplete = "off";
        extra.value = own; extra.setAttribute("aria-label", opts.label);
        extra.addEventListener(opts.commitOnChange ? "change" : "input", () => set(extra.value.trim()));
      }
      box.append(extra);
    }
    pick.addEventListener("click", () => {
      const m = mode(), choose = (v, typed) => () => { typing = typed; if (v !== value) set(v); draw(); if (typed && extra && extra.focus) (extra.querySelector("input") || extra).focus(); };
      const entries = [];
      if (opts.inherit !== null && opts.inherit !== undefined) entries.push({ label: inheritName, checked: m === "", onSelect: choose("", false) });
      rules.forEach((r) => entries.push({ label: r.name, checked: m === r.uid, onSelect: choose(r.uid, false) }));
      if (presets.length) entries.push(null);
      presets.forEach((p) => entries.push({ label: p, checked: m === p, onSelect: choose(p, false) }));
      entries.push(null, { label: typedName, checked: m === TYPED, onSelect: choose(value.startsWith("=") ? "" : value, true) });
      window.CCUI.menu.open({ anchor: pick, matchWidth: true, ariaLabel: opts.label, entries: entries.filter((e, i, a) => e || (i > 0 && a[i - 1])) });
    });
    box.append(pick);
    draw();
    return box;
  }
  window.CoverField = coverField;

  // Settings > Documents > Cover details: each hidden value gets its field, and a change saves the form.
  const data = document.querySelector("[data-cover-options]");
  if (!data) return;
  const options = JSON.parse(data.textContent);
  document.querySelectorAll("input[data-cover-field]").forEach((input) => {
    const key = input.name;
    input.after(coverField({ value: input.value, label: input.dataset.label, rules: key === "author" ? [] : options.rules[key], presets: options.presets[key], commitOnChange: true,
      inherit: "", emptyName: key === "author" ? t("Your profile name") : t("Not printed"),
      onChange: (v) => { if (input.value === v) return; input.value = v; input.dispatchEvent(new Event("change", { bubbles: true })); } }));
  });
})();
