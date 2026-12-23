
(function () {
  const initialBody = document.getElementById("tasks-body");
  if (!initialBody) return;

  function currentBody() {
    return document.getElementById("tasks-body");
  }

  function regionUrl() {
    // Forward the page's own query string so the refreshed region honors
    // the active filters/sort/page (design §5).
    return "/tasks/regions?region=table" + (window.location.search || "");
  }

  // A long group shows its first rows; Load more brings the next page of that group only (OR-1).
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest && e.target.closest("#tasks-body [data-task-more]");
    if (!btn) return;
    e.preventDefault();
    btn.disabled = true;
    const params = new URLSearchParams(window.location.search);
    params.set("region", "group");
    params.set("kind", btn.dataset.kind);
    params.set("name", btn.dataset.name);
    params.set("offset", btn.dataset.offset);
    try {
      const resp = await fetch("/tasks/regions?" + params.toString(), { headers: { "X-Requested-With": "fetch" } });
      if (!resp.ok) throw new Error("Could not load more tasks");
      const holder = btn.closest(".task-load-more");
      holder.insertAdjacentHTML("beforebegin", await resp.text());
      holder.remove();
    } catch (err) {
      btn.disabled = false;
      cd.toast({ message: err.message, variant: "error" });
    }
  });

  // Saving a status from the round check.
  async function saveStatus(uid, value) {
    try {
      const resp = await fetch(`/tasks/${uid}/update-field`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ field: "status", value }),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body.error || "Could not save that change");
      }
      return true;
    } catch (err) {
      cd.toast({ message: err.message || "Could not save that change", variant: "error" });
      window.ccApi.refreshRegion(regionUrl(), "tasks-body").catch(() => {});
      return false;
    }
  }

  // ------------------------------------------------------------------ //
  // Regrouping after a status change: the rows glide to their new group
  // (FLIP) instead of the list being replaced under the reader's eyes.
  // ------------------------------------------------------------------ //
  let flipFrom = null;
  function rowRects() {
    const rects = new Map();
    currentBody().querySelectorAll(".task-row").forEach((row) => rects.set(row.dataset.uid, row.getBoundingClientRect()));
    return rects;
  }
  function regroupInPlace() {
    flipFrom = rowRects();
    window.ccApi.refreshRegion(regionUrl(), "tasks-body").catch(() => { flipFrom = null; window.location.reload(); });
  }
  function playFlip() {
    const before = flipFrom;
    flipFrom = null;
    if (!before || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const moved = [];
    currentBody().querySelectorAll(".task-row").forEach((row) => {
      const was = before.get(row.dataset.uid);
      if (!was) { row.classList.add("is-arriving"); moved.push(row); return; }
      const now = row.getBoundingClientRect();
      const dy = was.top - now.top;
      if (Math.abs(dy) < 1) return;
      row.style.transition = "none";
      row.style.transform = "translateY(" + dy + "px)";
      moved.push(row);
    });
    if (!moved.length) return;
    currentBody().getBoundingClientRect(); // commit the start positions
    moved.forEach((row) => {
      row.style.transition = "";
      row.style.transform = "";
      row.classList.add("is-gliding");
      row.addEventListener("transitionend", () => row.classList.remove("is-gliding", "is-arriving"), { once: true });
      requestAnimationFrame(() => row.classList.remove("is-arriving"));
    });
  }


  // The round check: a click marks the task done (a recurring task also records today), a second click opens it again.
  // The circle fills at once; the row then glides to its new group.
  document.addEventListener("click", async (e) => {
    const check = e.target.closest && e.target.closest("#tasks-body [data-task-check]");
    if (!check) return;
    e.preventDefault();
    const uid = check.dataset.uid;
    const wasDone = check.dataset.status === "done" || check.dataset.status === "archived";
    check.className = "task-check is-" + (wasDone ? "active" : "done");
    let ok = true;
    if (wasDone) {
      ok = await saveStatus(uid, "active");
    } else {
      try {
        const resp = await fetch(`/tasks/${uid}/complete`, { method: "POST", headers: { "X-Requested-With": "fetch" } });
        if (!resp.ok) throw new Error("Could not mark the task done");
      } catch (err) {
        ok = false;
        cd.toast({ message: err.message, variant: "error" });
        window.ccApi.refreshRegion(regionUrl(), "tasks-body").catch(() => {});
      }
    }
    if (ok) regroupInPlace();
  });

  const selected = new Set();
  const bar = document.getElementById("bulk-actions-bar");
  const countEl = document.getElementById("bulk-count");
  const actionsSlot = bar ? bar.closest(".page-header-narrow-actions") : null;
  let lastClickedIdx = null;

  function checkboxRow(cb) {
    return cb.closest(".task-row");
  }

  function allCheckboxes() {
    return Array.from(currentBody().querySelectorAll(".row-select"));
  }

  function setSelected(cb, on) {
    cb.checked = on;
    const row = checkboxRow(cb);
    const uid = cb.dataset.uid;
    if (on) {
      selected.add(uid);
      if (row) row.classList.add("is-selected");
    } else {
      selected.delete(uid);
      if (row) row.classList.remove("is-selected");
    }
  }

  function updateBar() {
    if (!bar) return;
    if (selected.size > 0) {
      bar.style.display = "flex";
      countEl.textContent = `${selected.size} selected`;
      if (actionsSlot) actionsSlot.classList.add("has-visible-bulk-bar");
    } else {
      bar.style.display = "none";
      if (actionsSlot) actionsSlot.classList.remove("has-visible-bulk-bar");
      if (countEl) countEl.textContent = "";
    }
  }

  // Selection lives by uid in `selected`; after a region swap the fresh
  // checkboxes start unchecked, so re-check any that were still selected
  // and drop uids that no longer exist (deleted / moved off the page).
  function reconcileAfterSwap() {
    const present = new Set(allCheckboxes().map((cb) => cb.dataset.uid));
    Array.from(selected).forEach((uid) => {
      if (!present.has(uid)) selected.delete(uid);
    });
    allCheckboxes().forEach((cb) => {
      const on = selected.has(cb.dataset.uid);
      cb.checked = on;
      const row = checkboxRow(cb);
      if (row) row.classList.toggle("is-selected", on);
    });
    updateBar();
  }

  reconcileAfterSwap();

  document.addEventListener("click", (e) => {
    const cb = e.target.closest && e.target.closest("#tasks-body .row-select");
    if (!cb) return;
    e.preventDefault();
    const checkboxes = allCheckboxes();
    const idx = checkboxes.indexOf(cb);
    if (e.shiftKey && lastClickedIdx !== null && idx !== -1) {
      const [lo, hi] = idx < lastClickedIdx ? [idx, lastClickedIdx] : [lastClickedIdx, idx];
      const targetState = cb.checked;
      for (let i = lo; i <= hi; i++) setSelected(checkboxes[i], targetState);
    }
    // else: pointerdown below already fully applied the plain-click toggle
    // to `cb` itself (state + `.is-selected` + the Set) -- nothing left to
    // do for the single-checkbox case.
    lastClickedIdx = idx;
    updateBar();
  });

  // Drag-select across the checkbox column -- Pointer Events (mouse +
  // touch), confined to .row-select elements via elementFromPoint so a
  // drag that leaves the checkbox column (e.g. onto a pill/date cell)
  // doesn't paint those rows just because the pointer passed over them.
  let painting = false;
  let paintValue = true;

  document.addEventListener("pointerdown", (e) => {
    const cb = e.target.closest && e.target.closest("#tasks-body .row-select");
    if (!cb) return;
    painting = true;
    paintValue = !cb.checked;
    setSelected(cb, paintValue);
    lastClickedIdx = allCheckboxes().indexOf(cb);
    updateBar();
  });

  document.addEventListener("pointermove", (e) => {
    if (!painting) return;
    const el = document.elementFromPoint(e.clientX, e.clientY);
    const cb = el && el.closest && el.closest("#tasks-body .row-select");
    if (cb && currentBody().contains(cb) && cb.checked !== paintValue) {
      setSelected(cb, paintValue);
      updateBar();
    }
  });

  document.addEventListener("pointerup", () => {
    painting = false;
  });

  document.getElementById("bulk-clear")?.addEventListener("click", () => {
    allCheckboxes().forEach((cb) => setSelected(cb, false));
    lastClickedIdx = null;
    updateBar();
  });

  async function bulkPost(action, extra) {
    const uids = Array.from(selected);
    const resp = await fetch("/tasks/bulk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.assign({ action, uids }, extra || {})),
    });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}));
      throw new Error(body.error || "bulk action failed");
    }
    return uids;
  }

  // A completed bulk mutation dispatches the same cc-entity-changed event
  // every other task mutation uses, so the single listener below refreshes
  // #tasks-body and the divider counts / sort order / empty state catch up.
  function dispatchTaskChange(action) {
    window.ccApi.dispatchChange({ type: "task", action });
  }

  document.getElementById("bulk-edit")?.addEventListener("click", () => {
    if (!selected.size) return;
    cd.window.open("/tasks/bulk-edit-modal?uids=" + encodeURIComponent(Array.from(selected).join(",")));
  });

  document.getElementById("bulk-delete")?.addEventListener("click", () => {
    const count = selected.size;
    if (!count) return;
    cd.confirm(`Delete ${count} selected item${count === 1 ? "" : "s"}? This cannot be undone.`).then(async (yes) => {
      if (!yes) return;
      try {
        const taskUids = Array.from(selected);
        const resp = await fetch("/tasks/bulk", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "delete", uids: taskUids }),
        });
        if (!resp.ok) throw new Error("bulk delete failed");
        taskUids.forEach((uid) => {
          const row = currentBody().querySelector(`.task-row[data-uid="${uid}"]`);
          if (row) row.remove();
        });
        selected.clear();
        updateBar();
        cd.toast({ title: "Deleted", message: `${taskUids.length} item${taskUids.length === 1 ? "" : "s"}` });
        dispatchTaskChange("delete");
      } catch (err) {
        cd.toast({ message: "Could not delete the selected items.", variant: "error" });
      }
    });
  });


  document.getElementById("bulk-list-select")?.addEventListener("change", async (e) => {
    const listPath = e.target.value;
    if (!listPath) return;
    try {
      await bulkPost("move_list", { list_path: listPath });
      cd.toast({ title: "Moved" });
      dispatchTaskChange("move_list");
    } catch (err) {
      cd.toast({ message: "Could not move the selected tasks.", variant: "error" });
    } finally {
      e.target.value = "";
    }
  });


  // ------------------------------------------------------------------ //
  // Drag and drop between sections (List view, computer only; like the
  // parts in Documents): a task dragged onto another section changes what
  // that section stands for -- its due day, tag, space or status
  // (POST /tasks/<uid>/move, src/task_moves.py). Overdue takes no drop.
  // ------------------------------------------------------------------ //
  const canDrag = window.matchMedia("(hover: hover) and (pointer: fine) and (min-width: 721px)");
  let dragFrom = null;

  function armDrag() {
    const on = canDrag.matches;
    currentBody().querySelectorAll(".task-list .task-row").forEach((row) => {
      row.draggable = on;
      row.querySelectorAll("a").forEach((a) => { a.draggable = !on; });
    });
  }
  armDrag();
  canDrag.addEventListener("change", armDrag);

  function groupKey(group) {
    return group ? group.dataset.kind + "\u0000" + group.dataset.name : "";
  }
  function clearDrop() {
    currentBody().querySelectorAll(".task-group.is-drop-in").forEach((g) => g.classList.remove("is-drop-in"));
  }
  function dropTarget(e) {
    if (!dragFrom) return null;
    const group = e.target.closest && e.target.closest("#tasks-body .task-group");
    if (!group || group.hasAttribute("data-no-drop") || groupKey(group) === dragFrom.key) return null;
    return group;
  }

  document.addEventListener("dragstart", (e) => {
    const row = e.target.closest && e.target.closest("#tasks-body .task-row[draggable='true']");
    if (!row) return;
    const group = row.closest(".task-group");
    dragFrom = { uid: row.dataset.uid, row, group, key: groupKey(group) };
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("application/x-cc-task", row.dataset.uid);
    row.classList.add("is-dragging");
    const list = row.closest(".task-list");
    // One frame later, so the drag image is taken before the list changes its look.
    requestAnimationFrame(() => list && list.classList.add("is-dragging-task"));
  });

  document.addEventListener("dragover", (e) => {
    const group = dropTarget(e);
    if (!group) { if (dragFrom) clearDrop(); return; }
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (!group.classList.contains("is-drop-in")) { clearDrop(); group.classList.add("is-drop-in"); }
  });

  function endTaskDrag() {
    if (!dragFrom) return;
    dragFrom.row.classList.remove("is-dragging");
    const list = currentBody().querySelector(".task-list");
    if (list) list.classList.remove("is-dragging-task");
    clearDrop();
    dragFrom = null;
  }
  document.addEventListener("dragend", endTaskDrag);

  document.addEventListener("drop", async (e) => {
    const group = dropTarget(e);
    if (!group) return;
    e.preventDefault();
    const from = dragFrom;
    const list = group.closest(".task-list");
    endTaskDrag();
    try {
      const resp = await fetch(`/tasks/${from.uid}/move`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: (list && list.dataset.groupMode) || "",
          to_kind: group.dataset.kind, to_name: group.dataset.name,
          from_kind: from.group ? from.group.dataset.kind : "", from_name: from.group ? from.group.dataset.name : "",
        }),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body.error || "Could not move that task");
      }
      regroupInPlace();
    } catch (err) {
      cd.toast({ message: err.message || "Could not move that task", variant: "error" });
    }
  });

  // ------------------------------------------------------------------ //
  // The page's one listener for task changes (async-CRUD design §5) --
  // every task mutation surface (modal create/edit, row delete, bulk
  // actions, command palette) dispatches cc-entity-changed; this refreshes
  // the #tasks-body region from the server. Falls back to a full reload if
  // the fragment fetch itself fails after the mutation already succeeded.
  // ------------------------------------------------------------------ //
  if (document.getElementById("tasks-body")) window.ccPageRefresh = () => window.ccApi.refreshRegion(regionUrl(), "tasks-body");
  document.addEventListener("cc-entity-changed", (e) => {
    const detail = e.detail || {};
    if (detail.type !== "task") return;
    // Claim the event only when the region is actually on this page --
    // otherwise (task/habit edited from a calendar/timeline modal) leave it
    // unclaimed so ui/kit/window.js falls back to a reload rather than going stale.
    if (!document.getElementById("tasks-body")) return;
    detail.claimed = true;
    window.ccApi
      .refreshRegion(regionUrl(), "tasks-body")
      .catch(() => window.location.reload());
  });

  document.addEventListener("cc-region-swapped", (e) => {
    if (e.detail && e.detail.id === "tasks-body") { reconcileAfterSwap(); armDrag(); playFlip(); }
  });
})();
