/* Curodav Captures: the Change date window, for one item from the viewer or a selection from the select bar. "New date" gives the
   items a date (each keeps its own time unless a time is written); "Move" shifts them by days, hours and minutes, for a camera whose
   clock was wrong. The change is sent to /captures/items/date and the toast's Undo puts back the exact dates from before.
   captures.js hands over its helpers as `C` ({h, many}). */
(function () {
  "use strict";
  let serial = 0;

  function open(items, C, done) {
    const id = "cap-date-" + ++serial, uids = items.map((i) => i.uid), one = items.length === 1;
    const modal = CCUI.modal.open({ title: one ? "Change date" : "Change the date of " + C.many(items.length, "item"), maxWidth: "460px" });
    const seg = (name, options) => C.h("div", { class: "segmented", role: "radiogroup", "aria-labelledby": id + "-" + name + "-label" },
      options.map(([value, label, icon], i) => {
        const input = C.h("input", { type: "radio", class: "seg-radio", name: id + "-" + name, value });
        input.checked = i === 0;
        const label_ = C.h("label", { class: "seg-btn" + (i === 0 ? " active" : "") }, input, CCUI.icon(icon), " " + label);
        input.addEventListener("change", () => { label_.parentNode.querySelectorAll(".seg-btn").forEach((l) => l.classList.toggle("active", l.contains(input))); paint(); });
        return label_;
      }));
    const how = seg("how", [["set", "New date", "calendar"], ["move", "Move", "clock"]]);
    const way = seg("way", [["later", "Later", "arrow-right"], ["earlier", "Earlier", "arrow-left"]]);
    const first = items[0].taken_at;
    const hidden = C.h("input", { type: "hidden", class: "dtf-value" });
    const dateField = C.h("div", { class: "dtf dtf-date", "data-dtf": "date", "data-dtf-short": true, "data-dtf-week-start": "1" },
      C.h("input", { type: "text", class: "dtf-input", id: id + "-day", autocomplete: "off", spellcheck: "false" }),
      C.h("button", { type: "button", class: "dtf-btn", tabindex: "-1", "aria-label": "Choose the date", "aria-haspopup": "dialog" }, CCUI.icon("chevron-down")), hidden);
    const number = (key, label) => {
      const input = C.h("input", { type: "text", inputmode: "numeric", id: id + "-" + key, autocomplete: "off", value: "0" });
      return [input, C.h("div", { class: "field" }, C.h("label", { for: input.id }, label), input)];
    };
    const time = C.h("input", { type: "text", inputmode: "numeric", id: id + "-time", autocomplete: "off", value: one ? first.slice(11, 16) : "" });
    const [days, daysField] = number("days", "Days"), [hours, hoursField] = number("hours", "Hours"), [minutes, minutesField] = number("minutes", "Minutes");
    const setPart = C.h("div", {},
      C.h("div", { class: "field" }, C.h("label", { for: id + "-day" }, "Date"), dateField),
      C.h("div", { class: "field" }, C.h("label", { for: time.id }, one ? "Time" : "Time, or empty to keep each one's own"), time));
    const movePart = C.h("div", {}, C.h("div", { class: "field" }, C.h("label", { id: id + "-way-label" }, "Direction"), way), daysField, hoursField, minutesField);
    function paint() {
      const moving = how.querySelector("input:checked").value === "move";
      setPart.hidden = moving;
      movePart.hidden = !moving;
    }
    modal.body.append(C.h("div", { class: "field" }, C.h("label", { id: id + "-how-label" }, "Change"), how), setPart, movePart);
    paint();
    if (window.CCDateField) window.CCDateField.set(hidden, first.slice(0, 10));

    const whole = (input, label) => {
      const text = input.value.trim() || "0";
      if (!/^\d{1,6}$/.test(text)) { CCUI.toast(window.t("%(label)s must be a whole number", { label }), { variant: "error" }); input.focus(); return null; }
      return Number(text);
    };
    async function apply() {
      let body, said;
      if (how.querySelector("input:checked").value === "set") {
        if (!hidden.value) { CCUI.toast("Choose a date", { variant: "error" }); dateField.querySelector("input").focus(); return; }
        if (time.value.trim() && !/^([01]?\d|2[0-3]):[0-5]\d$/.test(time.value.trim())) { CCUI.toast("Write the time as hours and minutes, like 14:30", { variant: "error" }); time.focus(); return; }
        body = { uids, day: hidden.value, time: time.value.trim() };
        said = new Date(hidden.value + "T12:00:00").toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
      } else {
        const d = whole(days, "Days"), hh = d === null ? null : whole(hours, "Hours"), mm = hh === null ? null : whole(minutes, "Minutes");
        if (mm === null) return;
        const total = (d * 24 + hh) * 60 + mm;
        if (!total) { CCUI.toast("Say how far to move them", { variant: "error" }); days.focus(); return; }
        const later = way.querySelector("input:checked").value === "later";
        body = { uids, shift_minutes: later ? total : -total };
        said = [d && C.many(d, "day"), hh && C.many(hh, "hour"), mm && C.many(mm, "minute")].filter(Boolean).join(" ") + (later ? " later" : " earlier");
      }
      try {
        const got = await C.send("/captures/items/date", body);
        modal.close();
        if (!got.changed) { CCUI.toast("Nothing changed"); return; }
        CCUI.toast(C.many(got.changed, "item") + (body.day ? " moved to " : " moved ") + said,
          { actionLabel: t("Undo"), onAction: () => C.send("/captures/items/date", { exact: got.before }).then(() => done && done()).catch(() => {}) });
        if (done) done();
      } catch (e) { /* the toast said why */ }
    }
    modal.footer.append(C.h("button", { type: "button", class: "btn outlined", onclick: () => modal.close() }, "Cancel"), C.h("div", { class: "spacer" }),
      C.h("button", { type: "button", class: "btn primary", onclick: apply }, "Change"));
    modal.body.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT" && !e.target.closest(".dtf")) { e.preventDefault(); apply(); } });
  }

  window.ccCapturesDates = { open };
})();
