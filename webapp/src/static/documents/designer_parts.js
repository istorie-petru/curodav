// The parts that make documents from zero (István 2026-12-17, texign/parts.py): a callout, a signature, place and date, form fields,
// addresses, a logo, terms, big text and a dated list. designer.js asks here for their blank state, their one-line summary and
// their fields in the right panel; `h` carries designer.js's own small controls so every panel looks the same.
(function () {
  "use strict";
  const t = (s, v) => (window.t ? window.t(s, v) : s);
  const opts = (pairs) => pairs.map(([uid, name]) => ({ uid, name }));
  const plain = (md) => String(md || "").replace(/^\s*(#{1,6}|>|[-*+]|\d+\.)\s+/gm, "").replace(/[*_`]/g, "").replace(/\s+/g, " ").trim();

  const BLANK = {
    callout: () => ({ label: "", body: "", look: "bar" }),
    signature: () => ({ who: "me", name: "", role: "", picture: false, stamp: false, align: "right" }),
    placedate: () => ({ place: "", date_mode: "today", date: "" }),
    fields: () => ({ rows: [{ label: "", kind: "line", options: "", n: 1 }], cols: 1 }),
    addresses: () => ({ sender: "", recipient: "", number: false, recipient_align: "left" }),
    logo: () => ({ src: "", size: "medium" }),
    terms: () => ({ title: "", rows: [{ t: "", d: "" }] }),
    bigtext: () => ({ text: "", size: "huge", bold: true }),
    dated: () => ({ title: "", rows: [{ when: "", what: "", where: "", more: "" }] }),
    nameline: () => ({ fields: ["name", "cls", "date"], grade: false }),
  };
  const NAME_FIELDS = [["name", "Name"], ["cls", "Class"], ["group", "Group"], ["date", "Date"]];
  const TYPES = Object.keys(BLANK);

  function summary(m) {
    switch (m.type) {
      case "callout": return m.label || plain(m.body).slice(0, 60) || t("Empty");
      case "signature": return [m.name, m.role].filter(Boolean).join(" · ") || (m.who === "other" ? t("Empty") : t("From My details"));
      case "placedate": return [m.place, m.date_mode === "blank" ? t("a line for the date") : m.date_mode === "typed" ? m.date : t("the day it is printed")].filter(Boolean).join(", ");
      case "fields": {
        const named = m.rows.map((r) => r.label).filter(Boolean);
        return named.length ? named.slice(0, 3).join(", ") + (named.length > 3 ? "…" : "") : t("%(a)s fields", { a: m.rows.length });
      }
      case "addresses": return (m.recipient || "").split("\n")[0] || t("From My details");
      case "logo": return m.src ? m.src.split("/").pop() : t("Your logo from My details");
      case "terms": return m.title || m.rows.map((r) => r.t).filter(Boolean).slice(0, 3).join(", ") || t("Empty");
      case "bigtext": return plain(m.text).slice(0, 60) || t("Empty");
      case "dated": return m.title || m.rows.map((r) => r.what).filter(Boolean).slice(0, 2).join(", ") || t("Empty");
      case "nameline": return NAME_FIELDS.filter(([k]) => (m.fields || []).includes(k)).map(([, w]) => t(w)).concat(m.grade ? [t("Grade")] : []).join(", ") || t("Empty");
      default: return "";
    }
  }

  // A list of rows, each a small card of fields with its own remove button; Add a row under them.
  function rowList(h, m, label, addLabel, blank, drawRow) {
    const wrap = h.el("div", "field field-wide dd-rows");
    wrap.append(h.el("label", "", label));
    const list = h.el("div", "dd-rows-list");
    const draw = () => {
      list.replaceChildren();
      m.rows.forEach((r, k) => {
        const card = h.el("div", "dd-row-card");
        const head = h.el("div", "dd-row-card-head");
        head.append(h.el("span", "dd-row-card-n", String(k + 1)), h.el("span", "spacer"));
        const up = h.el("button", "icon-btn"); up.type = "button"; up.setAttribute("aria-label", t("Move up")); up.title = t("Move up"); up.append(h.icon("arrow-up"));
        up.disabled = k === 0;
        up.addEventListener("click", () => { [m.rows[k - 1], m.rows[k]] = [m.rows[k], m.rows[k - 1]]; draw(); h.refreshSummary(m); h.changed(false); });
        const rm = h.el("button", "icon-btn"); rm.type = "button"; rm.setAttribute("aria-label", t("Remove row %(a)s", { a: k + 1 })); rm.title = t("Remove"); rm.append(h.icon("x"));
        rm.disabled = m.rows.length === 1;
        rm.addEventListener("click", () => { m.rows.splice(k, 1); draw(); h.refreshSummary(m); h.changed(false); });
        head.append(up, rm);
        card.append(head, ...drawRow(r, k, draw));
        list.append(card);
      });
    };
    draw();
    const add = h.el("button", "btn btn-sm ghost dd-rows-add"); add.type = "button"; add.append(h.icon("plus"), h.el("span", "", addLabel));
    add.addEventListener("click", () => { m.rows.push(blank()); draw(); h.refreshSummary(m); h.changed(false); const last = list.lastElementChild && list.lastElementChild.querySelector("input, textarea"); if (last) last.focus(); });
    wrap.append(list, add);
    return wrap;
  }

  function sw(h, label, value, onSet) {
    const r = h.el("div", "field field-wide dd-switch-field");
    r.append(h.el("label", "", label), h.switchInput(value, label, (v) => { onSet(v); h.changed(false); }));
    return r;
  }

  function editor(m, box, h) {
    const me = (h.choices().front || {});
    const fromMe = (key) => (me[key] ? t("Left empty: %(a)s, from My details.", { a: String(me[key]).split("\n")[0] }) : t("Left empty: from My details, when you fill them in."));
    switch (m.type) {
      case "nameline": {  // a part of its own (István 2026-12-20): moved like any part, above the title, under it or anywhere
        m.fields = m.fields || [];
        NAME_FIELDS.forEach(([key, word]) => box.append(sw(h, t(word), m.fields.includes(key), (v) => {
          m.fields = NAME_FIELDS.map(([k]) => k).filter((k) => (k === key ? v : m.fields.includes(k))); h.refreshSummary(m);
        })));
        box.append(sw(h, t("A box for the grade"), m.grade, (v) => { m.grade = v; h.refreshSummary(m); }));
        break;
      }
      case "callout":
        box.append(h.field(t("Label"), h.text(m.label, t("Label"), (v) => { m.label = v; h.refreshSummary(m); })));
        box.append(h.field(t("Text"), h.rich(m.body, t("Text"), (v) => { m.body = v; h.refreshSummary(m); })));
        box.append(h.field(t("Look"), h.picker(t("Look"), opts([["bar", t("A line beside it")], ["box", t("A frame around it")]]), m.look, (v) => { m.look = v; h.changed(false); })));
        break;
      case "signature": {  // one person (István 2026-12-17 21:16): two signers are two parts, side by side in columns
        box.append(h.field(t("Who signs"), h.picker(t("Who signs"), opts([["me", t("Me, from My details")], ["other", t("Someone else")]]), m.who || "me",
          (v) => { m.who = v; h.refreshSummary(m); h.changed(false); h.openPart(m.id); })));
        box.append(h.field(t("Name"), h.text(m.name, t("Name"), (v) => { m.name = v; h.refreshSummary(m); })));
        box.append(h.field(t("Role"), h.text(m.role, t("Role"), (v) => { m.role = v; h.refreshSummary(m); })));
        if ((m.who || "me") === "me") {
          box.append(h.el("p", "dd-hint", t("Name and role left empty come from My details.")));
          box.append(sw(h, t("Your signature picture"), m.picture, (v) => { m.picture = v; }));
        }
        box.append(sw(h, t("Room for a stamp"), m.stamp, (v) => { m.stamp = v; }));
        break;
      }
      case "placedate": {
        box.append(h.field(t("Place"), h.text(m.place, t("Place"), (v) => { m.place = v; h.refreshSummary(m); })));
        box.append(h.el("p", "dd-hint", fromMe("location")));
        box.append(h.field(t("Date"), h.picker(t("Date"), opts([["today", t("The day it is printed")], ["blank", t("A line to write it on")], ["typed", t("Typed here")]]), m.date_mode,
          (v) => { m.date_mode = v; h.refreshSummary(m); h.changed(false); h.openPart(m.id); })));
        if (m.date_mode === "typed") box.append(h.field(t("The date"), h.text(m.date, t("The date"), (v) => { m.date = v; h.refreshSummary(m); })));
        break;
      }
      case "fields": {
        const kinds = opts([["line", t("A line")], ["lines", t("Several lines")], ["box", t("A box")], ["ticks", t("Tick boxes")], ["date", t("A date")], ["digits", t("Boxes, one per letter")]]);
        box.append(h.field(t("Columns"), h.picker(t("Columns"), opts([["1", t("One")], ["2", t("Two")]]), String(m.cols || 1), (v) => { m.cols = Number(v); h.changed(false); })));
        box.append(rowList(h, m, t("Fields"), t("Add a field"), () => ({ label: "", kind: "line", options: "", n: 1 }), (r, k, draw) => {
          const out = [h.field(t("Label"), h.text(r.label, t("Label of field %(a)s", { a: k + 1 }), (v) => { r.label = v; h.refreshSummary(m); })),
            h.field(t("To fill"), h.picker(t("To fill"), kinds, r.kind, (v) => { r.kind = v; h.changed(false); draw(); }))];
          if (r.kind === "ticks") out.push(h.field(t("Choices"), h.text(r.options, t("Choices"), (v) => { r.options = v; })), h.el("p", "dd-hint", t("Commas between the choices.")));
          if (r.kind === "lines" || r.kind === "digits") out.push(h.field(r.kind === "lines" ? t("Lines") : t("Boxes"), h.number(r.n, r.kind === "lines" ? t("Lines") : t("Boxes"), (v) => { r.n = Math.max(1, Math.round(v)); }, 30)));
          return out;
        }));
        break;
      }
      case "addresses": {
        const area = (value, label, onSet) => h.text(value, label, onSet, 4);
        box.append(h.field(t("From"), area(m.sender, t("From"), (v) => { m.sender = v; })));
        box.append(h.el("p", "dd-hint", fromMe("author")));
        box.append(h.field(t("To"), area(m.recipient, t("To"), (v) => { m.recipient = v; h.refreshSummary(m); })));
        box.append(h.field(t("To, placed"), h.picker(t("To, placed"), opts([["left", t("Left")], ["right", t("Right")]]), m.recipient_align, (v) => { m.recipient_align = v; h.changed(false); })));
        box.append(sw(h, t("A registration number line"), m.number, (v) => { m.number = v; }));
        break;
      }
      case "logo": {
        const pics = [{ uid: "", name: t("My details logo") }].concat(h.choices().pictures || []);
        box.append(h.field(t("Picture"), h.picker(t("Picture"), pics, m.src, (v) => { m.src = v; h.refreshSummary(m); h.changed(false); })));
        box.append(h.field(t("Size"), h.picker(t("Size"), opts([["small", t("Small")], ["medium", t("Medium")], ["large", t("Large")]]), m.size, (v) => { m.size = v; h.changed(false); })));
        break;
      }
      case "terms":
        box.append(h.field(t("Heading"), h.text(m.title, t("Heading"), (v) => { m.title = v; h.refreshSummary(m); })));
        box.append(rowList(h, m, t("Terms"), t("Add a term"), () => ({ t: "", d: "" }), (r, k) => [
          h.field(t("Term"), h.text(r.t, t("Term %(a)s", { a: k + 1 }), (v) => { r.t = v; h.refreshSummary(m); })),
          h.field(t("Meaning"), h.text(r.d, t("Meaning of term %(a)s", { a: k + 1 }), (v) => { r.d = v; }, 2)),
        ]));
        break;
      case "bigtext":
        box.append(h.field(t("Text"), h.text(m.text, t("Text"), (v) => { m.text = v; h.refreshSummary(m); }, 3)));
        box.append(h.field(t("Size"), h.picker(t("Size"), opts([["large", t("Large")], ["huge", t("Very large")], ["giant", t("Giant")]]), m.size, (v) => { m.size = v; h.changed(false); })));
        box.append(sw(h, t("Bold"), m.bold, (v) => { m.bold = v; }));
        break;
      case "dated":
        box.append(h.field(t("Heading"), h.text(m.title, t("Heading"), (v) => { m.title = v; h.refreshSummary(m); })));
        box.append(rowList(h, m, t("Rows"), t("Add a row"), () => ({ when: "", what: "", where: "", more: "" }), (r, k) => [
          h.field(t("When"), h.text(r.when, t("When, row %(a)s", { a: k + 1 }), (v) => { r.when = v; })),
          h.field(t("What"), h.text(r.what, t("What, row %(a)s", { a: k + 1 }), (v) => { r.what = v; h.refreshSummary(m); })),
          h.field(t("Where"), h.text(r.where, t("Where, row %(a)s", { a: k + 1 }), (v) => { r.where = v; })),
          h.field(t("More"), h.text(r.more, t("More, row %(a)s", { a: k + 1 }), (v) => { r.more = v; }, 2)),
        ]));
        break;
      default:
        return false;
    }
    return true;
  }

  window.DDParts = { BLANK, TYPES, summary, editor };
})();
