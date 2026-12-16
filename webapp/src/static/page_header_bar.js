// The page header region: publishes its height as --hdr-h (the sidebar and page sit beneath it) and moves page
// controls that do not fit on the strip's line (beside the title, on phones) into a ... menu.
(function () {
  var DESKTOP = window.matchMedia("(min-width: 721px)");

  function setup(region) {
    var strip = region.querySelector(".page-header-narrow");
    var actions = strip && strip.querySelector(".page-header-narrow-actions");
    var more = null;
    var panel = null;
    var moved = [];

    function publish() {
      if (!DESKTOP.matches || !region.isConnected) return;  // a header swapped out of the page (explorer.js) measures 0
      var root = document.documentElement.style;
      root.setProperty("--hdr-h", strip.getBoundingClientRect().height + "px");
      root.setProperty("--hdr-total", region.getBoundingClientRect().height + "px");
    }

    var release = null;
    function closePanel() {
      if (release) { release(); release = null; }
      if (panel) panel.hidden = true;
    }

    function ensureMore() {
      if (more) return;
      more = document.createElement("button");
      more.type = "button";
      more.className = "icon-btn page-header-more";
      more.title = t("More");
      more.setAttribute("aria-label", t("More"));
      more.setAttribute("aria-haspopup", "true");
      more.textContent = "\u22ef";
      panel = document.createElement("div");
      panel.className = "page-header-more-panel";
      panel.hidden = true;
      document.body.appendChild(panel);
      more.addEventListener("click", function (e) {
        e.stopPropagation();
        if (!panel.hidden) { closePanel(); return; }
        panel.hidden = false;
        // Right-aligned under the button, or above it when there is more room (rule F15).
        window.CCUI.place(panel, { anchor: more, align: "end" });
        release = window.CCUI.floating.open(closePanel, { panel: panel, anchor: more });
      });
      document.addEventListener("click", function (e) {
        if (panel && !panel.hidden && !panel.contains(e.target) && !e.target.closest(".multiselect-panel, .action-menu-panel, .dtp-panel")) closePanel();
      });
      document.addEventListener("keydown", function (e) { if (e.key === "Escape") closePanel(); });
    }

    function fit() {
      if (!actions) { publish(); return; }
      moved.slice().reverse().forEach(function (node) { actions.insertBefore(node, more); });
      moved = [];
      if (more) { more.remove(); closePanel(); }
      {
        // Desktop: the whole strip is one line. Phones: the strip wraps (views get their own row), so only the
        // controls beside the title must fit their own box.
        var box = DESKTOP.matches ? strip : actions;
        // Squeezed means something overflows or a title is already cut short; spacing goes before anything moves.
        var squeezed = function () {
          if (box.scrollWidth > box.clientWidth + 1) return true;
          return Array.prototype.some.call(strip.querySelectorAll("*"), function (el) {
            return el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).textOverflow === "ellipsis";
          });
        };
        strip.classList.remove("is-tight");
        if (squeezed()) strip.classList.add("is-tight");
        var kids = Array.prototype.filter.call(actions.children, function (c) { return getComputedStyle(c).display !== "none"; });
        var guard = kids.length;
        while (guard-- > 0 && box.scrollWidth > box.clientWidth + 1 && kids.length) {
          ensureMore();
          if (!more.parentNode) actions.appendChild(more);
          var last = kids.pop();
          if (last.id === "notebook-sidebar-toggle") { last = kids.pop(); if (!last) break; }
          moved.unshift(last);
          panel.insertBefore(last, panel.firstChild);
        }
      }
      publish();
    }

    var queued = false;
    function schedule() {
      if (!region.isConnected) return;
      if (queued) return;
      queued = true;
      requestAnimationFrame(function () { queued = false; fit(); });
    }
    new ResizeObserver(schedule).observe(region);
    new ResizeObserver(schedule).observe(strip);
    window.addEventListener("resize", schedule);
    DESKTOP.addEventListener("change", schedule);
    fit();
  }

  // A page's back arrow that means "back where I came from" (a note's): when the last page was one of ours, it walks the
  // history like the browser's Back; opened from outside (a bookmark, a new tab), it follows its own link.
  function backByHistory() {
    document.addEventListener("click", function (e) {
      var link = e.target.closest && e.target.closest("a[data-back-history]");
      if (!link || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var from = null;
      try { from = document.referrer ? new URL(document.referrer) : null; } catch (err) { from = null; }
      if (!from || from.origin !== window.location.origin || from.href === window.location.href || window.history.length <= 1) return;
      e.preventDefault();
      window.history.back();
    });
  }
  backByHistory();

  function init() {
    var region = document.querySelector(".page-header-region");
    if (region && !region.dataset.headerBar) { region.dataset.headerBar = "1"; setup(region); }
  }
  window.ccPageHeader = { init: init };  // a page that swaps its header in place sets the new one up

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
