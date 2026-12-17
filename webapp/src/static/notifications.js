// The header's bell (templates/_header_bell.html): the count of unread notifications, a dot while a process runs, and a
// panel with the Notifications and Processes tabs (templates/_notifications_panel.html). It asks the server once a minute
// while the page is visible; a notification or a finished process that is new since the last look shows as a toast once,
// across every open page. Each line is a card (István 2026-12-17): a click opens a notification to its whole text (and marks it
// read), brings a running process back to the corner as a toast that follows it, and removes a finished one; a run that can be
// stopped has a Stop button on its card and on its toast. Feature document: curodav-notes/documentation/plan-notifications-2026-12-10.md
(function () {
  "use strict";
  if (window.ccBell) return;
  window.ccBell = true;
  const POLL_MS = 60000;
  const SEEN = "ccNotifSeen";
  const t = (s, v) => (window.t ? window.t(s, v) : s);

  function bells() { return document.querySelectorAll("[data-notif-bell]"); }

  function seen() {
    try { return JSON.parse(localStorage.getItem(SEEN) || "null"); } catch (_) { return null; }
  }
  function remember(value) {
    try { localStorage.setItem(SEEN, JSON.stringify(value)); } catch (_) { /* private mode */ }
  }

  function paint(s) {
    bells().forEach((bell) => {
      const count = bell.querySelector(".header-bell-count");
      count.hidden = !s.unread;
      count.textContent = s.unread > 99 ? "99+" : String(s.unread || "");
      bell.classList.toggle("is-busy", s.running > 0);
      const label = s.unread ? t("Notifications, %(n)s unread", { n: s.unread }) : t("Notifications");
      bell.querySelector(".header-bell-trigger").setAttribute("aria-label", label);
    });
  }

  function announce(s) {
    const before = seen();
    const now = { n: s.newest ? s.newest.id : 0, p: s.ended ? s.ended.mark : "" };
    if (before && window.ccToast) {
      if (s.newest && s.newest.id > before.n) {
        window.ccToast({
          title: s.newest.title,
          message: s.newest.body || "",
          icon: s.newest.kind === "problem" ? "alert-circle" : "bell",
          variant: s.newest.kind === "problem" ? "warning" : "default",
          actions: [{ label: t("Open"), onAction: () => { window.location.href = "/notifications/" + s.newest.id + "/open"; } }],
          duration: 8000,
        });
      }
      // Only a run that failed comes to the corner (István 2026-12-16: toasts kept coming on every page). A run that ended
      // well (a backup, a scan) waits in the Processes tab; the page that started one shows its own toast.
      if (s.ended && s.ended.mark > String(before.p || "") && s.ended.state === "failed") {
        window.ccToast({ title: s.ended.title, message: s.ended.message || t("Did not finish"), variant: "error" });
      }
    }
    const lastP = before && typeof before.p === "string" ? before.p : "";
    remember({ n: Math.max(now.n, before ? before.n : 0), p: now.p > lastP ? now.p : lastP });
  }

  let timer = null;
  async function poll() {
    clearTimeout(timer);
    if (!bells().length) return;
    if (document.hidden) { timer = setTimeout(poll, POLL_MS); return; }
    try {
      const resp = await fetch("/notifications/summary", { headers: { "X-Requested-With": "fetch" } });
      if (resp.ok) {
        const s = await resp.json();
        paint(s);
        announce(s);
        if (openPop && s.running) refreshPanel();  // a running process moves on while the panel is open
      }
    } catch (_) { /* offline: the next look tries again */ }
    timer = setTimeout(poll, openPop && openPop.querySelector(".proc-running") ? 5000 : POLL_MS);
  }

  let openPop = null;
  let tab = "notifications";

  async function refreshPanel() {
    if (!openPop) return;
    const resp = await fetch("/notifications/panel?tab=" + tab, { headers: { "X-Requested-With": "fetch" } });
    if (!resp.ok || !openPop) return;
    const fresh = new DOMParser().parseFromString(await resp.text(), "text/html").getElementById("notif-panel");
    const current = openPop.querySelector("#notif-panel");
    if (!fresh) return;
    if (current && window.ccApi && window.ccApi.swap) await window.ccApi.swap(current, fresh, true);
    else openPop.replaceChildren(fresh);
    reopen();
  }

  // Opened cards stay open while the panel refreshes (a running process redraws it every few seconds).
  const opened = new Set();
  function reopen() {
    if (!openPop) return;
    openPop.querySelectorAll("[data-notif-id]").forEach((li) => {
      const on = opened.has(li.dataset.notifId);
      li.classList.toggle("is-open", on);
      const btn = li.querySelector("[data-notif-expand]");
      if (btn) btn.setAttribute("aria-expanded", String(on));
    });
  }

  function toggle(li) {
    const id = li.dataset.notifId;
    if (opened.has(id)) opened.delete(id); else opened.add(id);
    reopen();
    if (opened.has(id) && li.classList.contains("is-unread")) {
      li.classList.remove("is-unread");
      fetch("/notifications/" + id + "/read", { method: "POST", headers: { "X-Requested-With": "fetch" } })
        .then(() => poll()).catch(() => {});
    }
  }

  // A running process back in the corner: one toast per run, which follows it until it ends.
  const following = new Map();
  function amount(p) {
    const parts = [];
    if (p.total) parts.push(Number(p.done || 0).toLocaleString() + " / " + Number(p.total).toLocaleString());
    if (p.note) parts.push(p.note);
    return parts.join(" · ");
  }
  function follow(id, title, canStop) {
    const live = following.get(id);
    if (live && live.isAlive()) return;
    if (!window.ccToast) return;
    let stopping = false;
    const toast = window.ccToast({ title, message: "", icon: "clock", progress: null, persistent: true,
      actions: canStop ? [{ label: t("Stop"), onAction: () => { stopping = true; stopRun(id); } }] : undefined });
    following.set(id, toast);
    async function step() {
      if (!toast.isAlive() && !stopping) { following.delete(id); return; }
      const resp = await fetch("/notifications/processes/" + id, { headers: { "X-Requested-With": "fetch" } }).catch(() => null);
      if (resp && resp.status === 404) { toast.dismiss(); following.delete(id); return; }
      const p = resp && resp.ok ? await resp.json().catch(() => null) : null;
      if (p && p.state === "running") {
        toast.set({ title: p.title, message: amount(p), icon: "clock", progress: p.total ? p.done / p.total : null });
      } else if (p) {
        // The end gets a toast of its own: the running one carried a Stop button that means nothing any more.
        const failed = p.state === "failed";
        toast.dismiss();
        following.delete(id);
        window.ccToast({ title: p.title, message: p.message || (failed ? t("Did not finish") : ""),
          icon: failed ? "alert-circle" : (p.state === "stopped" ? "stop-circle" : "check-circle"), variant: failed ? "error" : "default",
          duration: failed ? 8000 : 4500, level: "corner" });
        poll();
        return;
      }
      setTimeout(step, 2000);
    }
    step();
  }

  async function stopRun(id) {
    const resp = await fetch("/notifications/processes/" + id + "/stop", { method: "POST", headers: { "X-Requested-With": "fetch" } }).catch(() => null);
    const ok = resp && resp.ok ? (await resp.json().catch(() => ({}))).ok : false;
    if (!ok && window.ccToast) window.ccToast({ message: t("Not saved. Try again."), variant: "error" });
    if (openPop) refreshPanel();
  }

  async function removeProcess(li, id) {
    li.classList.add("is-leaving");
    const resp = await fetch("/notifications/processes/" + id + "/clear", { method: "POST", headers: { "X-Requested-With": "fetch" } }).catch(() => null);
    if (!resp || !resp.ok) {
      li.classList.remove("is-leaving");
      if (window.ccToast) window.ccToast({ message: t("Not saved. Try again."), variant: "error" });
      return;
    }
    setTimeout(() => {
      const list = li.parentElement;
      li.remove();
      if (list && !list.children.length) refreshPanel();
    }, 180);
  }

  // Right-aligned below the bell, flipped when the other side has more room (rule F15).
  function place(bell, pop) {
    pop.style.width = Math.min(380, window.innerWidth - 16) + "px";
    window.CCUI.place(pop, { anchor: bell.querySelector(".header-bell-trigger") || bell, align: "end", gap: 6 });
  }

  let release = null;
  function close() {
    if (!openPop) return;
    if (release) { release(); release = null; }
    const bell = openPop.closest("[data-notif-bell]");
    openPop.hidden = true;
    bell.querySelector(".header-bell-trigger").setAttribute("aria-expanded", "false");
    openPop = null;
  }

  async function open(bell) {
    const pop = bell.querySelector(".header-bell-pop");
    pop.hidden = false;
    place(bell, pop);
    release = window.CCUI.floating.open(close, { panel: pop, anchor: bell });
    openPop = pop;
    bell.querySelector(".header-bell-trigger").setAttribute("aria-expanded", "true");
    tab = "notifications";
    const s = await fetch("/notifications/summary").then((r) => r.json()).catch(() => null);
    if (s && !s.unread && s.running) tab = "processes";
    pop.replaceChildren();
    await refreshPanel();
    poll();
  }

  async function act(what) {
    const url = { read: "/notifications/read", clear: "/notifications/clear", "clear-processes": "/notifications/processes/clear" }[what];
    if (!url) return;
    const resp = await fetch(url, { method: "POST", headers: { "X-Requested-With": "fetch" } }).catch(() => null);
    if (!resp || !resp.ok) { if (window.ccToast) window.ccToast({ message: t("Not saved. Try again."), variant: "error" }); return; }
    await refreshPanel();
    poll();
  }

  document.addEventListener("click", (e) => {
    const trigger = e.target.closest && e.target.closest(".header-bell-trigger");
    if (trigger) {
      const bell = trigger.closest("[data-notif-bell]");
      if (openPop && bell.contains(openPop)) close(); else open(bell);
      return;
    }
    if (!openPop) return;
    if (!openPop.contains(e.target)) { close(); return; }
    const tabBtn = e.target.closest("[data-notif-tab]");
    if (tabBtn) {
      tab = tabBtn.dataset.notifTab;
      openPop.querySelectorAll("[data-notif-tab]").forEach((b) => { b.setAttribute("aria-selected", String(b === tabBtn)); b.classList.toggle("active", b === tabBtn); });
      openPop.querySelectorAll("[data-notif-for]").forEach((t) => { t.hidden = t.dataset.notifFor !== tab; });
      openPop.querySelectorAll("[data-notif-pane]").forEach((p) => { p.hidden = p.dataset.notifPane !== tab; });
      return;
    }
    const action = e.target.closest("[data-notif-action]");
    if (action) { act(action.dataset.notifAction); return; }
    const card = e.target.closest("[data-notif-expand]");
    if (card) { toggle(card.closest("[data-notif-id]")); return; }
    const stopBtn = e.target.closest("[data-proc-stop]");
    if (stopBtn) { stopBtn.disabled = true; stopRun(stopBtn.dataset.procStop); return; }
    const proc = e.target.closest("[data-proc-id]");
    if (proc) {
      if (proc.dataset.procState === "running") { follow(proc.dataset.procId, proc.dataset.procTitle || "", "procStoppable" in proc.dataset); close(); }
      else removeProcess(proc.closest(".notif-item"), proc.dataset.procId);
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && openPop) {
      const trigger = openPop.closest("[data-notif-bell]").querySelector(".header-bell-trigger");
      close();
      trigger.focus();
    }
  });
  window.addEventListener("resize", () => { if (openPop) place(openPop.closest("[data-notif-bell]"), openPop); });
  document.addEventListener("cc-region-refreshed", () => {  // a page that swapped its header in place gets a fresh, empty bell
    if (openPop && !openPop.isConnected) openPop = null;
    poll();
  });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") poll(); });
  window.addEventListener("storage", (e) => { if (e.key === SEEN) poll(); });
  document.addEventListener("cc-notif-changed", () => { if (openPop) refreshPanel(); });  // a quiet toast joined the list

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", poll);
  else poll();
})();
