/* The library jobs (imports, scans, Calibre maintenance): starting one opens a toast that stays, with a progress bar, until the job is done. */
(function () {
  var URL = "/settings/library/books/job";
  var toast = null;
  var timer = 0;
  var closed = false;  // the person closed this run's toast: the job goes on quietly (its buttons stay off) until it ends

  function fraction(s) {
    return s.total ? s.done / s.total : null;
  }

  function show(s) {
    var opts = { title: s.label || "Library", message: s.message || "Working…", icon: "refresh-cw", progress: fraction(s) };
    if (toast && toast.isAlive() && toast.set(opts)) return;
    if (closed) return;
    var made = window.ccToast(Object.assign({ persistent: true, className: "toast-job", onDismiss: function () { if (toast === made) closed = true; } }, opts));
    toast = made;
  }

  function finish(s) {
    var failed = s.state === "failed";
    var opts = { title: (s.label || "Library") + (failed ? " failed" : " done"), message: s.message || "", icon: failed ? "alert-circle" : "check-circle", variant: failed ? "error" : "default", progress: false };
    if (toast && toast.isAlive() && toast.set(opts)) {
      var t = toast;
      setTimeout(function () { t.dismiss(); }, failed ? 15000 : 8000);
    } else {
      window.ccToast(Object.assign({ duration: failed ? 15000 : 8000 }, opts));
    }
    toast = null;
    closed = false;
    setButtons(false);
    // Settings, Library counts the books waiting for review: draw it again once the search is over.
    if (s.job === "find_missing" && document.getElementById("find-pages-form")) setTimeout(function () { (window.ccSmartRefresh ? window.ccSmartRefresh() : Promise.resolve(false)).then(function (done) { if (!done) window.location.reload(); }); }, 2500);
  }

  function setButtons(busy) {
    document.querySelectorAll("form[data-job-form] button").forEach(function (b) { b.disabled = busy; });
  }

  function poll() {
    clearTimeout(timer);
    fetch(URL, { headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { return r.json(); })
      .then(function (s) {
        if (s.state === "running") {
          show(s);
          setButtons(true);
          timer = setTimeout(poll, 900);
        } else if (toast) {
          finish(s);
        } else {
          setButtons(false);
        }
      })
      .catch(function () { timer = setTimeout(poll, 3000); });
  }

  document.addEventListener("submit", function (e) {
    var form = e.target.closest && e.target.closest("form[data-job-form]");
    if (!form) return;
    e.preventDefault();
    e.stopPropagation();
    var start = function () {
      fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) })
        .then(function (r) { return r.json(); })
        .then(function (s) {
          show(Object.assign({ message: "Starting…" }, s, { state: "running" }));
          setButtons(true);
          timer = setTimeout(poll, 600);
        })
        .catch(function () { window.ccToast({ message: "Could not start that", variant: "error" }); });
    };
    var sheet = form.getAttribute("data-confirm-sheet");
    if (sheet && window.ccConfirmSheet) window.ccConfirmSheet({ message: sheet, confirmLabel: window.t("Run"), onConfirm: start });
    else start();
  }, true);

  // The Ratings window shows the criteria as soon as Advanced rating is switched on.
  document.addEventListener("change", function (e) {
    if (!e.target.matches || !e.target.matches("#ratings-advanced")) return;
    document.querySelectorAll("[data-advanced-only]").forEach(function (el) { el.hidden = !e.target.checked; });
  });

  // A job started earlier (or from another page) keeps its toast when this page opens.
  document.addEventListener("DOMContentLoaded", function () {
    if (document.querySelector("form[data-job-form], [data-job-watch]")) poll();
  });
})();
