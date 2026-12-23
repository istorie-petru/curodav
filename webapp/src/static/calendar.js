
(function () {
  const grid = document.querySelector(".time-col");
  if (!grid) return;

  const PX_PER_HOUR = Number(document.body.dataset.pxPerHour || 48);
  const SNAP_MINUTES = 15;
  const SNAP_PX = (PX_PER_HOUR / 60) * SNAP_MINUTES;
  // "Hide sleep hours in Planner" (static/sleep_collapse.js, Week view
  // only -- undefined on Day, where both fall back to the plain 24h
  // behavior this file always had). DAY_HEIGHT_PX shrinks to match the
  // grid's own collapsed height so drag clamping can't push an event past
  // the bottom of the now-shorter column; toRealMin converts a final
  // pixel-derived minutes value back to the real clock time it represents
  // before it's saved -- see that file's own header comment for why this
  // is necessary, not optional, once a window's been collapsed out.
  const DAY_HEIGHT_PX = window.CCSleepCollapse ? window.CCSleepCollapse.dayHeightPx(PX_PER_HOUR) : 24 * PX_PER_HOUR;
  const toRealMin = window.CCSleepCollapse ? window.CCSleepCollapse.toReal : (m) => m;
  const CLICK_THRESHOLD_PX = 4;
  const HOLD_MS = 250; // touch: hold this long before a move starts
  const HOLD_SLOP_PX = 8; // touch: finger travel that counts as a scroll, not a hold

  function snap(px) {
    return Math.round(px / SNAP_PX) * SNAP_PX;
  }

  function minutesToHHMMSS(totalMinutes) {
    totalMinutes = Math.max(0, Math.min(24 * 60 - 1, totalMinutes));
    const h = Math.floor(totalMinutes / 60);
    const m = totalMinutes % 60;
    return String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0") + ":00";
  }

  function setupEvent(el) {
    const handle = el.querySelector(".te-resize-handle");
    let mode = null; // "move" | "resize"
    let startX = 0;
    let startY = 0;
    let origTop = 0;
    let origHeight = 0;
    let currentCol = el.closest(".time-col");
    let startCol = currentCol; // the column to revert to if the save fails
    let dragged = false;
    let dropAllDayCol = null; // set while hovering an .allday-col mid-move (slice 4)

    function begin(e, isResize) {
      mode = isResize ? "resize" : "move";
      dragged = false;
      dropAllDayCol = null;
      startX = e.clientX;
      startY = e.clientY;
      origTop = parseFloat(el.style.top) || 0;
      origHeight = parseFloat(el.style.height) || SNAP_PX;
      currentCol = el.closest(".time-col");
      startCol = currentCol;
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", end);
    }

    function move(e) {
      if (!mode) return;
      const dx = e.clientX - startX;
      const dy = e.clientY - startY;
      if (!dragged && (Math.abs(dx) > CLICK_THRESHOLD_PX || Math.abs(dy) > CLICK_THRESHOLD_PX)) {
        dragged = true;
        el.classList.add("dragging");
      }
      if (!dragged) return;

      if (mode === "move") {
        // Slice 4: check the all-day row FIRST -- if the pointer (not the
        // dragged element's own clamped-to-column box, which can never
        // reach up there) is over an `.allday-col`, this drag is a
        // cross-boundary move-to-all-day candidate. Skip the normal
        // top/column tracking entirely while hovering it (see this file's
        // own header comment for why) and just track which column would
        // receive the drop.
        const alldayCols = Array.from(document.querySelectorAll(".allday-col"));
        let hoverAllDay = null;
        for (const c of alldayCols) {
          const r = c.getBoundingClientRect();
          if (e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom) {
            hoverAllDay = c;
            break;
          }
        }
        alldayCols.forEach((c) => c.classList.toggle("drop-hover", c === hoverAllDay));
        if (hoverAllDay) {
          dropAllDayCol = hoverAllDay;
          document.querySelectorAll(".time-col.drop-hover").forEach((c) => c.classList.remove("drop-hover"));
          return;
        }
        dropAllDayCol = null;

        let newTop = snap(origTop + dy);
        newTop = Math.max(0, Math.min(DAY_HEIGHT_PX - origHeight, newTop));
        el.style.top = newTop + "px";

        // Which column is the *cursor* over -- NOT the dragged element's
        // own bounding box. `el.style.left`/`width` are percentages set
        // once at render time and this code never touches them, so the
        // element's on-screen horizontal position never actually changes
        // during the drag; checking against its own rect meant this could
        // never detect a column change at all (confirmed live: dragging
        // across columns produced zero drop-hover highlights, ever). Using
        // the real mouse X against each column's rect is what the block
        // visually "snapping" into a new column on crossing its boundary
        // actually requires.
        const cols = Array.from(document.querySelectorAll(".time-col"));
        let hoverCol = currentCol;
        for (const col of cols) {
          const r = col.getBoundingClientRect();
          if (e.clientX >= r.left && e.clientX <= r.right) {
            hoverCol = col;
            break;
          }
        }
        cols.forEach((c) => c.classList.toggle("drop-hover", c === hoverCol && c !== currentCol));
        if (hoverCol !== currentCol) {
          hoverCol.appendChild(el);
          currentCol = hoverCol;
        }
      } else {
        let newHeight = snap(origHeight + dy);
        newHeight = Math.max(SNAP_PX, Math.min(DAY_HEIGHT_PX - origTop, newHeight));
        el.style.height = newHeight + "px";
      }
      // Its time reads as it moves, to the quarter hour.
      const when = el.querySelector(".te-time");
      if (when) {
        const t = parseFloat(el.style.top) || 0, hgt = parseFloat(el.style.height) || SNAP_PX;
        when.textContent = `${hhmm(toRealMin(Math.round((t / PX_PER_HOUR) * 60)))}–${hhmm(toRealMin(Math.round(((t + hgt) / PX_PER_HOUR) * 60)))}`;
      }
    }

    function end(e) {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", end);
      if (!mode) return;
      const wasResize = mode === "resize";
      mode = null;
      el.classList.remove("dragging");
      document.querySelectorAll(".time-col.drop-hover").forEach((c) => c.classList.remove("drop-hover"));
      document.querySelectorAll(".allday-col.drop-hover").forEach((c) => c.classList.remove("drop-hover"));
      if (!dragged) return; // was a click -- let the href navigate normally

      // Slice 4: dropped on the all-day row instead of a time slot -- flip
      // to all_day, drop the time-of-day, reuse the same reschedule
      // endpoint (its own comment covers the new optional `all_day` field).
      // Never reached for a resize (dropAllDayCol is only ever set inside
      // the mode === "move" branch of move() above).
      if (!wasResize && dropAllDayCol && el.dataset.occurrence) {
        dropAllDayCol = null;
        el.style.top = origTop + "px";
        el.style.height = origHeight + "px";
        if (currentCol !== startCol) startCol.appendChild(el);
        cd.toast({ message: "A repeating event cannot be dragged to all day. Open it to edit.", variant: "error" });
        return;
      }
      if (!wasResize && dropAllDayCol) {
        // Week's `.allday-col` carries its own `data-date`; Day's doesn't
        // (there's only ever one column, so no per-column date to disambiguate)
        // -- fall back to the time-col the event started in, which is
        // necessarily the same day on a single-day Day view.
        const day = dropAllDayCol.dataset.date || (startCol && startCol.dataset.date);
        dropAllDayCol = null;
        if (day) {
          const uid = el.dataset.uid;
          fetch(`/events/${uid}/reschedule`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ start_at: `${day}T00:00:00`, end_at: null, all_day: true }),
          }).then((resp) => {
            if (!resp.ok) throw new Error("reschedule failed");
            window.ccApi.dispatchChange({ type: "event", action: "move", uid: uid });
          }).catch(() => {
            el.style.top = origTop + "px";
            el.style.height = origHeight + "px";
            cd.toast({ message: "Could not save that move. Reverted.", variant: "error" });
          });
          return;
        }
        // No date to attribute the drop to (shouldn't happen given the
        // startCol fallback above, but fall through to the normal timed
        // reschedule below rather than silently drop the move) --
        // `top`/`height`/`currentCol` are still whatever they last were
        // before the all-day-row hover branch in move() took over.
      }

      const top = parseFloat(el.style.top) || 0;
      const height = parseFloat(el.style.height) || SNAP_PX;
      const startMin = toRealMin(Math.round((top / PX_PER_HOUR) * 60));
      const endMin = toRealMin(Math.round(((top + height) / PX_PER_HOUR) * 60));
      const day = currentCol.dataset.date;
      const uid = el.dataset.uid;
      const droppedCol = currentCol;

      // Sleep Time / Leisure Time warning (static/time_blocks.js) -- purely
      // advisory, fired alongside the save below rather than gating it; a
      // no-op if the page has no configured blocks or the script didn't load.
      if (window.ccTimeBlocks) window.ccTimeBlocks.warnIfOverlapping(day, startMin, endMin);

      // Optimistic during the drag itself, same as Kanban's drag-and-drop
      // (tasks_board.js) -- the position on screen is already correct the
      // instant the pointer is released (that's what the whole drag was
      // doing), so there's no visible flash waiting on the network before
      // the block appears to land. On success, though, dispatch the
      // app-wide change event instead of patching this one element by
      // hand: async_calendar.js's listener re-fetches the whole
      // #week-grid/#day-grid region, which re-runs grid_layout.layout_day
      // server-side and so fixes up `left_pct`/`width_pct` for every event
      // in the column -- not just this one's label -- covering both the
      // dragged event and whatever it used to (or now does) overlap with.
      // Only revert (back to the exact day/top/height this drag started
      // from) and reload on an actual failure, so the one case that still
      // does a full reload is also the one case where the user needs to
      // see the server's real, authoritative state rather than trust the
      // optimistic guess.
      const startAt = `${day}T${minutesToHHMMSS(startMin)}`;
      const endAt = `${day}T${minutesToHHMMSS(endMin)}`;
      const occurrence = el.dataset.occurrence;
      // A repeating event moves only the occurrence that was dragged; the toast offers the later ones too.
      const request = occurrence
        ? fetch(`/events/${uid}/occurrences/move`, {
            method: "POST",
            headers: { "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" },
            body: new URLSearchParams({ occurrence_date: occurrence, start_at: startAt, end_at: endAt }),
          })
        : fetch(`/events/${uid}/reschedule`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ start_at: startAt, end_at: endAt }),
          });
      request.then((resp) => {
        if (!resp.ok) throw new Error("reschedule failed");
        window.ccApi.dispatchChange({ type: "event", action: "move", uid: uid });
        if (!el.dataset.series) return;
        // A repeating event moves only the occurrence that was dragged; the toast offers the later ones too.
        const fromStart = el.dataset.start;
        cd.toast({
          message: "Moved this event only.",
          actionLabel: t("Move all future ones"),
          duration: 10000,
          onAction: () => {
            fetch(`/events/${uid}/move-following`, {
              method: "POST",
              headers: { "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" },
              body: new URLSearchParams({ from_start: fromStart, start_at: startAt }),
            }).then((r) => {
              if (!r.ok) throw new Error(r.status);
              window.ccApi.dispatchChange({ type: "event", action: "move", uid: uid });
              cd.toast({ message: window.t("Moved this and all future events.") });
            }).catch(() => cd.toast({ message: window.t("Could not move the later events"), variant: "error" }));
          },
        });
      }).catch(() => {
        el.style.top = origTop + "px";
        el.style.height = origHeight + "px";
        if (droppedCol !== startCol) startCol.appendChild(el);
        currentCol = startCol;
        cd.toast({ message: "Could not save that move. Reverted.", variant: "error" });
      });
    }

    // Touch: a short hold (HOLD_MS) arms the move so a swipe over an event
    // still scrolls the grid; after arming, touchmove is cancelled so the
    // finger drags the block instead.
    let holdTimer = null;
    let armed = false;
    function cancelHold() {
      clearTimeout(holdTimer);
      holdTimer = null;
      document.removeEventListener("pointermove", holdMove);
      document.removeEventListener("pointerup", cancelHold);
      document.removeEventListener("pointercancel", cancelHold);
    }
    let holdX = 0;
    let holdY = 0;
    function holdMove(e) {
      if (Math.abs(e.clientX - holdX) > HOLD_SLOP_PX || Math.abs(e.clientY - holdY) > HOLD_SLOP_PX) cancelHold();
    }
    el.addEventListener("touchmove", (e) => {
      if (armed && e.cancelable) e.preventDefault();
    }, { passive: false });
    el.addEventListener("pointerup", () => { armed = false; });
    el.addEventListener("pointercancel", () => { armed = false; });
    el.setAttribute("data-cd-hold", ""); // a hold is this drag, not the right click menu (ui/kit/context.js)

    el.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      if (e.pointerType === "touch") {
        holdX = e.clientX;
        holdY = e.clientY;
        const isResize = handle && e.target === handle;
        document.addEventListener("pointermove", holdMove);
        document.addEventListener("pointerup", cancelHold);
        document.addEventListener("pointercancel", cancelHold);
        holdTimer = setTimeout(() => {
          cancelHold();
          armed = true;
          if (navigator.vibrate) navigator.vibrate(10);
          el.classList.add("dragging");
          begin({ clientX: holdX, clientY: holdY }, isResize);
        }, HOLD_MS);
        return;
      }
      e.preventDefault(); // stop native text-selection/link-drag ghost while dragging
      begin(e, handle && e.target === handle);
    });
    el.addEventListener("click", (e) => {
      if (dragged) {
        e.preventDefault();
        dragged = false;
      }
    });
  }

  // init() is re-invocable: async_calendar.js re-runs it after swapping in
  // a fresh #week-grid region (async-CRUD, features/async-crud.md) so the
  // newly-rendered event blocks and create-cols get bound again. It must
  // only ever run over fresh DOM (the region swap guarantees that) --
  // running it twice on the same elements would double-attach handlers.
  function init() {
    document.querySelectorAll(".time-event").forEach(setupEvent);
    document.querySelectorAll(".time-alloc").forEach(setupAlloc);
    document.querySelectorAll(".calendar-create-col").forEach(setupCreateCol);
    fitAllocLabels();
    setupPanel();
  }

  // Live edits (István 2026-12-22): a window's changes wait for Done, but the grid behind follows each one at once, a time's hours
  // and kind, an event's hours and title. Closing without saving draws the grid again from what is saved.
  const toGridMin = window.CCSleepCollapse && window.CCSleepCollapse.toGrid ? window.CCSleepCollapse.toGrid : (m) => m;
  const minOf = (hm) => { const m = /(\d{1,2}):(\d{2})\s*$/.exec(hm || ""); return m ? Number(m[1]) * 60 + Number(m[2]) : null; };
  const shortHour = (hm) => { const [h, m] = hm.split(":"); return String(Number(h)) + (m === "00" ? "" : ":" + m); };
  let previewed = false;
  // dynamic_styles.js draws data-style again when the element moves to another column: keep it in step with what is shown.
  function restyle(el) {
    if (el.dataset.style == null) return;
    el.dataset.style = ["top", "height", "left", "width"].filter((k) => el.style[k]).map((k) => `${k}:${el.style[k]}`).join("; ") + ";";
  }
  function place(el, startMin, endMin) {
    if (startMin == null || endMin == null || endMin <= startMin) return false;
    const top = (toGridMin(startMin) / 60) * PX_PER_HOUR;
    el.style.top = top + "px";
    el.style.height = Math.max(SNAP_PX, (toGridMin(endMin) / 60) * PX_PER_HOUR - top) + "px";
    restyle(el);
    return true;
  }
  // A day of a rule (its address has /rule/) dragged changes that day only: a toast says so and offers the rule itself, as its
  // window's save does (routers/time_allocations.py, István 2026-12-22: the window carries no line about it).
  function dayOnly(url) {
    const m = /\/calendar\/time\/rule\/([^/]+)\/[^/]+/.exec(url || "");
    if (!m) return;
    cd.toast({ message: window.t("Changed for this day only"), actionLabel: window.t("Change the rule"), duration: 8000,
      onAction: () => cd.window.open("/settings/time-blocks/" + m[1] + "/edit") });
  }
  function previewTime(form) {
    const el = document.querySelector(`.time-alloc[data-url="${form.getAttribute("action").replace(/\/update$/, "")}"]`);
    if (!el) return;
    const data = new FormData(form);
    const start = data.get("start_time"), end = data.get("end_time"), kind = data.get("kind");
    if (place(el, minOf(start), minOf(end))) previewed = true;
    if (kind && !el.classList.contains("ta-" + kind)) {
      el.className = el.className.replace(/\bta-(work|leisure|sleep|transport)\b/, "ta-" + kind);
      previewed = true;
    }
    const cardTime = el.querySelector(".ta-card-time");
    if (cardTime && start && end) cardTime.textContent = shortHour(start) + "–" + shortHour(end);
    const label = el.querySelector(".ta-label .ta-name") || el.querySelector(".ta-label");
    if (label && start && end) label.textContent = label.textContent.replace(/\s\S+$/, " " + shortHour(start) + "–" + shortHour(end));
    if (label && kind) {
      const input = document.querySelector(`input[name="kind"][value="${kind}"][form="${form.id}"], #${form.id} input[name="kind"][value="${kind}"]`);
      const picked = input && input.closest("label");
      if (picked && picked.textContent.trim()) label.textContent = picked.textContent.trim() + " " + label.textContent.split(" ").pop();
    }
    fitAllocLabels();
  }
  function previewEvent(form) {
    const uid = (/\/events\/([^/?]+)/.exec(form.getAttribute("action")) || [])[1];
    const el = uid && document.querySelector(`.time-event[data-uid="${uid}"]`);
    if (!el) return;
    const data = new FormData(form);
    const start = data.get("start_at") || "", end = data.get("end_at") || "";
    // Another day on screen: the event goes to that day's column (off screen it stays put until the grid is drawn again).
    let col = el.closest(".time-col");
    const dayCol = document.querySelector(`#week-grid .time-col[data-date="${start.slice(0, 10)}"]`);
    if (dayCol && col && dayCol !== col) { el.style.left = "0"; el.style.width = "100%"; restyle(el); dayCol.appendChild(el); col = dayCol; }
    if (col && start.slice(0, 10) === col.dataset.date && place(el, minOf(start), minOf(end))) {
      const when = el.querySelector(".te-time");
      if (when) when.textContent = start.slice(11, 16) + (end ? "–" + end.slice(11, 16) : "");
      previewed = true;
    }
    // Its colour is its first tag's (db.annotate_item_colors), blue with none.
    if (form.querySelector('input[name="item_tags_field"]') || document.querySelector('input[name="item_tags_field"][form="event-form"]')) {
      const tags = data.getAll("item_tags").filter(Boolean).sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
      const box = tags.length && document.querySelector(`input[name="item_tags"][value="${CSS.escape(tags[0])}"]`);
      const pill = box && box.closest("label") && box.closest("label").querySelector("cd-pill[color]");
      const color = pill ? pill.getAttribute("color") : "blue";
      if (!el.classList.contains("cal-" + color)) {
        el.className = el.className.replace(/\bcal-[a-z]+\b/, "cal-" + color);
        previewed = true;
      }
    }
    const title = data.get("title");
    const name = el.querySelector(".te-name");
    if (title && name && name.textContent !== title) { name.textContent = title; previewed = true; }
  }
  document.addEventListener("change", (e) => {
    // A dropdown's boxes may float outside the form; they still name it.
    const owner = e.target.form && e.target.form.matches("#modal-overlay form[data-view-form]") ? e.target.form : null;
    const form = owner || (e.target.closest ? e.target.closest("#modal-overlay form[data-view-form]") : null);
    if (!form || !document.getElementById("week-grid")) return;
    if (form.id === "time-allocation-form") previewTime(form);
    else if (form.id === "event-form") previewEvent(form);
  });
  document.addEventListener("input", (e) => {
    const form = e.target.closest ? e.target.closest("#modal-overlay form#event-form[data-view-form]") : null;
    if (form && e.target.name === "title" && document.getElementById("week-grid")) previewEvent(form);
  });
  document.addEventListener("cc-modal-closed", () => {
    if (!previewed) return;
    previewed = false;
    if (window.ccApi && !window.ccApi.dispatchChange({ type: "time", action: "edit" })) window.location.reload();
  });

  // The right panel's tabs (All day, Time, Habits); the last one picked is kept in this browser.
  const PANEL_KEY = "cc.calendarPanelTab";
  function showPanel(name) {
    const panel = document.querySelector(".cal-panel");
    if (!panel) return;
    if (!panel.querySelector(`[data-cal-panel="${name}"]`)) name = "allday";
    panel.querySelectorAll("[data-cal-panel-tab]").forEach((tab) => {
      const on = tab.dataset.calPanelTab === name;
      tab.classList.toggle("active", on);
      tab.setAttribute("aria-selected", on ? "true" : "false");
    });
    panel.querySelectorAll("[data-cal-panel]").forEach((p) => {
      const on = p.dataset.calPanel === name;
      p.hidden = !on;
      p.classList.toggle("is-active", on);
    });
  }
  function setupPanel() {
    const panel = document.querySelector(".cal-panel");
    if (!panel) return;
    let saved = "allday";
    try { saved = localStorage.getItem(PANEL_KEY) || "allday"; } catch (e) { /* private mode */ }
    showPanel(saved);
    panel.querySelectorAll("[data-cal-panel-tab]").forEach((tab) => tab.addEventListener("click", () => {
      showPanel(tab.dataset.calPanelTab);
      try { localStorage.setItem(PANEL_KEY, tab.dataset.calPanelTab); } catch (e) { /* private mode */ }
    }));
    // Opening a row's window also shows its line in the grid for a moment.
    panel.querySelectorAll("[data-alloc-url]").forEach((row) => row.addEventListener("click", () => {
      document.querySelectorAll(`.time-alloc[data-url="${row.dataset.allocUrl}"]`).forEach((line) => {
        line.classList.remove("is-flash");
        void line.offsetWidth;
        line.classList.add("is-flash");
        line.scrollIntoView({ block: "nearest" });
      });
    }));
  }

  // An allocation's name shows only where it fits whole; otherwise the line
  // alone stays, its colour telling the kind (István 2026-12-22).
  function fitAllocLabels() {
    document.querySelectorAll(".time-alloc .ta-label").forEach((label) => {
      label.hidden = false;
      if (label.scrollWidth <= label.clientWidth + 1) return;
      label.hidden = true;
    });
  }
  let fitTimer = null;
  window.addEventListener("resize", () => { clearTimeout(fitTimer); fitTimer = setTimeout(fitAllocLabels, 150); });

  // ---------------------------------------------------------------- //
  // Time allocations (Work, Leisure, Sleep, Transport): a line on the
  // day's left edge, beside the events. A click opens it, a drag moves
  // it (across days too, 15-minute steps, its hours shown as it goes), either end stretches it. A rule's day that
  // is moved or stretched changes that day only (routers/time_allocations.py).
  // ---------------------------------------------------------------- //

  function hhmm(totalMinutes) {
    totalMinutes = Math.max(0, Math.min(24 * 60 - 1, totalMinutes));
    return String(Math.floor(totalMinutes / 60)).padStart(2, "0") + ":" + String(totalMinutes % 60).padStart(2, "0");
  }

  function post(url, fields) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" },
      body: new URLSearchParams(fields),
    }).then((resp) => {
      if (!resp.ok) throw new Error(String(resp.status));
      return resp;
    });
  }

  function setupAlloc(el) {
    const grips = el.querySelectorAll(".ta-resize");
    let mode = null;
    let startX = 0;
    let startY = 0;
    let origTop = 0;
    let origHeight = 0;
    let startCol = null;
    let col = null;
    let dragged = false;
    let holdTimer = null;
    let readout = null;

    // The hours it would take, shown beside the line while it moves.
    function showTimes() {
      const top = parseFloat(el.style.top) || 0;
      const height = parseFloat(el.style.height) || SNAP_PX;
      if (!readout) {
        readout = document.createElement("span");
        readout.className = "ta-readout";
        el.appendChild(readout);
      }
      readout.textContent = `${hhmm(toRealMin(Math.round((top / PX_PER_HOUR) * 60)))}–${hhmm(toRealMin(Math.round(((top + height) / PX_PER_HOUR) * 60)))}`;
    }

    function begin(e, resize) {
      mode = resize === "top" ? "resize-top" : resize ? "resize" : "move";
      dragged = false;
      startX = e.clientX;
      startY = e.clientY;
      origTop = parseFloat(el.style.top) || 0;
      origHeight = parseFloat(el.style.height) || SNAP_PX;
      startCol = col = el.closest(".time-col");
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", end);
    }
    function move(e) {
      if (!mode) return;
      const dy = e.clientY - startY;
      if (!dragged && Math.abs(dy) <= CLICK_THRESHOLD_PX && Math.abs(e.clientX - startX) <= CLICK_THRESHOLD_PX) return;
      dragged = true;
      window.__ccGridDragActive = true;
      el.classList.add("dragging");
      if (mode === "resize") {
        el.style.height = Math.max(SNAP_PX, Math.min(DAY_HEIGHT_PX - origTop, snap(origHeight + dy))) + "px";
        showTimes();
        return;
      }
      if (mode === "resize-top") {
        const bottom = origTop + origHeight;
        const top = Math.max(0, Math.min(bottom - SNAP_PX, snap(origTop + dy)));
        el.style.top = top + "px";
        el.style.height = bottom - top + "px";
        showTimes();
        return;
      }
      el.style.top = Math.max(0, Math.min(DAY_HEIGHT_PX - origHeight, snap(origTop + dy))) + "px";
      showTimes();
      for (const c of document.querySelectorAll(".time-col")) {
        const r = c.getBoundingClientRect();
        if (e.clientX >= r.left && e.clientX <= r.right && c !== col) {
          c.appendChild(el);
          col = c;
          break;
        }
      }
    }
    function end() {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", end);
      if (!mode) return;
      mode = null;
      el.classList.remove("dragging");
      if (readout) { readout.remove(); readout = null; }
      setTimeout(() => { window.__ccGridDragActive = false; }, 0);
      if (!dragged) { cd.window.open(el.dataset.url); return; } // a click opens it
      const top = parseFloat(el.style.top) || 0;
      const height = parseFloat(el.style.height) || SNAP_PX;
      const startMin = toRealMin(Math.round((top / PX_PER_HOUR) * 60));
      const endMin = toRealMin(Math.round(((top + height) / PX_PER_HOUR) * 60));
      post(el.dataset.url + "/move", { to_day: col.dataset.date, start_time: hhmm(startMin), end_time: hhmm(endMin) })
        .then(() => { window.ccApi.dispatchChange({ type: "event", action: "move", uid: "" }); dayOnly(el.dataset.url); })
        .catch(() => {
          el.style.top = origTop + "px";
          el.style.height = origHeight + "px";
          if (col !== startCol) startCol.appendChild(el);
          cd.toast({ message: window.t("Could not save that move. Reverted."), variant: "error" });
        });
    }
    function press(e, resize) {
      if (e.button !== 0) return;
      if (e.pointerType === "touch") {
        const at = { clientX: e.clientX, clientY: e.clientY };
        let held = false;
        clearTimeout(holdTimer);
        holdTimer = setTimeout(() => {
          held = true;
          if (navigator.vibrate) navigator.vibrate(10);
          begin(at, resize);
        }, HOLD_MS);
        const cancel = (up) => {
          clearTimeout(holdTimer);
          document.removeEventListener("pointerup", cancel);
          if (!held && !resize && up && Math.abs(up.clientY - at.clientY) < HOLD_SLOP_PX) cd.window.open(el.dataset.url); // a tap opens it
        };
        document.addEventListener("pointerup", cancel);
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      begin(e, resize);
    }
    el.setAttribute("data-cd-hold", "");
    el.addEventListener("pointerdown", (e) => {
      if (e.target.closest(".ta-resize")) return;
      press(e, false);
    });
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); cd.window.open(el.dataset.url); }
    });
    grips.forEach((grip) => grip.addEventListener("pointerdown", (e) => {
      e.stopPropagation();
      press(e, grip.classList.contains("ta-resize-top") ? "top" : true);
    }));
  }

  // A picked slot opens New event at once; its Type row turns it into New time (István 2026-12-22, static/entry_type.js).
  // The picked hours stay marked on the grid while the window is open and follow what it says: a block for an event, the
  // kind's line for time.
  let pending = null;
  function openNew(col, date, start, end) {
    if (!pending) { pending = document.createElement("div"); pending.className = "schedule-ghost is-pending"; }
    col.appendChild(pending);
    pending.className = "schedule-ghost is-pending";
    place(pending, minOf(start), minOf(end));
    pending.style.display = "block";
    cd.window.open(`/events/new?${new URLSearchParams({ date, start_time: start, end_time: end })}`);
  }
  function followNew(form) {
    if (!pending || !pending.isConnected) return;
    const data = new FormData(form);
    let day, start, end, kind = "";
    if (form.id === "time-form") {
      day = data.get("day"); start = data.get("start_time"); end = data.get("end_time"); kind = data.get("kind") || "";
      if (kind === "event") kind = "";
    } else {
      const a = data.get("start_at") || "", b = data.get("end_at") || "";
      day = a.slice(0, 10); start = a.slice(11, 16); end = b.slice(11, 16);
    }
    const col = day && document.querySelector(`#week-grid .time-col[data-date="${day}"]`);
    pending.style.display = col ? "block" : "none";
    if (!col) return;
    if (pending.parentNode !== col) col.appendChild(pending);
    pending.className = "schedule-ghost is-pending" + (kind ? " is-time ta-" + kind : "");
    place(pending, minOf(start), minOf(end));
  }
  const newForm = (el) => el && el.form && el.form.matches("#modal-overlay #event-form:not([data-view-form]), #modal-overlay #time-form") ? el.form : null;
  ["change", "input"].forEach((type) => document.addEventListener(type, (e) => { const f = newForm(e.target); if (f) followNew(f); }));
  // A Type swap draws the other window: follow it once it is in.
  document.addEventListener("cc-modal-content", () => { const f = document.querySelector("#modal-overlay #time-form, #modal-overlay #event-form:not([data-view-form])"); if (f) followNew(f); });
  document.addEventListener("cc-modal-closed", () => { if (pending) pending.remove(); });

  // Phone planner: the All day list is a sheet rising from the bottom bar (CSS hides the handle on desktop).
  function setSheet(open) {
    const panel = document.getElementById("unscheduled-panel");
    const handle = document.getElementById("planner-sheet-handle");
    if (panel) panel.classList.toggle("is-open", open);
    if (handle) handle.setAttribute("aria-expanded", open ? "true" : "false");
  }
  document.addEventListener("click", (e) => {
    const panel = document.getElementById("unscheduled-panel");
    if (!panel) return;
    if (e.target.closest("#planner-sheet-handle")) setSheet(!panel.classList.contains("is-open"));
    else if (e.target.closest("#planner-sheet-close")) setSheet(false);
    else if (panel.classList.contains("is-open") && !panel.contains(e.target)) setSheet(false);
  });

  // ---------------------------------------------------------------- //
  // Hover-preview + click / click-drag-release to CREATE a new event on
  // empty grid space -- same interaction as the Schedule grid
  // (static/schedule_grid.js), 30-minute snap here since this is a
  // general calendar rather than a class timetable. A plain click
  // previews/creates a 1-hour event; pressing and dragging before
  // releasing extends the ghost to a custom length. Releasing navigates
  // to the New Event form with date/start_time/end_time prefilled.
  // ---------------------------------------------------------------- //

  const CREATE_SNAP_MINUTES = 15; // the smallest unit in Plan and Week (István 2026-12-22); the grid still draws half hours
  const CREATE_SNAP_PX = (PX_PER_HOUR / 60) * CREATE_SNAP_MINUTES;
  let lastTap = null; // the last plain click on the hours, for a double click to make an event

  function snapCreate(px) {
    return Math.round(px / CREATE_SNAP_PX) * CREATE_SNAP_PX;
  }

  function minutesToHHMM(totalMinutes) {
    totalMinutes = Math.max(0, Math.min(24 * 60 - 1, totalMinutes));
    const h = Math.floor(totalMinutes / 60);
    const m = totalMinutes % 60;
    return String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0");
  }

  // (A `minutesToDisplayTime` 12-hour-format helper used to live here,
  // feeding the drag-resize handler's `.te-time` label patch below. That
  // patch is gone now -- a successful move/resize dispatches the app-wide
  // change event instead, so async_calendar.js's region refresh
  // re-renders the label server-side, honoring 12h/24h the same way the
  // rest of the page's `fmt_time` filter already does. Removed rather
  // than left dead.)

  // Deliberately NOT given `touch-action:none` the way .time-event/
  // .timeline-bar are -- those are small, unambiguous drag targets, but
  // this create-col *is* the day/week grid's own scrollable area. Forcing
  // touch-action:none here would trade away the ability to scroll the
  // grid by touch at all in exchange for drag-to-create, which is a worse
  // deal than what it replaces. A plain tap still creates a default
  // 1-hour event on touch (no ambiguity, so the browser never treats a
  // stationary tap as a scroll gesture) -- only the "drag to pick a
  // custom length" refinement stays mouse-only, since touch genuinely
  // can't do both a scroll and a drag-create on the same surface at once.
  function setupCreateCol(col) {
    const ghost = document.createElement("div");
    ghost.className = "schedule-ghost";
    ghost.style.display = "none";
    col.appendChild(ghost);

    let creating = false;
    let createStartPx = 0;

    function offsetY(e) {
      return e.clientY - col.getBoundingClientRect().top;
    }

    function showGhost(topPx, heightPx) {
      ghost.style.display = "block";
      ghost.style.top = topPx + "px";
      ghost.style.height = heightPx + "px";
    }

    // pointermove (not mousemove) doubles as both the hover-preview (fires
    // on mouse movement even with no button pressed -- touch has no such
    // phase, so touch simply never triggers this branch until a finger is
    // actually down, which is the correct touch behavior: no hover
    // preview, but the drag-to-create gesture below still works
    // identically once pressed) and the live drag-update while `creating`.
    col.addEventListener("pointermove", (e) => {
      if (window.__ccGridDragActive) {
        ghost.style.display = "none";
        return;
      }
      if (e.target !== col) {
        if (!creating) ghost.style.display = "none";
        return;
      }
      const raw = offsetY(e);
      if (creating) {
        const current = snapCreate(raw);
        const top = Math.min(createStartPx, current);
        const bottom = Math.max(createStartPx, current) + CREATE_SNAP_PX;
        showGhost(top, Math.max(CREATE_SNAP_PX, bottom - top));
      } else {
        let top = snapCreate(raw);
        top = Math.max(0, Math.min(DAY_HEIGHT_PX - CREATE_SNAP_PX, top));
        showGhost(top, CREATE_SNAP_PX);
      }
    });

    col.addEventListener("pointerleave", () => {
      if (!creating) ghost.style.display = "none";
    });

    col.addEventListener("pointerdown", (e) => {
      if (window.__ccGridDragActive || e.target !== col || e.button !== 0) return;
      creating = true;
      createStartPx = snapCreate(offsetY(e));
      showGhost(createStartPx, CREATE_SNAP_PX);
    });

    function finishCreate() {
      if (!creating) return;
      creating = false;
      const top = parseFloat(ghost.style.top) || 0;
      const height = parseFloat(ghost.style.height) || CREATE_SNAP_PX;
      ghost.style.display = "none";
      // A plain click makes nothing; a double click or a drag over the hours does (audit 2026-12-16, M3).
      if (height <= CREATE_SNAP_PX) {
        const now = Date.now();
        const again = lastTap && lastTap.col === col && Math.abs(lastTap.top - top) <= CREATE_SNAP_PX && now - lastTap.at < 450;
        lastTap = again ? null : { col, top, at: now };
        if (!again) return;
      }
      const startMin = toRealMin(Math.round((top / PX_PER_HOUR) * 60));
      const endMin = toRealMin(Math.round(((top + height) / PX_PER_HOUR) * 60));
      openNew(col, col.dataset.date, minutesToHHMM(startMin), minutesToHHMM(endMin));
    }

    col.addEventListener("pointerup", finishCreate);
    document.addEventListener("pointerup", () => {
      if (creating) finishCreate();
    });
    document.addEventListener("pointercancel", () => {
      creating = false;
      ghost.style.display = "none";
    });
  }

  init();
  window.CCWeekGrid = { init: init };
})();
