// Shared async-CRUD helpers (design: features/async-crud.md). Replaces the
// "full page reload after every mutation" baseline with server-confirmed
// mutations + targeted region refreshes, loaded globally in base.html so
// every surface (Tasks, Dashboard, Calendar, ...) shares one mechanism.
//
// Conventions:
//   * A mutation endpoint returns JSON when the request carries the
//     `X-Requested-With: fetch` header (ccApi.post always sends it), and
//     its normal 303 Redirect otherwise -- so every existing plain-HTML
//     form keeps working with no JS at all (progressive enhancement).
//   * On success ccApi.post dispatches a document-level `cc-entity-changed`
//     CustomEvent (detail: {type, action, uid}). Each surface owns its own
//     region(s): a listener on that event re-fetches its region fragment
//     via ccApi.refreshRegion and swaps the DOM in place.
//   * Regions are server-rendered fragments that carry the id they belong
//     in (#tasks-body, #widget-<uid>), so refreshRegion can find its
//     container by id alone -- one source of truth, no client-side
//     re-rendering of rows.
//   * PWA/offline (1.8): _send() is the single interception point for the
//     IndexedDB outbox; wire it there, nowhere else.
(function () {
  var FETCH_HEADER = { "X-Requested-With": "fetch" };

  function uidFromUrl(url) {
    var m = String(url || "").match(/\/tasks\/([^/?]+)/);
    return m ? m[1] : undefined;
  }

  // The one place fetch is called -- swap this for the offline outbox later.
  function _send(url, method, body) {
    return fetch(url, { method: method, headers: FETCH_HEADER, body: body });
  }

  // Dispatch the cross-surface change event synchronously and report whether
  // any surface listener claimed it (i.e. actually owns a region on THIS page
  // that it will refresh). Surfaces set detail.claimed = true when they are
  // about to refresh a region they found on the page. ui/kit/window.js uses the
  // return value as its fallback: an unclaimed change means no live region
  // exists here, so the page falls back to a full reload instead of going
  // stale (progressive enhancement is preserved either way).
  function dispatchChange(change) {
    var detail = {
      type: change.type,
      action: change.action || "edit",
      uid: change.uid !== undefined ? change.uid : undefined,
    };
    detail.claimed = false;
    document.dispatchEvent(new CustomEvent("cc-entity-changed", { detail: detail }));
    return detail.claimed;
  }

  // POST a form to a mutation endpoint. Resolves with the parsed JSON body
  // on success; rejects with {message, status} on server/network errors so
  // callers can surface a toast and leave the form in place. Opt in to the
  // change event with opts.change = {type, action, uid}.
  function post(url, form, opts) {
    var o = opts || {};
    // Accept a FormData body directly as well as an <form> element (the
    // calendar drag paths -- work-allocation create/move/delete -- build
    // their payloads from JS, no form in the DOM to submit).
    var body = form instanceof FormData ? form : form instanceof HTMLFormElement ? new FormData(form) : new FormData();
    var resp;
    return _send(url, "POST", body)
      .then(function (r) {
        resp = r;
        return r.json().catch(function () {
          return {};
        });
      })
      .then(function (body) {
        if (!resp.ok) {
          var err = new Error(body.error || "Request failed.");
          err.status = resp.status;
          throw err;
        }
        if (o.change) {
          var change = typeof o.change === "string" ? { type: o.change } : o.change;
          if (change.uid === undefined) change.uid = uidFromUrl(url);
          dispatchChange(change);
        }
        return body;
      })
      .catch(function (err) {
        if (err && err.status) throw err;
        var netErr = new Error("Could not save -- network error. Please try again.");
        throw netErr;
      });
  }

  // A swapped region must not move the page: scroll positions (the window, the region's scrollable
  // ancestors and any scrolled element inside it) are put back, and the fragment keeps the old
  // region's height until its images have loaded, so a shorter first layout cannot clamp the scroll.
  function keepScroll(current, fragment) {
    var saved = [{ el: window, x: window.scrollX, y: window.scrollY }];
    for (var a = current.parentElement; a; a = a.parentElement) {
      if (a.scrollTop || a.scrollLeft) saved.push({ el: a, x: a.scrollLeft, y: a.scrollTop });
    }
    var inner = [];
    Array.prototype.forEach.call(current.querySelectorAll("*"), function (el, i) {
      if (el.scrollTop || el.scrollLeft) inner.push({ i: i, x: el.scrollLeft, y: el.scrollTop });
    });
    if (current.scrollTop || current.scrollLeft) inner.push({ i: -1, x: current.scrollLeft, y: current.scrollTop });
    fragment.style.minHeight = current.offsetHeight + "px";
    function restore() {
      saved.forEach(function (s) {
        if (s.el === window) window.scrollTo(s.x, s.y);
        else { s.el.scrollLeft = s.x; s.el.scrollTop = s.y; }
      });
      var all = fragment.querySelectorAll("*");
      inner.forEach(function (s) {
        var el = s.i === -1 ? fragment : all[s.i];
        if (el) { el.scrollLeft = s.x; el.scrollTop = s.y; }
      });
    }
    return function () {
      restore();
      var pending = Array.prototype.filter.call(fragment.querySelectorAll("img"), function (img) { return !img.complete; });
      var release = function () {
        fragment.style.minHeight = "";
        restore();
      };
      if (!pending.length) return release();
      var timer = setTimeout(release, 2000);
      Promise.all(pending.map(function (img) {
        return new Promise(function (done) { img.addEventListener("load", done); img.addEventListener("error", done); });
      })).then(function () { clearTimeout(timer); release(); });
    };
  }

  // Quiet motion for an in-place refresh. A row is the outermost element with a data-uid, a list item, table row, card
  // or item (named by the link it opens), or an element with an id that holds no rows. A row that arrives
  // fades in, a row that leaves fades out first, a row whose text changed fades softly; a refresh that brings mostly new
  // rows (another week, another filter) fades in as a whole. `inner` copies the fresh content into `current` instead of
  // replacing it. Resolves with the element now on the page.
  var ROWISH = "li, tr, [class*=row], [class*=card], [class*=item]";
  function keyOf(el) {
    if (el.dataset && el.dataset.uid) return "u:" + el.dataset.uid;
    if (el.matches(ROWISH) && !el.querySelector("[data-uid], " + ROWISH)) {
      var link = el.querySelector("a[href]:not([href='#']), form[action]");
      if (link) return "h:" + (link.getAttribute("href") || link.getAttribute("action"));
    }
    if (el.id && !el.querySelector("[data-uid], " + ROWISH)) return "i:" + el.id;
    return null;
  }
  function rowsOf(root) {
    var out = new Map();
    (function walk(node) {
      for (var c = node.firstElementChild; c; c = c.nextElementSibling) {
        var k = keyOf(c);
        if (k) { if (!out.has(k)) out.set(k, c); } else walk(c);
      }
    })(root);
    return out;
  }
  function sigOf(el) {
    return el.className + "|" + el.textContent.replace(/\s+/g, " ").trim();
  }
  function play(el, cls) {
    el.classList.remove(cls);
    void el.offsetWidth;
    el.classList.add(cls);
    el.addEventListener("animationend", function () { el.classList.remove(cls); }, { once: true });
  }
  function still() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }
  function swap(current, fresh, inner) {
    var before = rowsOf(current);
    var sigs = new Map();
    before.forEach(function (el, k) { sigs.set(k, sigOf(el)); });
    var after = rowsOf(fresh);
    var gone = [];
    before.forEach(function (el, k) { if (!after.has(k)) gone.push(el); });
    var arrived = 0;
    after.forEach(function (el, k) { if (!before.has(k)) arrived += 1; });
    var whole = after.size > 0 && arrived / after.size > 0.5;
    function put() {
      var target = fresh;
      if (inner) {
        current.innerHTML = fresh.innerHTML;
        target = current;
        after = rowsOf(current);
      } else {
        current.replaceWith(fresh);
      }
      if (still()) return target;
      if (whole) { play(target, "cc-swap-in"); return target; }
      after.forEach(function (el, k) {
        if (!sigs.has(k)) play(el, "cc-row-in");
        else if (sigs.get(k) !== sigOf(el)) play(el, "cc-row-changed");
      });
      return target;
    }
    if (still() || whole || !gone.length || gone.length > 20) return Promise.resolve(put());
    gone.forEach(function (el) { el.classList.add("cc-row-out"); });
    return new Promise(function (done) { setTimeout(function () { done(put()); }, 140); });
  }

  // Re-fetch a region fragment and swap it into its container (matched by
  // id, which the fragment itself carries). Safe no-op when the container
  // isn't on this page -- e.g. a task change while the dashboard is showing
  // only event widgets. Throws on failure so callers can fall back to a full
  // reload after a successful mutation.
  function refreshRegion(url, id) {
    var current = id ? document.getElementById(id) : null;
    if (!current) return Promise.resolve();
    current.classList.add("is-refreshing");
    return _send(url, "GET")
      .then(function (resp) {
        if (!resp.ok) throw new Error("region refresh failed");
        return resp.text();
      })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, "text/html");
        var fragment = doc.body.firstElementChild;
        if (!fragment) throw new Error("empty region fragment");
        var keep = keepScroll(current, fragment);
        return swap(current, fragment, false).then(function () {
          keep();
          document.dispatchEvent(new CustomEvent("cc-region-swapped", { detail: { id: id } }));
        });
      })
      .finally(function () {
        if (current.isConnected) current.classList.remove("is-refreshing");
      });
  }

// Generic "mark this done" handler for forms with `data-cc-complete`
// (dashboard widget check-offs, currently the agenda widget's rows).
// Posts to the form's own action (POST /tasks/{uid}/complete) with the
// fetch header and dispatches the change event; the dashboard listener
// below (cc-entity-changed -> task widgets) owns the card refresh, so
// there's exactly one refresh path per surface.
document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form || !form.matches || !form.matches("[data-cc-complete]")) return;
    e.preventDefault();
    var btn = form.querySelector("button[type='submit']");
    // The check shows as done at once; a failed save puts it back.
    var wasDone = !!btn && btn.classList.contains("is-done");
    if (btn) {
      btn.classList.add("is-done");
      btn.disabled = true;
    }
    post(form.action, form, { change: { type: "task", action: "complete", uid: uidFromUrl(form.action) } })
      .catch(function (err) {
        if (btn && !wasDone) btn.classList.remove("is-done");
        cd.toast({ message: err.message || "Could not mark that done.", variant: "error" });
      })
      .finally(function () {
        if (btn) btn.disabled = false;
      });
  });

  // Generic handler for page forms with data-cc-change (not in modals).
  // These are progressive-enhancement: async submit + region refresh on success,
  // fallback to reload on failure/no region. Matches ui/kit/window.js's behavior.
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form || !form.matches || !form.matches("[data-cc-change]") || form.matches("[data-cc-complete]")) return;
    // Skip GET forms (handled elsewhere) and forms already handled by ui/kit/window.js
    // (ui/kit/window.js handles forms inside #modal-body, which this listener won't see
    // because modal content is injected into #modal-body after this listener runs).
    if (form.hasAttribute("data-modal-get")) return;
    var modalOverlay = document.getElementById("modal-overlay");
    if (modalOverlay && modalOverlay.classList.contains("is-open") && modalOverlay.contains(form)) return;
    e.preventDefault();
    var btn = form.querySelector("button[type='submit']");
    if (btn) {
      btn.disabled = true;
      btn.classList.add("is-loading");
    }
    var changeType = form.getAttribute("data-cc-change");
    var changeAction = form.getAttribute("data-cc-action") || "edit";
    post(form.action, form, { change: { type: changeType, action: changeAction, uid: uidFromUrl(form.action) } })
      .catch(function (err) {
        cd.toast({ message: err.message || "Could not save.", variant: "error" });
        if (btn) {
          btn.disabled = false;
          btn.classList.remove("is-loading");
        }
      });
  });

  // Dashboard / Space / Project / label pages -- the one surface-level
  // listener for task changes (design §5): re-render every task-affecting
  // widget card (data-widget-uses="tasks") from the server. Skipped in
  // edit mode, because the card fragments render edit_mode=False and a swap
  // would silently drop the drag/edit chrome until the next reload.
  document.addEventListener("cc-entity-changed", function (e) {
    var detail = e.detail || {};
    if (detail.type !== "task") return;
    var grid = document.getElementById("dashboard-grid");
    if (!grid || grid.classList.contains("is-editing")) return;
    var cards = Array.from(grid.querySelectorAll('.widget-card[data-widget-uses*="tasks"]'));
    if (!cards.length) return;
    detail.claimed = true;
    cards.forEach(function (card) {
      if (!card.id || !card.dataset.uid) return;
      window.ccApi.refreshRegion("/dashboard/widgets/" + card.dataset.uid, card.id).catch(function () {});
    });
  });

  window.ccApi = { post: post, dispatchChange: dispatchChange, refreshRegion: refreshRegion, swap: swap };
})();
