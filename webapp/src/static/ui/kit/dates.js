// <cd-date-field name value required min max compact short label>, <cd-time-field ...> and <cd-date-time-field ...>: a day, a time,
// or a day with its time in one box and one menu, typed ("20 Jan", "29/9", "tomorrow", "930", "20 Jan 9:30") or picked. They behave
// like inputs: .value ("2026-12-21", "09:30", "2026-12-21T09:30") and a native `change`.
// A start and an end: two cd-date-time-fields with part="start" and part="end" inside a [data-dtr]; moving the start keeps the
// length, and a switch in a .dtr-allday there leaves the times out. `no-year="name"` on a day adds "No year" to its menu.
// cd.dates: {parseDate, parseTime, fmtDate, fmtShort, iso} for a page that writes dates itself.
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  // A short date in the window's own language, as the server writes it in a row (i18n MONTHS_SHORT): "20 dec." in Romanian.
  const MON_RO = ["ian.", "feb.", "mar.", "apr.", "mai", "iun.", "iul.", "aug.", "sept.", "oct.", "nov.", "dec."];
  const monShort = (i) => (/^ro/.test(document.documentElement.lang) ? MON_RO : MON)[i];
  const monOf = (w) => { const i = MON.findIndex((x) => x.toLowerCase() === w); return i >= 0 ? i : MON_RO.findIndex((x) => x.slice(0, 3) === w); };
  const MONTH_FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

  // ---- dates ----------------------------------------------------------
  const pad = (n) => String(n).padStart(2, "0");
  const isoOf = (d) => d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  function dateOf(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
    if (!m) return null;
    const d = new Date(+m[1], +m[2] - 1, +m[3]);
    return d.getMonth() === +m[2] - 1 ? d : null;
  }
  function fmtDate(iso) {
    const d = dateOf(iso);
    if (!d) return "";
    return DOW[(d.getDay() + 6) % 7] + ", " + MON[d.getMonth()] + " " + d.getDate() + ", " + d.getFullYear();
  }
  // "20 Jan", or "20 Jan 2027" outside the current year (or always, with `year`): the display of a field marked data-dtf-short.
  function fmtDateShort(iso, year) {
    const d = dateOf(dayOf(iso));
    if (!d) return "";
    return d.getDate() + " " + monShort(d.getMonth()) + (!year && d.getFullYear() === new Date().getFullYear() ? "" : " " + d.getFullYear());
  }
  // The web apps' longer dates, in the window's language and the hub's order (day, month, year), never the browser's own:
  // fmtLong("2027-01-13") "13 January 2027", {weekday: true} "Wednesday, 13 January 2027", {year: false} "13 January";
  // fmtMonth("2027-01") "January 2027", {short: true} "Jan 2027"; monthName(0) "January". Any of them takes a day, a month,
  // a moment ("2027-01-13T09:30:00Z", said on the reader's own day) or a Date.
  const ro = () => /^ro/.test(document.documentElement.lang);
  const intl = (o) => new Intl.DateTimeFormat(ro() ? "ro" : "en-GB", o);
  function dayOf(value) {
    if (value instanceof Date) return isNaN(value) ? "" : isoOf(value);
    const s = String(value || "");
    if (/^\d{4}-\d{2}$/.test(s)) return s + "-15";
    if (s.length > 10 && /^\d{4}-\d{2}-\d{2}[T ]\d/.test(s)) { const d = new Date(s); return isNaN(d) ? s.slice(0, 10) : isoOf(d); }
    return s.slice(0, 10);
  }
  function fmtLong(value, o = {}) {
    const d = dateOf(dayOf(value));
    if (!d) return "";
    return intl({ day: "numeric", month: "long", ...(o.year === false ? {} : { year: "numeric" }), ...(o.weekday ? { weekday: "long" } : {}) }).format(d);
  }
  function fmtMonth(value, o = {}) {
    const d = dateOf(dayOf(value));
    if (!d) return "";
    return (o.short ? monShort(d.getMonth()) : monthName(d.getMonth())) + " " + d.getFullYear();
  }
  const monthName = (i) => intl({ month: "long" }).format(new Date(2026, i, 15));
  // The words a window row shows for a day (deps._day): Today, Tomorrow, Yesterday, else "20 Jan". The box says the same, so a row
  // looks the same before and after a click.
  function fmtDay(iso) {
    const d = dateOf(dayOf(iso));
    if (!d) return "";
    const now = new Date(), away = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 864e5);
    return away === 0 ? tr("Today") : away === 1 ? tr("Tomorrow") : away === -1 ? tr("Yesterday") : fmtDateShort(iso);
  }
  function build(y, m, d) {
    if (y < 100) y += 2000;
    const dt = new Date(y, m - 1, d);
    return dt.getFullYear() === y && dt.getMonth() === m - 1 && dt.getDate() === d ? isoOf(dt) : null;
  }
  // "" -> "", unparseable -> null.
  function parseDate(text) {
    const t = (text || "").trim().toLowerCase();
    if (!t) return "";
    const today = new Date();
    if (t === "today" || t === "t" || t === tr("Today").toLowerCase()) return isoOf(today);
    if (t === "tomorrow" || t === "tmw" || t === tr("Tomorrow").toLowerCase()) return isoOf(new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1));
    if (t === "yesterday" || t === tr("Yesterday").toLowerCase()) return isoOf(new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1));
    let m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(t);
    if (m) return build(+m[1], +m[2], +m[3]);
    m = /^(\d{1,2})[\/.\-\s](\d{1,2})(?:[\/.\-\s](\d{2}|\d{4}))?$/.exec(t); // day first
    if (m) return build(m[3] ? +m[3] : today.getFullYear(), +m[2], +m[1]);
    m = /^(\d{2})(\d{2})(\d{4})$/.exec(t); // 29092023
    if (m) return build(+m[3], +m[2], +m[1]);
    m = /^(\d{1,2})\s+([a-z]{3})[a-z]*\.?(?:\s+(\d{4}))?$/.exec(t); // "20 Jan", "20 Jan 2027"
    if (m) {
      const mi = monOf(m[2]);
      if (mi >= 0) return build(m[3] ? +m[3] : today.getFullYear(), mi + 1, +m[1]);
    }
    // The field's own display text ("Sat, Sep 26, 2026") parses back.
    m = /^(?:[a-z]{3},?\s+)?([a-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})$/.exec(t);
    if (m) {
      const mi = MON.findIndex((x) => x.toLowerCase() === m[1]);
      if (mi >= 0) return build(+m[3], mi + 1, +m[2]);
    }
    return null;
  }

  // ---- times ----------------------------------------------------------
  function fmtTime(hhmm, h12) {
    const m = /^(\d{2}):(\d{2})$/.exec(hhmm || "");
    if (!m) return "";
    if (!h12) return hhmm;
    let h = +m[1];
    const ap = h < 12 ? "AM" : "PM";
    h = h % 12 || 12;
    return h + ":" + m[2] + " " + ap;
  }
  function parseTime(text) {
    let t = (text || "").trim().toLowerCase().replace(/\s+/g, "");
    if (!t) return "";
    let ap = "";
    const apm = /(a|p)\.?m?\.?$/.exec(t);
    if (apm) {
      ap = apm[1];
      t = t.slice(0, apm.index);
    }
    let h;
    let mi = 0;
    let m = /^(\d{1,2})[:.h](\d{2})$/.exec(t);
    if (m) {
      h = +m[1];
      mi = +m[2];
    } else if ((m = /^(\d{3,4})$/.exec(t))) {
      h = +m[1].slice(0, -2);
      mi = +m[1].slice(-2);
    } else if ((m = /^(\d{1,2})$/.exec(t))) {
      h = +m[1];
    } else return null;
    if (ap) {
      if (h < 1 || h > 12) return null;
      h = (h % 12) + (ap === "p" ? 12 : 0);
    }
    if (h > 23 || mi > 59) return null;
    return pad(h) + ":" + pad(mi);
  }
  const minutes = (hhmm) => (/^\d{2}:\d{2}$/.test(hhmm || "") ? +hhmm.slice(0, 2) * 60 + +hhmm.slice(3) : null);
  const hhmmOf = (mins) => pad(Math.floor(mins / 60) % 24) + ":" + pad(mins % 60);

  // ---- a field ----------------------------------------------------------
  const kindOf = (f) => f.dataset.dtf;
  const FIELD = "cd-date-field, cd-time-field, cd-date-time-field";
  const input = (f) => f.querySelector(".dtf-input");
  const hidden = (f) => f.querySelector(".dtf-value");
  const is12h = () => cd.setting("timeFormat") === "12h";

  const allDay = (f) => !!f.closest("[data-dtr][data-all-day]");
  const noYear = (f) => f.querySelector(".dtf-no-year");
  function display(f, value) {
    if (kindOf(f) === "moment") return value ? fmtDay(value.slice(0, 10)) + (allDay(f) ? "" : " " + fmtTime(value.slice(11, 16), is12h())) : "";
    if (noYear(f) && value) { const day = fmtDateShort(value).replace(/ \d{4}$/, ""); return noYear(f).disabled ? day + " " + value.slice(0, 4) : day; }
    return kindOf(f) === "date" ? (f.hasAttribute("data-dtf-short") ? fmtDay(value) : fmtDate(value)) : fmtTime(value, is12h());
  }
  function withinBounds(f, iso) {
    if (kindOf(f) === "time" || !iso) return true;
    iso = iso.slice(0, 10);
    if (f.dataset.dtfMin && iso < f.dataset.dtfMin) return false;
    if (f.dataset.dtfMax && iso > f.dataset.dtfMax) return false;
    return true;
  }
  // Sets a field's value (already normalized) and tells everyone.
  // A lone start and end time (a class's hours): moving the start moves the end by the same amount, so the length stays.
  function carryEnd(f, before, value) {
    const h = hidden(f);
    if (kindOf(f) !== "time" || h.name !== "start") return;
    const scope = f.closest("form") || document;
    const end = Array.from(scope.querySelectorAll('.dtf-time .dtf-value[name="end"]')).map((x) => x.closest(FIELD))[0];
    const was = minutes(before), now = minutes(value), until = end && minutes(hidden(end).value);
    if (was === null || now === null || until === null || until <= was) return;
    setValue(end, hhmmOf(Math.min(now + (until - was), 23 * 60 + 59)));
  }
  // `quiet`: a script set it, so nobody is told (an input's own .value does the same).
  function setValue(f, value, fromRange, quiet) {
    const h = hidden(f);
    const changed = h.value !== value;
    const before = h.value;
    h.value = value;
    input(f).value = display(f, value);
    f.classList.remove("is-invalid");
    if (changed && !quiet) carryEnd(f, before, value);
    if (changed) said(f, value);
    if (changed && !quiet) h.dispatchEvent(new Event("change", { bubbles: true }));
    const range = f.closest("[data-dtr]");
    if (changed && !quiet && range && !fromRange) syncRange(range, f.dataset.dtrRole, before);
  }
  // A closed row of the window shows the new value too (the end that moved along with its start).
  function said(f, value) {
    const row = f.closest(".vf-row:not(.is-open)");
    const shown = row && f.closest("[data-dtr]") && row.querySelector(".vf-display");
    if (shown) shown.replaceChildren(value ? h("span", { class: "vi-text" }, display(f, value)) : h("span", { class: "vi-empty" }, tr("Add a day and time")));
  }
  // Parses what was typed; returns false (and marks the field) if it can't.
  // An empty required field only counts as a problem on submit
  // (`forSubmit`) -- not while someone is still filling the form in.
  function commit(f, forSubmit) {
    // A day or a time is picked, never typed (István, 2026-12-22): the box is read-only and holds only what the menu set.
    if (input(f).readOnly) {
      if (forSubmit && f.hasAttribute("data-dtf-required") && !hidden(f).value) { f.classList.add("is-invalid"); return false; }
      return true;
    }
    const text = input(f).value;
    if (text === display(f, hidden(f).value) && (text || !forSubmit)) return true; // nothing was typed
    const value = kindOf(f) === "date" ? parseDate(text) : kindOf(f) === "time" ? parseTime(text) : parseMoment(text, hidden(f).value);
    if (value === null || !withinBounds(f, value)) {
      f.classList.add("is-invalid");
      return false;
    }
    if (value === "" && forSubmit && f.hasAttribute("data-dtf-required")) {
      f.classList.add("is-invalid");
      return false;
    }
    if (noYear(f) && value) noYear(f).disabled = /\d{4}/.test(text); // "20 Jan" is a birthday without its year
    setValue(f, value);
    return true;
  }
  // "20 Jan 9:30", "tomorrow", "930": what is left out stays as it was.
  function parseMoment(text, was) {
    const t = text.trim();
    if (!t) return "";
    const oldDay = was.slice(0, 10), oldTime = was.slice(11, 16);
    let day = parseDate(t), time = null;
    if (!day) {
      const words = t.split(/\s+/);
      for (let n = 1; n < words.length && !day; n++) { // the time is the last word or two ("9:30 pm")
        time = parseTime(words.slice(-n).join(" "));
        day = time && parseDate(words.slice(0, -n).join(" ").replace(/,$/, ""));
      }
    }
    if (!day) { day = oldDay || isoOf(new Date()); time = parseTime(t); if (!time) return null; }
    return day + "T" + (time || oldTime || "09:00");
  }

  // ---- a start and an end -----------------------------------------------
  const part = (range, role) => [...range.querySelectorAll('.dtf[data-dtr-role="' + role + '"]')].find((f) => f.closest("[data-dtr]") === range);
  const val = (range, role) => { const f = part(range, role); return f ? hidden(f).value : ""; };
  const put = (range, role, value) => { const f = part(range, role); if (f && hidden(f).value !== value) setValue(f, value, true); };
  const stampOf = (v) => { const d = dateOf(v.slice(0, 10)); return d ? d.getTime() / 60000 + (minutes(v.slice(11, 16)) || 0) : null; };
  const ofStamp = (total) => { const d = new Date(total * 60000); return isoOf(d) + "T" + pad(d.getHours()) + ":" + pad(d.getMinutes()); };

  function syncRange(range, changed, before) {
    const day = range.hasAttribute("data-all-day");
    let start = val(range, "start"), end = val(range, "end");
    if (changed === "start" && before && start && end) end = ofStamp(stampOf(end) + stampOf(start) - stampOf(before)); // the length stays
    if (start && !end) end = ofStamp(stampOf(start) + 60);
    if (start && day) {
      start = start.slice(0, 10) + "T00:00";
      end = (end < start ? start : end).slice(0, 10) + "T23:59";
    } else if (start && end < start) end = ofStamp(stampOf(start) + 60); // the end never comes before the start
    put(range, "start", start);
    put(range, "end", end);
  }
  // All day on keeps the hours for when it goes off again; without any it becomes nine to ten.
  function setAllDay(range, on) {
    const start = val(range, "start"), end = val(range, "end");
    range.toggleAttribute("data-all-day", on);
    if (on) { range.dataset.hours = start.slice(11) + "|" + end.slice(11); syncRange(range, ""); } else if (start) {
      const [from, to] = (range.dataset.hours || "09:00|10:00").split("|");
      put(range, "start", start.slice(0, 10) + "T" + (from || "09:00"));
      put(range, "end", (end || start).slice(0, 10) + "T" + (to || "10:00"));
      syncRange(range, "");
    }
    ["start", "end"].forEach((role) => { const f = part(range, role); if (f) { input(f).value = display(f, hidden(f).value); said(f, hidden(f).value); } });
  }

  // ---- the dropdown -----------------------------------------------------
  let panel = null;
  let openFor = null;
  let view = null; // calendar month on show: Date (1st of month)
  let float = null;

  function close(refocus) { if (float) float.close(refocus); }
  // `typing` keeps the cursor in the box, so the day can be typed while the menu is open.
  function open(f, typing) {
    if (openFor === f) return typing ? undefined : close(true);
    close();
    openFor = f;
    panel = h("div", { class: "dtf-panel" });
    panel.addEventListener("mousedown", (e) => e.preventDefault()); // keep focus in the box
    panel.addEventListener("click", onPanelClick);
    panel.addEventListener("keydown", onPanelKey);
    f.classList.add("is-open");
    if (kindOf(f) !== "time") {
      const cur = dateOf(hidden(f).value.slice(0, 10)) || new Date();
      view = new Date(cur.getFullYear(), cur.getMonth(), 1);
      renderCalendar();
    } else {
      renderTimes();
      panel.style.minWidth = Math.max(f.offsetWidth, 150) + "px";
    }
    float = cd.popover({ panel, anchor: f, focusTo: input(f), scroll: "follow", onClose: () => { f.classList.remove("is-open"); float = panel = openFor = null; } });
    if (kindOf(f) !== "time" && !typing) {
      const sel = panel.querySelector(".dtf-day.is-selected") || panel.querySelector(".dtf-day.is-today");
      if (sel) sel.focus({ preventScroll: true });
    }
    scrollTimes();
  }

  function renderCalendar() {
    const f = openFor;
    const selected = hidden(f).value.slice(0, 10);
    const timed = kindOf(f) === "moment" && !allDay(f);
    const past = noYear(f) ? '<button type="button" class="dtf-nav" data-nav="-12" aria-label="' + tr("Previous year") + '">&laquo;</button>' : "";
    const next = noYear(f) ? '<button type="button" class="dtf-nav" data-nav="12" aria-label="' + tr("Next year") + '">&raquo;</button>' : "";
    const today = isoOf(new Date());
    const sundayFirst = cd.setting("weekStart") === "sunday";
    const first = new Date(view.getFullYear(), view.getMonth(), 1);
    const offset = sundayFirst ? first.getDay() : (first.getDay() + 6) % 7;
    const start = new Date(first.getFullYear(), first.getMonth(), 1 - offset);
    const names = sundayFirst ? ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"] : ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
    let html =
      '<div class="dtf-cal"><div class="dtf-cal-head">' + past +
      '<button type="button" class="dtf-nav" data-nav="-1" aria-label="' + tr("Previous month") + '">&lsaquo;</button>' +
      '<span class="dtf-cal-title">' + tr(MONTH_FULL[view.getMonth()]) + " " + view.getFullYear() + "</span>" +
      '<button type="button" class="dtf-nav" data-nav="1" aria-label="' + tr("Next month") + '">&rsaquo;</button>' + next + "</div>" +
      '<div class="dtf-cal-grid" role="grid">' + names.map((n) => '<span class="dtf-dow">' + n + "</span>").join("");
    for (let i = 0; i < 42; i++) {
      const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
      const iso = isoOf(d);
      const cls = ["dtf-day"];
      if (d.getMonth() !== view.getMonth()) cls.push("is-outside");
      if (iso === today) cls.push("is-today");
      if (iso === selected) cls.push("is-selected");
      const off = !withinBounds(f, iso);
      html +=
        '<button type="button" class="' + cls.join(" ") + '" data-iso="' + iso + '"' + (off ? " disabled" : "") +
        ' tabindex="' + (iso === (selected || today) ? "0" : "-1") + '" aria-label="' + fmtDate(iso) + '">' + d.getDate() + "</button>";
    }
    html += '</div><div class="dtf-cal-foot"><button type="button" class="dtf-link" data-pick="today">' + tr("Today") + "</button>";
    if (!f.hasAttribute("data-dtf-required")) html += '<button type="button" class="dtf-link" data-pick="">' + tr("Clear") + "</button>";
    if (noYear(f)) html += '<button type="button" class="dtf-link" data-no-year aria-pressed="' + !noYear(f).disabled + '">' + tr("No year") + "</button>";
    html += "</div></div>";
    panel.className = "dtf-panel dtf-panel-date" + (timed ? " dtf-panel-moment" : "") + (panel.classList.contains("is-open") ? " is-open" : "") + (panel.classList.contains("cd-floats") ? " cd-floats" : "");
    panel.innerHTML = html + (timed ? timesHtml() : "");
  }

  function timesHtml() {
    const f = openFor;
    const value = hidden(f).value;
    const selected = value.slice(-5);
    const range = f.closest("[data-dtr]");
    // An end on the start's day shows how long the event would be.
    const start = range && f.dataset.dtrRole === "end" ? val(range, "start") : "";
    const startMin = start && (!value || value.slice(0, 10) === start.slice(0, 10)) ? minutes(start.slice(11, 16)) : null;
    let html = '<div class="dtf-times" role="listbox" aria-label="' + tr("Time") + '" data-start-min="' + (startMin === null ? "" : startMin) + '">';
    for (let m = 0; m < 24 * 60; m += 15) {
      const v = hhmmOf(m);
      let extra = "";
      if (startMin !== null && m > startMin) {
        const d = m - startMin;
        const text = d < 60 ? d + " min" : Math.floor(d / 60) + " h" + (d % 60 ? " " + (d % 60) : "");
        extra = '<span class="dtf-dur">' + text + "</span>";
      }
      html +=
        '<button type="button" role="option" class="dtf-opt' + (v === selected ? " is-selected" : "") + '" data-time="' + v + '"' +
        (v === selected ? ' aria-selected="true"' : "") + ">" + fmtTime(v, is12h()) + extra + "</button>";
    }
    return html + "</div>";
  }
  function renderTimes() {
    panel.className = "dtf-panel dtf-panel-time";
    panel.innerHTML = timesHtml();
  }
  // To the value, or the next quarter hour after it. Once the panel is on the page, so it has a height.
  function scrollTimes() {
    const list = panel.querySelector(".dtf-times");
    if (!list) return;
    const selected = hidden(openFor).value.slice(-5);
    const startMin = list.dataset.startMin === "" ? null : +list.dataset.startMin;
    const want = minutes(selected) !== null ? minutes(selected) : (startMin !== null ? startMin + 60 : 9 * 60);
    const target = panel.querySelector('[data-time="' + hhmmOf(Math.min(Math.ceil(want / 15) * 15, 23 * 60 + 45)) + '"]');
    if (target) {
      list.scrollTop = target.offsetTop - list.clientHeight / 2 + target.offsetHeight / 2;
      target.tabIndex = 0;
    }
  }

  function onPanelClick(e) {
    const f = openFor;
    if (!f) return;
    const nav = e.target.closest("[data-nav]");
    if (nav) {
      view = new Date(view.getFullYear(), view.getMonth() + +nav.dataset.nav, 1);
      renderCalendar();
      scrollTimes();
      return;
    }
    const moment = kindOf(f) === "moment";
    const at = moment ? hidden(f).value.slice(11, 16) || "09:00" : "";
    // A day of a day-with-time: the menu stays for the hour. All day has none, so it closes.
    const setDay = (iso) => {
      if (!moment) { setValue(f, iso); return close(true); }
      setValue(f, iso + "T" + at);
      if (allDay(f)) return close(true);
      const d = dateOf(iso);
      view = new Date(d.getFullYear(), d.getMonth(), 1);
      renderCalendar();
      scrollTimes();
    };
    if (e.target.closest("[data-no-year]")) {
      const y = noYear(f);
      y.disabled = !y.disabled;
      input(f).value = display(f, hidden(f).value);
      y.dispatchEvent(new Event("change", { bubbles: true }));
      return close(true);
    }
    const day = e.target.closest(".dtf-day");
    if (day && !day.disabled) {
      return setDay(day.dataset.iso);
    }
    const pick = e.target.closest("[data-pick]");
    if (pick) {
      const v = pick.dataset.pick === "today" ? isoOf(new Date()) : "";
      if (v && withinBounds(f, v)) return setDay(v);
      if (!v) setValue(f, v);
      return close(true);
    }
    const t = e.target.closest(".dtf-opt");
    if (t) {
      setValue(f, moment ? (hidden(f).value.slice(0, 10) || isoOf(new Date())) + "T" + t.dataset.time : t.dataset.time);
      close(true);
    }
  }

  function onPanelKey(e) {
    // Tab leaves through the field, so the browser moves on to the next one (the panel lives outside the modal).
    if (e.key === "Tab") return close(true);
    const day = e.target.closest && e.target.closest(".dtf-day");
    if (day) {
      const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
      const monthStep = { PageUp: -1, PageDown: 1 }[e.key];
      if (step || monthStep) {
        e.preventDefault();
        const d = dateOf(day.dataset.iso);
        const next = step
          ? new Date(d.getFullYear(), d.getMonth(), d.getDate() + step)
          : new Date(d.getFullYear(), d.getMonth() + monthStep, Math.min(d.getDate(), 28));
        if (next.getMonth() !== view.getMonth() || next.getFullYear() !== view.getFullYear()) {
          view = new Date(next.getFullYear(), next.getMonth(), 1);
          renderCalendar();
          scrollTimes();
        }
        const b = panel.querySelector('[data-iso="' + isoOf(next) + '"]');
        if (b) b.focus();
      }
      return;
    }
    const t = e.target.closest && e.target.closest(".dtf-opt");
    if (t && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault();
      const n = e.key === "ArrowDown" ? t.nextElementSibling : t.previousElementSibling;
      if (n) n.focus();
    } else if (t && (e.key === "Home" || e.key === "End")) {
      e.preventDefault();
      const all = t.parentElement.querySelectorAll(".dtf-opt");
      (e.key === "Home" ? all[0] : all[all.length - 1]).focus();
    }
  }

  // ---- wiring -----------------------------------------------------------
  document.addEventListener("click", (e) => {
    const btn = e.target.closest && e.target.closest(".dtf-btn");
    if (btn) {
      e.preventDefault();
      const f = btn.closest(FIELD);
      commit(f);
      open(f);
      return;
    }
    // The box is read-only: a click on it opens its menu.
    const box = e.target.closest && e.target.closest(".dtf-input");
    if (box && box.readOnly) open(box.closest(FIELD));
  });
  document.addEventListener("focusout", (e) => {
    const box = e.target;
    if (!box.classList || !box.classList.contains("dtf-input")) return;
    const f = box.closest(FIELD);
    // Moving into the open dropdown isn't leaving the field.
    if (panel && e.relatedTarget && panel.contains(e.relatedTarget)) return;
    commit(f);
  });
  document.addEventListener("keydown", (e) => {
    const box = e.target;
    if (!box.classList || !box.classList.contains("dtf-input")) return;
    const f = box.closest(FIELD);
    if (box.readOnly && (e.key === "Enter" || e.key === " " || e.key === "ArrowDown")) {
      e.preventDefault(); // the keyboard opens the menu; its arrows, Enter, Esc and Today work inside it
      open(f);
      const target = panel && panel.querySelector(".dtf-day.is-selected, .dtf-day.is-today, .dtf-opt.is-selected, .dtf-opt[tabindex='0']");
      if (target) target.focus();
    } else if (box.readOnly && (e.key === "Backspace" || e.key === "Delete") && !f.hasAttribute("data-dtf-required")) {
      e.preventDefault(); // empties the day, as the menu's Clear does
      setValue(f, "");
    } else if (e.key === "Enter") {
      e.preventDefault(); // commit the typing, don't submit the form
      commit(f);
      close(false);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      commit(f);
      open(f);
      const target = panel.querySelector(".dtf-day.is-selected, .dtf-day.is-today, .dtf-opt.is-selected, .dtf-opt[tabindex='0']");
      if (target) target.focus();
    }
  });
  document.addEventListener("input", (e) => {
    if (e.target.classList && e.target.classList.contains("dtf-input")) e.target.closest(FIELD).classList.remove("is-invalid");
  });
  document.addEventListener("change", (e) => {
    const box = e.target;
    const range = box.closest && box.closest(".dtr-allday") && box.closest("[data-dtr]");
    if (range) setAllDay(range, box.checked);
  });
  // A required date that's still empty (or a box with unparsed typing)
  // blocks the submit before any other handler sees it.
  document.addEventListener(
    "submit",
    (e) => {
      const form = e.target;
      if (!(form instanceof HTMLFormElement)) return;
      let bad = null;
      form.querySelectorAll(".dtf").forEach((f) => {
        if (!commit(f, true) && !bad) bad = f;
      });
      if (bad) {
        e.preventDefault();
        e.stopImmediatePropagation();
        input(bad).focus();
      }
    },
    true
  );

  // ---- the elements -----------------------------------------------------
  class Field extends cd.Element {
    build() {
      const kind = this.kind;
      const label = this.getAttribute("label") || (kind === "time" ? tr("Time") : tr("Date"));
      const yearless = this.getAttribute("no-year") ? h("input", { type: "hidden", class: "dtf-no-year", name: this.getAttribute("no-year"), value: "1", form: this.getAttribute("form") }) : null;
      if (yearless) yearless.disabled = !this.flag("year-unknown");
      const value = this.clean(this.given == null ? this.getAttribute("value") : this.given);
      this.classList.add("dtf", "dtf-" + kind);
      if (this.flag("compact")) this.classList.add("dtf--compact");
      this.dataset.dtf = kind;
      if (this.flag("short")) this.dataset.dtfShort = "";
      if (this.flag("required")) this.dataset.dtfRequired = "";
      if (this.getAttribute("min")) this.dataset.dtfMin = this.getAttribute("min");
      if (this.getAttribute("max")) this.dataset.dtfMax = this.getAttribute("max");
      if (this.getAttribute("part")) this.dataset.dtrRole = this.getAttribute("part");
      ["label", "value", "compact", "short", "required", "min", "max", "part", "kind", "no-year", "year-unknown"].forEach((k) => this.removeAttribute(k));
      const real = h("input", { type: "hidden", class: "dtf-value" });
      this.passTo(real, Object.keys(this.dataset).filter((k) => k.startsWith("dt")).map((k) => "data-" + k.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())));
      real.value = value;
      real.setAttribute("value", value);
      this.replaceChildren(h("input", { type: "text", class: "dtf-input", value: display(this, value), readonly: "", inputmode: "none", autocomplete: "off", spellcheck: "false", "aria-label": label, "aria-haspopup": kind === "time" ? "listbox" : "dialog" }),
        h("button", { type: "button", class: "dtf-btn", tabindex: "-1", "aria-label": tr("Choose %(a)s", { a: label.toLowerCase() }), "aria-haspopup": kind === "time" ? "listbox" : "dialog" }, icon("chevron-down")), real, yearless || "");
      input(this).value = display(this, value);
    }
    clean(v) {
      v = String(v || "");
      if (this.kind === "date") return v.slice(0, 10);
      if (this.kind === "moment") return v.length < 10 ? "" : v.length > 11 ? v.slice(0, 16).replace(" ", "T") : v.slice(0, 10) + "T00:00";
      return v.includes("T") ? v.slice(11, 16) : v.includes(":") ? v.slice(0, 5) : "";
    }
    get value() { return this.cdReady ? hidden(this).value : this.given || ""; }
    set value(v) { if (this.cdReady) setValue(this, this.clean(v), false, true); else this.given = v; }
    // Back to an earlier value, with everything that moved along with it.
    restore(v) { setValue(this, this.clean(v)); }
    // The real input a form sends.
    get input() { return hidden(this); }
    focus() { input(this).focus(); }
    open(typing) { if (openFor !== this) open(this, typing); }
  }
  cd.define("date-field", class extends Field { get kind() { return "date"; } });
  cd.define("time-field", class extends Field { get kind() { return "time"; } });
  cd.define("date-time-field", class extends Field { get kind() { return "moment"; } });

  cd.dates = { parseDate, parseTime, parseMoment, fmtDay, fmtDate, fmtShort: fmtDateShort, fmtLong, fmtMonth, monthName, dayOf, fmtTime: (hhmm) => fmtTime(hhmm, is12h()), iso: isoOf };
})();
