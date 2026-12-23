(function () {
  // Shared prev/next AJAX-nav wiring for a region that has `.cal-nav-prev`/
  // `.cal-nav-next` <a> links and a `#cal-nav-label` span in its page header
  // (calendar_fourweek.html / calendar_week.html). `refreshFn(dateVal)` must
  // return the same kind of promise `ccApi.refreshRegion` does, resolving
  // after the region's DOM has been swapped in for `dateVal`.
  //
  // The plain <a href> on each link stays the real, bookmarkable URL (also
  // this function's no-JS fallback and its own failure fallback) --
  // clicking just intercepts it into a region-fragment fetch instead of a
  // full page load. After a swap, the freshly-rendered region's own
  // data-label-text/data-prev/data-next (set server-side, same request-
  // scoped `label_text`/`prev_*`/`next_*` values the full page would have
  // used) drive the visible label and the two links' *next* href -- no
  // second round-trip needed to know what "the week after this one" is.
  // `history.pushState` keeps the URL bar (and therefore bookmarks) in
  // sync; the `popstate` listener makes the browser's own Back/Forward
  // buttons drive the same fetch-and-swap instead of just changing the
  // address bar with nothing on screen reacting to it.
  function bindCalNav(gridId, pageBase, refreshFn) {
    var prevLink = document.querySelector(".cal-nav-prev");
    var nextLink = document.querySelector(".cal-nav-next");
    var labelEl = document.getElementById("cal-nav-label");
    var todayLink = document.querySelector("[data-header-today]");
    if (!prevLink && !nextLink) return;

    // Today is dimmed while now is on screen: Plan has it as its first day, Week and 4 weeks anywhere in it.
    function localToday() {
      var d = new Date();
      return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    }
    function markToday() {
      var gridEl = document.getElementById(gridId);
      if (!todayLink || !gridEl) return;
      var iso = localToday();
      var plan = gridEl.dataset.step === "1";
      var first = gridEl.querySelector("[data-date]");
      var shown = plan ? !!(first && first.dataset.date === iso) : !!gridEl.querySelector('[data-date="' + iso + '"]');
      todayLink.classList.toggle("is-current", shown);
      if (shown) todayLink.setAttribute("aria-current", "date"); else todayLink.removeAttribute("aria-current");
    }

    function applyDataset() {
      var gridEl = document.getElementById(gridId);
      if (!gridEl) return;
      var lq = gridEl.dataset.label ? "&label=" + encodeURIComponent(gridEl.dataset.label) : "";
      if (prevLink && gridEl.dataset.prev) prevLink.href = pageBase + "?date_=" + gridEl.dataset.prev + lq;
      if (nextLink && gridEl.dataset.next) nextLink.href = pageBase + "?date_=" + gridEl.dataset.next + lq;
      if (labelEl && gridEl.dataset.labelText) {
        var longEl = labelEl.querySelector(".cal-nav-long");
        var shortEl = labelEl.querySelector(".cal-nav-short");
        if (longEl && shortEl) {
          longEl.textContent = gridEl.dataset.labelText;
          shortEl.textContent = gridEl.dataset.labelShort || gridEl.dataset.labelText;
        } else {
          labelEl.textContent = gridEl.dataset.labelText;
        }
        document.title = gridEl.dataset.labelText + " - Calendar";
      }
    }

    // Paging steps the grid's data-step days: 7 in Week, 1 in Plan. Clicking again before the fetch lands steps from the
    // requested date, not from the stale link href, and an older response never overwrites a newer one.
    var gridStart = document.getElementById(gridId);
    var requested = gridStart ? gridStart.dataset.date || "" : "";
    var step = gridStart ? parseInt(gridStart.dataset.step || "7", 10) : 7;
    var seq = 0;
    function shifted(days) {
      var base = requested ? new Date(requested + "T00:00:00Z") : new Date();
      base.setUTCDate(base.getUTCDate() + days);
      return base.toISOString().slice(0, 10);
    }

    var afterGo = null;
    function goToday() {
      afterGo = function () { if (window.CCCalendarNow) window.CCCalendarNow.scrollToNow(); };
      go(localToday(), true);
    }
    function go(dateVal, push) {
      requested = dateVal;
      var mine = ++seq;
      refreshFn(dateVal)
        .then(function () {
          if (mine !== seq) return;
          applyDataset();
          markToday();
          if (afterGo) { afterGo(); afterGo = null; }
          if (push) {
            var gridEl = document.getElementById(gridId);
            var lq = gridEl && gridEl.dataset.label ? "&label=" + encodeURIComponent(gridEl.dataset.label) : "";
            window.history.pushState({ calNavDate: dateVal }, "", pageBase + "?date_=" + dateVal + lq);
          }
        })
        .catch(function () {
          // Same "converge to server truth" fallback every other refresh
          // failure in this file already takes -- a real navigation always
          // gets the user to a correct page even if the AJAX path failed.
          window.location.href = pageBase + "?date_=" + dateVal;
        });
    }

    if (prevLink) {
      prevLink.addEventListener("click", function (e) {
        e.preventDefault();
        go(shifted(-step), true);
      });
    }
    if (nextLink) {
      nextLink.addEventListener("click", function (e) {
        e.preventDefault();
        go(shifted(step), true);
      });
    }
    if (todayLink) {
      todayLink.addEventListener("click", function (e) {
        e.preventDefault();
        goToday();
      });
    }
    // T goes to today, as the button does, when no box has the focus and no window is open.
    document.addEventListener("keydown", function (e) {
      if (e.key !== "t" && e.key !== "T") return;
      if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
      var t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      if (window.cd && cd.window && cd.window.isOpen()) return;
      if (!todayLink) return;
      e.preventDefault();
      goToday();
    });
    markToday();
    window.addEventListener("popstate", function () {
      var params = new URLSearchParams(window.location.search);
      go(params.get("date_") || "", false);
    });
  }

  var regionEl = document.getElementById("month-grid");
  if (regionEl) {
    var regionUrl =
      "/calendar/regions?region=month&year=" +
      encodeURIComponent(regionEl.dataset.year || "") +
      "&month=" +
      encodeURIComponent(regionEl.dataset.month || "");
    var label = regionEl.dataset.label || "";
    if (label) regionUrl += "&label=" + encodeURIComponent(label);

    function refreshMonth() {
      return window.ccApi.refreshRegion(regionUrl, "month-grid").then(function () {
        regionEl = document.getElementById("month-grid");
        // Re-bind the freshly-rendered grid's interactions -- the month
        // drag/create scripts bind per-element at load, so a swapped-in
        // region needs their init re-run. Both are idempotent over fresh
        // DOM (they re-query their own collections each call).
        if (window.CCMonthGridCreate) window.CCMonthGridCreate.init();
        if (window.CCMonthGridDrag) window.CCMonthGridDrag.init();
      });
    }
  }

  var fourweekEl = document.getElementById("fourweek-grid");
  if (fourweekEl) {
    // `dateVal`: optional override for a prev/next nav fetch (bindCalNav
    // below) -- defaults to the region's own current data-date, same as
    // before this param existed, for the mutation-refresh call site
    // (cc-entity-changed listener at the bottom of this file).
    function refreshFourweek(dateVal) {
      var d = dateVal != null ? dateVal : fourweekEl.dataset.date || "";
      var url = "/calendar/regions?region=fourweek&date_=" + encodeURIComponent(d);
      if (fourweekEl.dataset.label) url += "&label=" + encodeURIComponent(fourweekEl.dataset.label);
      return window.ccApi.refreshRegion(url, "fourweek-grid").then(function () {
        fourweekEl = document.getElementById("fourweek-grid");
        // Same create/drag scripts as Month re-bind here -- they query by
        // class name only (.month-day-cell, .month-event-item[data-uid]),
        // never by a container id, so they work unmodified on this grid.
        if (window.CCMonthGridCreate) window.CCMonthGridCreate.init();
        if (window.CCMonthGridDrag) window.CCMonthGridDrag.init();
      });
    }
    bindCalNav("fourweek-grid", "/calendar/fourweek", refreshFourweek);
  }

  var weekEl = document.getElementById("week-grid");
  if (weekEl) {
    // `dateVal`: optional override for a prev/next nav fetch (bindCalNav
    // below) -- defaults to the region's own current data-date, same as
    // before this param existed, for the mutation-refresh call site
    // (cc-entity-changed listener at the bottom of this file). Kept the
    // scroll-preserve behavior for a nav call too, not just a mutation
    // refresh -- carrying the same time-of-day scroll position over when
    // paging to a different week is a reasonable "stay where I was
    // looking" default, not just an artifact of this being one function.
    function refreshWeek(dateVal) {
      var d = dateVal != null ? dateVal : weekEl.dataset.date || "";
      var url = "/calendar/regions?region=" + (weekEl.dataset.step === "1" ? "plan" : "week") + "&date_=" + encodeURIComponent(d);
      if (weekEl.dataset.label) url += "&label=" + encodeURIComponent(weekEl.dataset.label);
      // `refreshRegion` does `current.replaceWith(fragment)` -- a wholesale
      // node swap of #week-grid. `.time-grid-wrap` (the actual
      // `overflow-y:auto` scroll container, style.css) is a child of that
      // swapped element, so the fresh node starts at `scrollTop: 0`,
      // discarding whatever position the user had scrolled to. Capture it
      // before the swap and restore it on the new node after.
      var oldScroller = weekEl.querySelector(".time-grid-wrap");
      var scrollTop = oldScroller ? oldScroller.scrollTop : null;
      return window.ccApi.refreshRegion(url, "week-grid").then(function () {
        weekEl = document.getElementById("week-grid");
        if (scrollTop !== null && weekEl) {
          var newScroller = weekEl.querySelector(".time-grid-wrap");
          if (newScroller) newScroller.scrollTop = scrollTop;
        }
        // Re-bind the swapped-in grid: events, time allocations and drag-to-create (calendar.js). Each re-queries its own elements.
        if (window.CCWeekGrid) window.CCWeekGrid.init();
        if (window.CCWeekAllDayDrag) window.CCWeekAllDayDrag.init();
      });
    }
    bindCalNav("week-grid", weekEl.dataset.base || "/calendar/week", refreshWeek);
  }

  // A month/4-week/week/day page re-renders on task changes too (a due-date
  // drag is a task's scheduling, and a task ticked inside a time allocation dispatches type "task").
  // Any other change saved from a window on this page (a time block, a holiday) refreshes the grid the same way.
  window.ccPageRefresh = function () {
    var refresher = regionEl ? refreshMonth : fourweekEl ? refreshFourweek : weekEl ? refreshWeek : null;
    return refresher ? refresher() : Promise.reject(new Error("no grid"));
  };

  document.addEventListener("cc-entity-changed", function (e) {
    var detail = e.detail || {};
    if (detail.type !== "event" && detail.type !== "task" && detail.type !== "time") return;
    var refresher = regionEl ? refreshMonth : fourweekEl ? refreshFourweek : weekEl ? refreshWeek : null;
    if (!refresher) return;
    detail.claimed = true;
    refresher().catch(function () {
      window.location.reload();
    });
  });
})();