/* Curodav Captures: the Change date window, for one item from the viewer or a selection from the select bar. "New date" gives the
   items a date (each keeps its own time unless a time is written); "Move" shifts them by days, hours and minutes, for a camera whose
   clock was wrong. The change is sent through the API (captures/api.js) and the toast's Undo puts back the exact dates from before.
   captures.js hands over its helpers as `C` ({h, many}). */
(function () {
  "use strict";
  const { api, change } = window.ccCapturesApi;
  let serial = 0;

  function open(items, C, done) {
    const id = "cap-date-" + ++serial, uids = items.map((i) => i.uid), one = items.length === 1;
    const way = cd("segmented", { label: "Direction", value: "later", choices: [["later", "Later", "arrow-right"], ["earlier", "Earlier", "arrow-left"]] });
    const how = cd("segmented", { label: "Change", value: "set", choices: [["set", "New date", "calendar"], ["move", "Move", "clock"]], onchange: () => paint() });
    const first = items[0].taken_at;
    const day = cd("date-field", { label: "Date", value: first.slice(0, 10) });
    const number = (key, label) => {
      const input = C.h("input", { type: "text", inputmode: "numeric", id: id + "-" + key, autocomplete: "off", value: "0" });
      return [input, C.h("div", { class: "field" }, C.h("label", { for: input.id }, label), input)];
    };
    const time = C.h("input", { type: "text", inputmode: "numeric", id: id + "-time", autocomplete: "off", value: one ? first.slice(11, 16) : "" });
    const [days, daysField] = number("days", "Days"), [hours, hoursField] = number("hours", "Hours"), [minutes, minutesField] = number("minutes", "Minutes");
    const setPart = C.h("div", {},
      cd.field("Date", day),
      C.h("div", { class: "field" }, C.h("label", { for: time.id }, one ? "Time" : "Time, or empty to keep each one's own"), time));
    const movePart = C.h("div", {}, cd.field("Direction", way), daysField, hoursField, minutesField);
    function paint() {
      const moving = how.value === "move";
      setPart.hidden = moving;
      movePart.hidden = !moving;
    }
    paint();

    const whole = (input, label) => {
      const text = input.value.trim() || "0";
      if (!/^\d{1,6}$/.test(text)) { cd.toast(window.t("%(label)s must be a whole number", { label }), { variant: "error" }); input.focus(); return null; }
      return Number(text);
    };
    async function apply() {
      let body, said;
      if (how.value === "set") {
        if (!day.value) { cd.toast("Choose a date", { variant: "error" }); day.focus(); return false; }
        if (time.value.trim() && !/^([01]?\d|2[0-3]):[0-5]\d$/.test(time.value.trim())) { cd.toast("Write the time as hours and minutes, like 14:30", { variant: "error" }); time.focus(); return false; }
        body = { uids, day: day.value, time: time.value.trim() };
        said = window.cd.dates.fmtLong(day.value);
      } else {
        const d = whole(days, "Days"), hh = d === null ? null : whole(hours, "Hours"), mm = hh === null ? null : whole(minutes, "Minutes");
        if (mm === null) return false;
        const total = (d * 24 + hh) * 60 + mm;
        if (!total) { cd.toast("Say how far to move them", { variant: "error" }); days.focus(); return false; }
        const later = way.value === "later";
        body = { uids, shift_minutes: later ? total : -total };
        said = [d && C.many(d, "day"), hh && C.many(hh, "hour"), mm && C.many(mm, "minute")].filter(Boolean).join(" ") + (later ? " later" : " earlier");
      }
      try {
        const got = await change(api.capturesChangeDates(body));
        if (!got.changed) { cd.toast("Nothing changed"); return true; }
        cd.toast(C.many(got.changed, "item") + (body.day ? " moved to " : " moved ") + said,
          { actionLabel: t("Undo"), onAction: () => change(api.capturesChangeDates({ exact: got.before })).then(() => done && done()).catch(() => {}) });
        if (done) done();
        return true;
      } catch (e) { return false; /* the toast said why */ }
    }
    const modal = cd.window({ title: one ? "Change date" : "Change the date of " + C.many(items.length, "item"), kind: "action",
      body: [cd.field("Change", how), setPart, movePart], done: "Change", submit: apply });
    modal.body.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey && e.target.tagName === "INPUT" && !e.target.closest(".dtf")) { e.preventDefault(); modal.finish(); } });
  }

  window.ccCapturesDates = { open };
})();
