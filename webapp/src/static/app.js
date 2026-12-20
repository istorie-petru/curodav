// Minimal progressive enhancement -- every CRUD action works as a plain
// HTML form submit with no JS at all. This file adds: the Settings >
// Appearance theme control and a delete confirmation.
//
// The theme itself is now applied by a blocking inline script in
// base.html's <head>, before first paint -- doing it here (bottom of
// <body>, after DOMContentLoaded) used to cause a flash of the wrong
// theme on every load for anyone whose stored/OS preference was dark.
// This block only has to stay in sync with whatever the head script
// already applied: read `data-theme` off <html> (already correct) to
// render the active choice, and apply changes as the user picks them.

(function () {
  const mql = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const themeControl = document.querySelector(".theme-select");

  function osPrefersDark() {
    return !!(mql && mql.matches);
  }

  function storedChoice() {
    // "system" | "light" | "dark": the account's choice, written on <html> by the server (static/ui/theme.js applies it).
    const mode = document.documentElement.getAttribute("data-mode");
    return mode === "dark" || mode === "light" ? mode : "system";
  }

  function effectiveTheme(choice) {
    return choice === "system" ? (osPrefersDark() ? "dark" : "light") : choice;
  }

  function render() {
    const choice = storedChoice();
    if (window.CCThemeLoader) window.CCThemeLoader.apply();
    if (themeControl) {
      const radio = themeControl.querySelector('input[value="' + choice + '"]');
      if (radio && !radio.checked) {
        radio.checked = true;
        const summary = themeControl.querySelector(".ms-summary");
        const label = radio.closest(".multiselect-option");
        const text = label ? label.querySelector("span:last-child") : null;
        if (summary && text) summary.textContent = text.textContent;
      }
    }
  }

  render();

  function setChoice(choice) {
    if (window.CCThemeLoader) window.CCThemeLoader.setMode(choice);
    render();
  }

  // A flat attribute selector, not `.theme-select input[...]` -- once the
  // panel is open it's portaled out to #multiselect-portal (app.js's own
  // multiselect IIFE further down), no longer a DOM descendant of
  // `.theme-select` at all, so an ancestry-based selector would silently
  // stop matching the moment the panel ever opens. `name="mode"` is
  // unique to this one control app-wide.
  document.addEventListener("change", (e) => {
    if (e.target.matches && e.target.matches('input[name="mode"]')) {
      setChoice(e.target.value);
    }
  });
  if (mql && mql.addEventListener) {
    mql.addEventListener("change", () => {
      if (storedChoice() === "system") render();
    });
  }

  window.CCTheme = { apply: (t) => setChoice(t), current: () => effectiveTheme(storedChoice()), choice: storedChoice };
})();

// Tabbar now scrolls horizontally on narrow viewports (style.css) -- if
// the active tab (e.g. Contacts, last in the list) starts scrolled out of
// view, the user would land on a page with no visible indication of
// where they are. `block` stays "nearest" (vertical no-op, .tabbar
// doesn't scroll vertically) and `inline: "center"` centers the active
// tab horizontally instead of just nudging it to the edge.
document.addEventListener("DOMContentLoaded", () => {
  if (!window.matchMedia("(max-width: 720px)").matches) return; // the desktop rail never scrolls sideways: no layout to force
  const activeTab = document.querySelector(".tabbar .tab-btn.active");
  if (activeTab) activeTab.scrollIntoView({ block: "nearest", inline: "center" });
});

// Delete/archive handling -- replaces the old blanket
// `confirm("Delete this item?")` on every form posting to a "/delete" URL
// (and each template's own more specific `onsubmit="return confirm(...)"`,
// now removed from those templates) with three tiers, chosen per form via
// a data attribute:
//
//   data-archive-undo="Label" + data-unarchive-url="/x/{uid}/unarchive"
//     Archiving is already fully reversible server-side (every archived
//     type has a real unarchive endpoint) -- submit for real right away,
//     no confirmation needed, then offer a true Undo that calls the real
//     unarchive endpoint. No client-side trickery, no data ever at risk.
//
//   data-delete-undo="Label"
//     Cheap, non-cascading deletes (a dashboard widget, one checklist
//     item, a task/schedule-class row) where losing it costs the user
//     nothing to redo by hand. Optimistically hides the row and *delays*
//     the actual network request behind the toast's timer -- clicking Undo
//     just cancels the pending request and un-hides the row, so nothing is
//     sent at all if the user changes their mind. Deliberate tradeoff: if
//     the tab closes or the user navigates away inside that window, the
//     delete never happens either -- a safe failure mode (nothing
//     destructive occurs without the user having seen it through), not a
//     bug.
//
//     Adding data-delete-undo-redirect="/some/list" switches to the
//     detail/view/edit-modal form of the same control (event_form.html,
//     task_detail.html, schedule_class_form.html, ...): there's no row to
//     hide, so no undo window is offered -- the delete goes out immediately
//     and, once it lands, the page behind a modal is reloaded (or the page
//     navigates to the redirect on a standalone page) so the removed object
//     isn't left showing on stale markup.
//
//   (no data attribute, but action still matches "/delete")
//     Falls back to a generic confirm-sheet -- covers every delete form
//     that doesn't opt into one of the above, so nothing loses its safety
//     net just for not being explicitly wired up.
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;

  if (form.hasAttribute("data-archive-undo")) {
    event.preventDefault();
    const label = form.getAttribute("data-archive-undo") || "Item";
    const unarchiveUrl = form.getAttribute("data-unarchive-url");
    const row = form.closest("[data-undo-row]") || form.closest("tr, .kanban-card, .card, .calendar-row, .contact-row");
    fetch(form.action, { method: "POST", body: new FormData(form) })
      .then((r) => {
        if (!r.ok) throw new Error("archive failed");
        if (row) row.style.display = "none";
        window.ccToast({
          title: window.t("Archived"),
          message: `"${label}"`,
          actionLabel: unarchiveUrl ? "Undo" : undefined,
          onAction: unarchiveUrl
            ? () => {
                fetch(unarchiveUrl, { method: "POST" }).then(() => {
                  if (row) row.style.display = "";
                  else window.location.reload();
                });
              }
            : undefined,
        });
      })
      .catch(() => window.ccToast({ message: `Could not archive "${label}". Try again.`, variant: "error" }));
    return;
  }

  if (form.hasAttribute("data-delete-undo")) {
    event.preventDefault();
    const label = form.getAttribute("data-delete-undo") || "Item";
    const row = form.closest("[data-undo-row]") || form.closest("tr, .kanban-card, .card, .calendar-row, .contact-row, .checklist-row, .widget-card");
    if (row) row.style.display = "none";
    // Detail/view/edit-modal delete (task_detail.html, the event/task/
    // contact/class forms opened as a modal or standalone page, not a list
    // row) -- no `row` to hide in place, so there's nothing an undo window
    // could restore; delete for real right away. `data-delete-undo-redirect`
    // marks these: from a modal, close it and reload the page it was opened
    // over once the delete lands; on a standalone page, follow the redirect
    // once the delete lands. `inModal` must be captured before closeModal()
    // drops the overlay's .is-open class.
    const redirect = form.getAttribute("data-delete-undo-redirect");
    const inModal = !!(window.CCModal && document.getElementById("modal-overlay").classList.contains("is-open"));

    if (redirect) {
      if (inModal) window.CCModal.close();
      fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) })
        .then(() => {
          // async-CRUD (features/async-crud.md): a form marked data-cc-change
          // opts out of the reload -- the page the modal was opened over
          // refreshes just its own region on the cc-entity-changed event. If
          // no surface listener claims it (no live region here), fall back
          // to a reload/navigate so the page can't go stale.
          const changeType = form.getAttribute("data-cc-change");
          if (inModal && changeType && window.ccApi && window.ccApi.dispatchChange) {
            if (!window.ccApi.dispatchChange({ type: changeType, action: "delete" })) {
              window.location.reload();
            }
          } else if (inModal) window.location.reload();
          else window.location.href = redirect;
        })
        .catch(() => {
          // Best-effort: the modal is already closed; a failed delete just
          // means the object reappears on next reload rather than silently
          // vanishing forever.
        });
      return;
    }

    // List-row delete: optimistic hide + undo toast + delayed background
    // fetch so Undo can cancel it before anything is sent.
    let cancelled = false;
    const timer = setTimeout(() => {
      if (cancelled) return;
      fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) })
        .then(() => {
          // Tell the page's region (e.g. #tasks-body) to re-render now the
          // delete is confirmed, so divider counts / pagers / empty states
          // catch up -- only when the form opted in via data-cc-change.
          const changeType = form.getAttribute("data-cc-change");
          if (changeType) {
            document.dispatchEvent(
              new CustomEvent("cc-entity-changed", {
                detail: { type: changeType, action: "delete" },
              })
            );
          }
        })
        .catch(() => {
          // Best-effort: the row is already hidden client-side; a failed
          // background delete just means it'll reappear on next reload
          // rather than silently vanishing forever.
        });
    }, 4500);
    window.ccToast({
      title: window.t("Deleted"),
      message: `"${label}"`,
      actionLabel: window.t("Undo"),
      onAction: () => {
        cancelled = true;
        clearTimeout(timer);
        if (row) row.style.display = "";
      },
      duration: 4500,
    });
    return;
  }

  if (form.action.includes("/delete") && !form.hasAttribute("data-confirm-sheet") && !form.dataset.confirmed) {
    event.preventDefault();
    const submitter = event.submitter || form.querySelector('button[type="submit"], button:not([type])');
    window.ccConfirmSheet({
      anchor: submitter || form,
      message: "Delete this item? This cannot be undone.",
      onConfirm: () => {
        form.dataset.confirmed = "1";
        form.requestSubmit ? form.requestSubmit(submitter) : form.submit();
      },
    });
  }
});

// data-confirm-sheet="message" -- the explicit version of the fallback
// above, for forms that need a more specific message than the generic
// one (cascading deletes: a database's columns/rows, a habit's whole
// logged history, a tag everywhere it's used). Handled as a capturing
// click on the submit button rather than a submit-event branch above,
// so the confirm sheet can read its own message text via the attribute
// before anything about the form's action matters.
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  const message = form.getAttribute("data-confirm-sheet");
  if (!message || form.dataset.confirmed) return;
  event.preventDefault();
  const submitter = event.submitter || form.querySelector('button[type="submit"], button:not([type])');
  const typed = form.getAttribute("data-confirm-typed");
  window.ccConfirmSheet({
    anchor: submitter || form,
    message,
    ...(typed ? { typedConfirm: { matchValue: typed }, confirmLabel: form.getAttribute("data-confirm-label") || undefined } : {}),
    onConfirm: () => {
      form.dataset.confirmed = "1";
      form.requestSubmit ? form.requestSubmit(submitter) : form.submit();
    },
  });
});

(function () {
  const portal = document.getElementById("multiselect-portal");
  let openPanel = null; // { panel, trigger, anchor, nextSibling }

  // Below its trigger, or above when there is more room there (rule F15).
  function position(panel, trigger) {
    window.CCUI.place(panel, { anchor: trigger, matchWidth: true, gap: 6 });
  }

  function closeOpenPanel() {
    if (!openPanel) return;
    const { panel, anchor, nextSibling } = openPanel;
    if (openPanel.release) openPanel.release();
    panel.classList.remove("is-open");
    // The wrapper keeps a mirror class too so a trigger's chevron/caret can
    // flip while its panel is open -- the panel itself is portaled out to
    // #multiselect-portal at that point, so a `.multiselect:has(.panel.is-
    // open)` selector can never see it from the wrapper.
    anchor.classList.remove("is-open");
    if (openPanel.trigger) openPanel.trigger.setAttribute("aria-expanded", "false");
    panel.style.left = panel.style.top = panel.style.minWidth = panel.style.maxHeight = panel.style.overflowY = "";
    // Move it back to exactly where it started -- insertBefore(node, null)
    // is the same as appendChild, so a null nextSibling (it was already
    // the last child) still lands in the right place.
    anchor.insertBefore(panel, nextSibling);
    openPanel = null;
  }

  function fuzzyMatch(query, text) {
    if (!query) return true;
    text = text.toLowerCase();
    let ti = 0;
    for (const ch of query.toLowerCase()) {
      ti = text.indexOf(ch, ti);
      if (ti === -1) return false;
      ti += 1;
    }
    return true;
  }

  function applySearchFilter(panel, query) {
    panel.querySelectorAll(".multiselect-option").forEach((row) => {
      if (row.classList.contains("multiselect-new-option")) return;
      const input = row.querySelector("input");
      if (input && input.disabled) return;
      const span = row.querySelector("span:last-child");
      row.hidden = !fuzzyMatch(query, span ? span.textContent : "");
    });
    // A group's name (and the line above it) shows only while one of its options does.
    panel.querySelectorAll(".multiselect-group").forEach((head) => {
      let any = false;
      for (let el = head.nextElementSibling; el && !el.classList.contains("multiselect-group"); el = el.nextElementSibling) {
        if (el.classList.contains("multiselect-option") && !el.hidden) { any = true; break; }
      }
      head.hidden = !any;
      const line = head.previousElementSibling;
      if (line && line.classList.contains("multiselect-option-divider")) line.hidden = !any;
    });
  }

  function openPanelFor(trigger, panel) {
    const anchor = panel.parentElement;
    const nextSibling = panel.nextSibling;
    // Reset any search filter left over from the last time this panel was
    // open -- the DOM node (and whatever's typed into its search input)
    // persists across opens, so without this a panel closed mid-search
    // would reopen pre-narrowed instead of showing the full list again.
    const searchInput = panel.querySelector(".multiselect-search-input, .ms-merged .multiselect-new-input");
    if (searchInput) {
      searchInput.value = "";
      applySearchFilter(panel, "");
    }
    if (!portal) {
      // No portal container on the page (shouldn't happen -- it's in
      // base.html -- but degrade to the old in-place behavior rather than
      // silently doing nothing if it's ever missing).
      panel.classList.add("is-open");
      anchor.classList.add("is-open");
      openPanel = { panel, trigger, anchor, nextSibling };
      if (searchInput) searchInput.focus();
      return;
    }
    portal.appendChild(panel);
    panel.classList.add("is-open");
    anchor.classList.add("is-open");
    position(panel, trigger);
    trigger.setAttribute("aria-expanded", "true");
    openPanel = { panel, trigger, anchor, nextSibling, release: window.CCUI.floating.open(closeOpenPanel, { panel, anchor: trigger }) };
    if (searchInput) searchInput.focus();
  }

  // Finds the `.multiselect-panel` belonging to a given `.multiselect`
  // wrapper regardless of whether it's currently sitting in its normal
  // spot (never opened yet, or closed again) or portaled out to
  // #multiselect-portal (currently open). Only one panel is ever portaled
  // at a time (opening a new one always closes whatever was open first),
  // so "the currently portaled panel, if its remembered anchor is this
  // wrapper" is an unambiguous fallback. Exposed as window.CCMultiselect
  // so other scripts that need to reach into a panel's actual `<input>`s
  // (dashboard_widget_preview.js's Source->View->Range filtering) don't
  // have to duplicate this lookup or, worse, assume the panel is still a
  // plain DOM descendant of its wrapper the way a `.querySelector` would.
  function resolvePanel(wrapper) {
    if (!wrapper) return null;
    return wrapper.querySelector(".multiselect-panel") || (openPanel && openPanel.anchor === wrapper ? openPanel.panel : null);
  }
  window.CCMultiselect = { panelFor: resolvePanel, close: closeOpenPanel };

  document.addEventListener("click", (e) => {
    const trigger = e.target.closest(".multiselect-trigger");
    if (trigger) {
      const wrapper = trigger.closest(".multiselect");
      const panel = resolvePanel(wrapper);
      if (!panel) return;
      if (openPanel && openPanel.panel === panel) {
        closeOpenPanel();
      } else {
        closeOpenPanel();
        openPanelFor(trigger, panel);
      }
      return;
    }
    if (openPanel && !openPanel.panel.contains(e.target)) {
      closeOpenPanel();
    }
  });

  // Keyboard (modals-and-inputs.md, Keyboard and focus). Capture phase, so an open panel takes Esc before the
  // modal does and arrows never reach the radios' native "arrow selects the next radio".
  function optionInputs(panel) {
    return Array.from(panel.querySelectorAll(".multiselect-option:not([hidden]):not(.multiselect-new-option) input:not([disabled])"));
  }

  function searchBoxOf(panel) {
    return panel.querySelector(".multiselect-search-input, .ms-merged .multiselect-new-input");
  }

  function focusOption(panel, index) {
    const inputs = optionInputs(panel);
    if (!inputs.length) return;
    inputs[Math.max(0, Math.min(index, inputs.length - 1))].focus();
  }

  function openFromKeyboard(trigger) {
    const panel = resolvePanel(trigger.closest(".multiselect"));
    if (!panel) return;
    // A click, so pickers that build their panel on open (the look picker's icons) do so for the keyboard too.
    if (!(openPanel && openPanel.panel === panel)) trigger.click();
    if (searchBoxOf(panel)) return;
    const inputs = optionInputs(panel);
    if (!inputs.length) {
      const first = panel.querySelector("input:checked:not([type=hidden])") || panel.querySelector("button, input:not([type=hidden])");
      if (first) first.focus();
      return;
    }
    const checked = inputs.findIndex((i) => i.checked);
    focusOption(panel, checked === -1 ? 0 : checked);
  }

  function closeAndReturn() {
    const trigger = openPanel && openPanel.trigger;
    closeOpenPanel();
    if (trigger) trigger.focus();
  }

  document.addEventListener("keydown", (e) => {
    const trigger = e.target.closest && e.target.closest(".multiselect-trigger");
    if (trigger && !(openPanel && openPanel.trigger === trigger)) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        openFromKeyboard(trigger);
      }
      return;
    }
    if (!openPanel) return;
    const { panel } = openPanel;
    const inPanel = panel.contains(e.target);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopImmediatePropagation();
      closeAndReturn();
      return;
    }
    if (e.key === "Tab") {
      if (!inPanel && e.target !== openPanel.trigger) return;
      // A composite panel (the look picker) is walked with Tab until its last stop; a list panel closes at once.
      if (inPanel && !panel.querySelector(".multiselect-option")) {
        const stops = Array.from(panel.querySelectorAll("button, input:not([type=hidden]), [tabindex='0']")).filter(
          (el) => el.getClientRects().length && !el.disabled && el.tabIndex >= 0 && !(el.type === "radio" && !el.checked && panel.querySelector('input[type="radio"][name="' + el.name + '"]:checked'))
        );
        // The focused element may be a roving cell that is not a stop itself: go by document order from it.
        const after = (el) => e.target.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING;
        const next = e.shiftKey ? stops.filter((el) => el !== e.target && !after(el) && !el.contains(e.target)).pop() : stops.find((el) => after(el) && !e.target.contains(el));
        if (next) {
          e.preventDefault();
          e.stopImmediatePropagation();
          next.focus();
          return;
        }
      }
      // Focus goes back to the button first, so the browser's own Tab then moves on from it.
      openPanel.trigger.focus();
      closeOpenPanel();
      return;
    }
    if (!inPanel) return;
    const search = searchBoxOf(panel);
    const inputs = optionInputs(panel);
    const index = inputs.indexOf(e.target);
    const onSearch = e.target === search;
    // Outside an option list (the look picker's swatches and icon grid) the keys keep their own meaning.
    if (index === -1 && !(onSearch && inputs.length)) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      e.stopPropagation();
      if (onSearch) {
        if (e.key === "ArrowDown") focusOption(panel, 0);
        return;
      }
      if (e.key === "ArrowUp" && index <= 0 && search) search.focus();
      else focusOption(panel, e.key === "ArrowDown" ? index + 1 : index - 1);
    } else if ((e.key === "Home" || e.key === "End") && !onSearch) {
      e.preventDefault();
      focusOption(panel, e.key === "Home" ? 0 : inputs.length - 1);
    } else if (e.key === "Enter" && index !== -1) {
      e.preventDefault();
      e.stopPropagation();
      const input = inputs[index];
      if (input.type === "radio") {
        const trigger = openPanel.trigger;
        if (!input.checked) {
          input.checked = true;
          input.dispatchEvent(new Event("change", { bubbles: true }));
        }
        if (openPanel) closeAndReturn();
        else trigger.focus(); // a picker that closed its own panel on the change
      } else {
        input.checked = !input.checked;
        input.dispatchEvent(new Event("change", { bubbles: true }));
      }
    } else if (e.key === "Enter" && e.target.matches(".multiselect-search-input")) {
      // Enter in the search box picks the first match and never submits the form the options belong to.
      e.preventDefault();
      const first = inputs[0];
      if (!first) return;
      if (first.type === "radio") {
        first.checked = true;
        first.dispatchEvent(new Event("change", { bubbles: true }));
        if (openPanel) closeAndReturn();
      } else {
        first.checked = !first.checked;
        first.dispatchEvent(new Event("change", { bubbles: true }));
      }
    } else if (index !== -1 && search && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && e.key !== " ") {
      // Typing on an option goes on in the search box.
      search.focus();
    }
  }, true);

  document.addEventListener("input", (e) => {
    if (!e.target.matches || !e.target.matches(".multiselect-search-input, .ms-merged .multiselect-new-input")) return;
    const panel = e.target.closest(".multiselect-panel");
    if (!panel) return;
    const wrapper = openPanel && openPanel.panel === panel ? openPanel.anchor : null;
    if (wrapper && wrapper.dataset.msRemote) {
      remoteSearch(panel, wrapper, e.target.value.trim());
      return;
    }
    applySearchFilter(panel, e.target.value.trim());
  });

  // Server-searched dropdowns: `data-ms-remote` is a JSON endpoint taking `q` and the chosen values as `selected`
  // and returning [{uid, name}]. The panel keeps the chosen options and swaps the rest for the matches, so a
  // library of thousands is never sent whole.
  const remoteTimers = new WeakMap();
  function remoteSearch(panel, wrapper, text) {
    clearTimeout(remoteTimers.get(panel));
    remoteTimers.set(panel, setTimeout(() => {
      const params = new URLSearchParams({ q: text });
      panel.querySelectorAll(".multiselect-option input:checked").forEach((i) => params.append("selected", i.value));
      fetch(wrapper.dataset.msRemote + "?" + params, { headers: { "X-Requested-With": "fetch" } })
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error("search failed"))))
        .then((items) => {
          panel.querySelectorAll(".multiselect-option").forEach((row) => {
            const input = row.querySelector("input");
            if (input && !input.checked) row.remove();
          });
          const present = new Set(Array.from(panel.querySelectorAll(".multiselect-option input")).map((i) => i.value));
          items.forEach((item) => {
            if (present.has(item.uid)) return;
            const label = document.createElement("label");
            label.className = "multiselect-option";
            const input = document.createElement("input");
            input.type = wrapper.dataset.msMode === "single" ? "radio" : "checkbox";
            input.name = wrapper.dataset.msName;
            input.value = item.uid;
            if (wrapper.dataset.msForm) input.setAttribute("form", wrapper.dataset.msForm);
            const name = document.createElement("span");
            name.textContent = item.name;
            label.append(input, name);
            panel.appendChild(label);
          });
        })
        .catch(() => window.ccToast({ message: "Search failed", variant: "error" }));
    }, 150));
  }

  window.addEventListener("resize", () => {
    if (openPanel) position(openPanel.panel, openPanel.trigger);
  });

  function updateMsSummary(ms) {
    const summary = ms.querySelector(".ms-summary");
    if (!summary) return;
    // The trigger (and its .ms-summary) never moves, but the panel -- and
    // every radio/checkbox inside it -- does once opened (portaled to
    // #multiselect-portal). `resolvePanel(ms)` finds it either way instead
    // of assuming it's still a plain descendant of `ms`.
    const panel = resolvePanel(ms);
    const mode = ms.dataset.msMode || "filter";
    if (ms.classList.contains("ms-pill-summary")) { // the choices show as their own pills
      const picked = panel ? Array.from(panel.querySelectorAll("input:checked")).map((i) => i.closest(".multiselect-option")).filter(Boolean) : [];
      const pills = picked.map((row) => row.querySelector(".pill-static, .cell-tag")).filter(Boolean);
      if (pills.length > 1) { // two or more: a count, so the trigger stays one line
        const noun = (ms.dataset.msLabel || "selected").trim();
        summary.textContent = pills.length + " " + (/s$/.test(noun) || noun === "selected" ? noun : noun + "s");
        return;
      }
      if (pills.length) {
        summary.replaceChildren(...pills.flatMap((p) => [p.cloneNode(true), document.createTextNode(" ")]));
        return;
      }
      summary.textContent = mode === "single" ? window.t("Select") : ms.dataset.msEmpty || "No " + (ms.dataset.msLabel || "selection");
      return;
    }
    if (mode === "single") {
      const checked = panel ? panel.querySelector('input[type="radio"]:checked') : null;
      const row = checked ? checked.closest(".multiselect-option") : null;
      const label = row ? row.querySelector("span:last-child") : null;
      summary.textContent = label ? label.textContent : "Select";
      return;
    }
    const boxes = panel ? panel.querySelectorAll('input[type="checkbox"]') : [];
    if (mode === "names") {
      const names = Array.from(boxes)
        .filter((b) => b.checked)
        .map((b) => {
          const row = b.closest(".multiselect-option");
          const span = row ? row.querySelector("span:last-child") : null;
          return span ? span.textContent.trim() : "";
        })
        .filter(Boolean);
      summary.textContent = names.length ? names.join(", ") : ms.dataset.msEmpty || "None";
      return;
    }
    const on = Array.from(boxes).filter((b) => b.checked);
    const checked = on.length;
    // One pick reads as its own name; two or more as a count.
    const oneName = () => {
      const row = on[0].closest(".multiselect-option");
      const span = row ? row.querySelector("span:last-child") : null;
      return span ? span.textContent.trim() : "";
    };
    if (mode === "select") {
      summary.textContent = checked === 0 ? ms.dataset.msEmpty || "No " + (ms.dataset.msLabel || "selection") : checked === 1 ? oneName() || "1 selected" : checked + " selected";
    } else {
      summary.textContent = checked === 0 || checked === boxes.length ? window.t("All") : checked === 1 ? oneName() || "1 selected" : checked + " selected";
    }
  }
  // Resolves the `.widget-list-multiselect` wrapper an input belongs to --
  // a plain `.closest()` from the input only works while its panel is
  // still in its original spot in the DOM. Once opened, the panel (and
  // every input inside it) lives in #multiselect-portal instead, outside
  // the wrapper entirely, so `.closest()` from inside it would find
  // nothing; fall back to the currently-open panel's remembered anchor in
  // that case.
  function wrapperFor(input) {
    return input.closest(".widget-list-multiselect") || (openPanel && openPanel.panel.contains(input) ? openPanel.anchor : null);
  }

  document.addEventListener("change", (e) => {
    if (e.target.matches && e.target.matches("[data-change-submit]") && e.target.form) {
      const form = e.target.form;
      // A setting saved by changing it reloads the page; say so once the page is back.
      const overlay = document.getElementById("modal-overlay");
      const inModal = overlay && overlay.contains(form);
      if (form.method === "post" && !inModal && !form.matches("[data-cc-change], [data-smart-form]") && window.ccToastNext) {
        window.ccToastNext({ message: "Saved" });
      }
      form.requestSubmit();
    }
  });

  document.addEventListener("change", (e) => {
    const ms = wrapperFor(e.target);
    if (!ms) return;
    updateMsSummary(ms);
    // Single-select (View/Range/the reworked Priority/Status): picking an
    // option is a complete choice, not one tick among several -- close
    // the panel right away instead of staying open for more picks like
    // the multiselect does.
    if (ms.dataset.msMode === "single" && e.target.type === "radio" && openPanel && openPanel.anchor === ms) {
      closeOpenPanel();
    }
  });

  // Handle "New shelf..." input in multiselect -- when user types a new
  // label and presses Enter, add it as a selected checkbox option in the
  // dropdown so it can be combined with other labels before form submit.
  document.addEventListener("keydown", (e) => {
    const input = e.target.closest(".multiselect-new-input");
    if (!input || e.key !== "Enter") return;
    e.preventDefault();
    const value = input.value.trim();
    if (!value) return;
    const panel = input.closest(".multiselect-panel");
    if (!panel) return;
    const ms = panel.closest(".multiselect") || (openPanel && openPanel.panel === panel ? openPanel.anchor : null);
    if (!ms) return;
    const isSingle = ms.dataset.msMode === "single";
    const msName = isSingle ? input.name.replace(/_new$/, "") : input.name;
    // Merged search-and-add box (more than 7 items): Enter on a name that
    // already exists picks that option instead of adding a duplicate.
    const merged = input.closest(".ms-merged");
    if (merged) {
      const existing = Array.from(panel.querySelectorAll(".multiselect-option:not(.multiselect-new-option)")).find((row) => {
        const label = row.querySelector("span:last-child");
        return label && label.textContent.trim().toLowerCase() === value.toLowerCase();
      });
      if (existing) {
        const box = existing.querySelector("input");
        if (box && !box.disabled) {
          box.checked = true;
          box.dispatchEvent(new Event("change", { bubbles: true }));
        }
        input.value = "";
        applySearchFilter(panel, "");
        updateMsSummary(ms);
        return;
      }
    }
    const formId = input.getAttribute("form");
    const newOption = document.createElement("label");
    newOption.className = "multiselect-option";
    const checkbox = document.createElement("input");
    checkbox.type = isSingle ? "radio" : "checkbox";
    checkbox.name = msName;
    checkbox.value = value;
    checkbox.checked = true;
    if (formId) checkbox.setAttribute("form", formId);
    const span = document.createElement("span");
    span.textContent = value;
    newOption.appendChild(checkbox);
    newOption.appendChild(span);
    const newOptionWrapper = input.closest(".multiselect-new-option");
    if (newOptionWrapper && newOptionWrapper.classList.contains("ms-merged")) {
      newOptionWrapper.parentNode.insertBefore(newOption, newOptionWrapper.nextElementSibling.nextSibling);
      applySearchFilter(panel, "");
    } else if (newOptionWrapper) {
      newOptionWrapper.parentNode.insertBefore(newOption, newOptionWrapper);
    } else {
      panel.appendChild(newOption);
    }
    input.value = "";
    updateMsSummary(ms);
    // Close the panel right away for single mode, same as a real mouse
    // click on a radio already does (the generic `change` listener above,
    // `ms.dataset.msMode === "single" && e.target.type === "radio"`) --
    // that listener doesn't fire here since `checkbox.checked = true` is
    // a plain property assignment, not a user interaction, and never
    // dispatches a `change` event on its own. Without this, a single-mode
    // pick made via Enter gave no visible confirmation at all (summary
    // text updates, but behind an still-open panel the user's looking
    // at) -- part of the same "doesn't look like the first Enter did
    // anything" report as the preventDefault fix above. List/select/names
    // mode deliberately stays open (same as a real checkbox click there),
    // so more than one new item can be typed in a row without reopening.
    if (isSingle) closeOpenPanel();
  });

  document.querySelectorAll(".widget-list-multiselect").forEach(updateMsSummary);
})();

(function () {
  const grid = document.getElementById("dashboard-grid");
  if (!grid) return;

  const MOBILE_BREAKPOINT = 720; // matches every other collapsing layout in this app
  const MEDIUM_BREAKPOINT = 1000;
  const GAP = 16; // var(--space-4) -- see style.css's design tokens

  function effectiveSpan(card, maxCols) {
    const raw = Math.max(1, parseInt(card.dataset.span, 10) || maxCols);
    if (raw === 3 && window.innerWidth > MOBILE_BREAKPOINT && window.innerWidth <= MEDIUM_BREAKPOINT) {
      return Math.min(maxCols, 6);
    }
    return Math.min(maxCols, raw);
  }

  function cardIsVisible(card) {
    // data-delete-undo (app.js's generic delete handler, used on every
    // widget delete form) hides a row by setting display:none directly,
    // no page reload -- an already-hidden card shouldn't still claim
    // column space it no longer occupies on screen.
    return card.style.display !== "none";
  }

  // Strict row wrapping (shared by the dry-run and the real pass below) --
  // walks cards in DOM order, starting a new row whenever the next card's
  // span would overflow the current row's remaining columns out of
  // `cols` (same wrapping a normal CSS grid/flex-wrap would do). Pure
  // index math, no pixel sizes or DOM involved, so it's cheap to run
  // twice: once just to find out how many of the `cols` virtual columns
  // this particular set of cards actually ends up touching (see
  // effectiveCols below), and again for real once that number is known.
  function packRows(cards, cols, spanOf) {
    const rows = [];
    let row = [];
    let rowWidth = 0;
    cards.forEach((card) => {
      const span = spanOf(card, cols);
      if (row.length && rowWidth + span > cols) {
        rows.push(row);
        row = [];
        rowWidth = 0;
      }
      row.push({ card, span });
      rowWidth += span;
    });
    if (row.length) rows.push(row);
    return rows;
  }

  function layout() {
    const cards = Array.from(grid.children).filter((el) => el.classList.contains("widget-card") && cardIsVisible(el));
    if (!cards.length) {
      grid.style.height = "";
      return;
    }
    const containerWidth = grid.clientWidth;
    const maxCols = window.innerWidth <= MOBILE_BREAKPOINT ? 1 : 12;
    const dryRows = packRows(cards, maxCols, effectiveSpan);
    let cols = 1;
    dryRows.forEach((row) => {
      cols = Math.max(cols, row.reduce((sum, entry) => sum + entry.span, 0));
    });
    const colWidth = (containerWidth - GAP * (cols - 1)) / cols;

    // Re-pack against the real `cols` (not `maxCols`) -- effectiveSpan
    // clamps to whichever column count it's given, so a span could clamp
    // differently here than it did in the dry run above.
    const rows = packRows(cards, cols, effectiveSpan);

    const colBottom = new Array(cols).fill(0);
    rows.forEach((row) => {
      let colStart = 0;
      const entries = row.map(({ card, span }) => {
        const width = span * colWidth + (span - 1) * GAP;
        card.style.width = `${width}px`;
        card.style.height = "";
        const entry = { card, span, width, colStart };
        colStart += span;
        return entry;
      });
      entries.forEach((entry) => {
        entry.height = entry.card.offsetHeight;
      });
      entries.forEach((entry) => {
        const spanned = colBottom.slice(entry.colStart, entry.colStart + entry.span);
        const top = Math.max(0, ...spanned);
        entry.card.style.left = `${entry.colStart * (colWidth + GAP)}px`;
        entry.card.style.top = `${top}px`;
        const bottom = top + entry.height + GAP;
        for (let c = entry.colStart; c < entry.colStart + entry.span; c += 1) colBottom[c] = bottom;
      });
    });

    // Every column's bottom carries one trailing GAP past its last card --
    // strip it back off so the grid doesn't reserve an extra gap.
    grid.style.height = `${Math.max(0, Math.max(...colBottom) - GAP)}px`;
  }

  let rafId = null;
  function scheduleLayout() {
    if (rafId) return;
    rafId = requestAnimationFrame(() => {
      rafId = null;
      layout();
    });
  }

  new MutationObserver(scheduleLayout).observe(grid, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["style", "class", "data-span"],
  });

  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(layout, 150);
  });

  layout();
})();

// Dashboard widget drag-to-reorder (dashboard.html, edit mode only) --
// replaces the old move-up/move-down buttons, which cost one full page
// reload per single-step move. Pointer Events (mouse + touch in one
// listener), same optimistic-drag-then-background-POST shape as Kanban's
// drag-and-drop (tasks_board.js) -- the widget grid is 2D (spans of 1-6
// out of 6 columns, more than one widget per row), so instead of Kanban's
// simpler "which column" hit-test, this finds whichever widget card is
// actually under the pointer and inserts before/after it depending on
// which half of that card's box the pointer is in.
(function () {
  const grid = document.getElementById("dashboard-grid");
  if (!grid || !grid.classList.contains("is-editing")) return;

  const DRAG_THRESHOLD = 6;
  const EDGE_ZONE = 0.2;
  let dragCard = null;
  let dragOrigin = null;
  let dragPointerId = null;
  let startX = 0;
  let startY = 0;
  let dragging = false;
  let stackTargetEl = null;

  function cardAtPoint(x, y) {
    dragCard.style.visibility = "hidden";
    const el = document.elementFromPoint(x, y);
    dragCard.style.visibility = "";
    return el ? el.closest(".widget-card") : null;
  }

  function setStackTarget(el) {
    if (stackTargetEl === el) return;
    if (stackTargetEl) stackTargetEl.classList.remove("is-stack-target");
    stackTargetEl = el;
    if (stackTargetEl) stackTargetEl.classList.add("is-stack-target");
  }

  function reorderPreview(x, y) {
    const target = cardAtPoint(x, y);
    if (!target || target === dragCard) {
      setStackTarget(null);
      return;
    }
    const r = target.getBoundingClientRect();
    // The grid has more than one card per row (widths vary: third/half/
    // two_thirds/full), so this can't just compare y against the
    // target's vertical midpoint -- that only ever answers "above or
    // below", which is why dragging rightward within the same row used
    // to silently do nothing (the target "below" test was never true
    // for a card beside you) while dragging leftward happened to work
    // (you were dropping into the row above). If the pointer is within
    // the target's own row band, decide left/right off its horizontal
    // position instead; only fall back to above/below once the pointer
    // has actually left that row.
    const sameRow = y >= r.top && y <= r.bottom;
    const frac = sameRow ? (x - r.left) / r.width : (y - r.top) / r.height;

    // A drop-onto-stack target can't itself be the card currently being
    // dragged, and dragging a stack container itself is reorder-only
    // (stacks can't be stacked -- see stack_widget's own 400 for that,
    // matched here so the highlight never promises something the drop
    // would then reject).
    const canStackOnto = !dragCard.classList.contains("widget-stack");
    if (canStackOnto && frac > EDGE_ZONE && frac < 1 - EDGE_ZONE) {
      setStackTarget(target);
      return;
    }
    setStackTarget(null);
    const before = frac < 0.5;
    target.parentElement.insertBefore(dragCard, before ? target : target.nextSibling);
  }

  // Takes the dropped card element itself, not just its uid -- endDrag
  // below nulls out the `dragCard` closure variable *before* calling
  // this (so a stray pointer event arriving during the await can't
  // still see a stale in-progress drag), which used to mean this
  // function's own `dragCard.previousElementSibling` read `null`'s
  // sibling and threw on every single drop, silently, inside the
  // pointerup handler -- the reorder never actually reached the server,
  // no error surfaced anywhere, it just looked like dragging did
  // nothing. Passing the already-captured element sidesteps that
  // entirely.
  async function persistOrder(card, origin) {
    const afterEl = card.previousElementSibling;
    const afterUid = afterEl && afterEl.classList.contains("widget-card") ? afterEl.dataset.uid : "";
    try {
      const resp = await fetch(`/dashboard/widgets/${card.dataset.uid}/reorder`, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: `after_uid=${encodeURIComponent(afterUid)}`,
      });
      if (!resp.ok) throw new Error("reorder failed");
    } catch (err) {
      window.ccToast({ message: "Could not save the new order", variant: "error" });
      if (origin && origin.parent) origin.parent.insertBefore(card, origin.next && origin.next.parentElement === origin.parent ? origin.next : null);
    }
  }

  async function persistStack(uid, targetUid) {
    // Unlike reorder/resize, stacking changes the actual card structure
    // (a brand-new stack container wrapping two nested widgets, or an
    // existing one gaining a member) -- rebuilding that in JS would mean
    // duplicating the whole widget_inner macro's HTML client-side. A
    // reload is the honest option here rather than a half-right DOM
    // patch that doesn't actually look like what the Filters panel/
    // resize handle/delete button expect the page to look like next.
    try {
      const resp = await fetch(`/dashboard/widgets/${uid}/stack-onto`, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: `target_uid=${encodeURIComponent(targetUid)}`,
      });
      if (!resp.ok) throw new Error("stack failed");
      window.location.reload();
    } catch (err) {
      window.ccToast({ message: "Could not stack that widget. Try again.", variant: "error", duration: 2200 });
    }
  }

  function endDrag(e) {
    if (!dragCard || e.pointerId !== dragPointerId) return;
    const card = dragCard;
    const wasDragging = dragging;
    const targetEl = stackTargetEl;
    card.classList.remove("is-dragging");
    setStackTarget(null);
    dragCard = null;
    dragging = false;
    dragPointerId = null;
    if (!wasDragging) return;
    if (targetEl) {
      persistStack(card.dataset.uid, targetEl.dataset.uid);
    } else {
      persistOrder(card, dragOrigin);
    }
  }

  grid.querySelectorAll(".widget-drag-handle").forEach((handle) => {
    handle.addEventListener("pointerdown", (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      dragCard = handle.closest(".widget-card");
      if (!dragCard) return;
      dragOrigin = { parent: dragCard.parentElement, next: dragCard.nextElementSibling };
      dragPointerId = e.pointerId;
      startX = e.clientX;
      startY = e.clientY;
      dragging = false;
      // Capture on the grid itself, not the handle. reorderPreview()
      // relocates dragCard (and the handle inside it) elsewhere in the
      // DOM every time the pointer crosses into another card -- browsers
      // treat that detach+reattach as the captured element having left
      // the document and silently drop capture, which fired
      // "lostpointercapture" mid-drag and made the card deselect itself
      // the instant you moved it. The grid element is never itself
      // moved, so capturing there survives every reorder.
      grid.setPointerCapture(e.pointerId);
    });
  });

  grid.addEventListener("pointermove", (e) => {
    if (!dragCard || e.pointerId !== dragPointerId) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    if (!dragging) {
      if (Math.abs(dx) < DRAG_THRESHOLD && Math.abs(dy) < DRAG_THRESHOLD) return;
      dragging = true;
      dragCard.classList.add("is-dragging");
    }
    reorderPreview(e.clientX, e.clientY);
  });

  grid.addEventListener("pointerup", endDrag);
  grid.addEventListener("pointercancel", endDrag);
  // Belt-and-suspenders: if capture is ever lost for a reason other than
  // pointerup/pointercancel, this still guarantees the card doesn't get
  // stuck at 50% opacity forever. endDrag() is idempotent (guarded on
  // dragCard being non-null), so this can't double-fire persistOrder
  // alongside a normal pointerup.
  grid.addEventListener("lostpointercapture", endDrag);
})();


(function () {
  const stacks = document.querySelectorAll(".dashboard-grid.is-editing .widget-stack");
  if (!stacks.length) return;

  const DRAG_THRESHOLD = 6;

  stacks.forEach((stack) => {
    let dragItem = null;
    let dragOrigin = null;
    let dragPointerId = null;
    let startX = 0;
    let startY = 0;
    let dragging = false;

    function itemAtPoint(y) {
      dragItem.style.visibility = "hidden";
      const el = document.elementFromPoint(stack.getBoundingClientRect().left + 1, y);
      dragItem.style.visibility = "";
      return el ? el.closest(".widget-stack-item") : null;
    }

    function reorderPreview(y) {
      const target = itemAtPoint(y);
      if (!target || target === dragItem || !stack.contains(target)) return;
      const r = target.getBoundingClientRect();
      const before = y < r.top + r.height / 2;
      target.parentElement.insertBefore(dragItem, before ? target : target.nextSibling);
    }

    // Takes the dropped item element itself, not just its uid -- same
    // bug as the top-level grid drag had (see its own persistOrder's
    // comment): endDrag nulls the `dragItem` closure variable *before*
    // calling this, so reading `dragItem.previousElementSibling` in here
    // was reading null's sibling and throwing on every single drop,
    // silently, inside the pointerup handler -- the reorder never
    // actually reached the server. Passing the already-captured element
    // sidesteps that.
    async function persistOrder(item, origin) {
      const afterEl = item.previousElementSibling;
      const afterUid = afterEl && afterEl.classList.contains("widget-stack-item") ? afterEl.dataset.uid : "";
      try {
        const resp = await fetch(`/dashboard/widgets/${item.dataset.uid}/reorder`, {
          method: "POST",
          headers: { "Content-Type": "application/x-www-form-urlencoded" },
          body: `after_uid=${encodeURIComponent(afterUid)}`,
        });
        if (!resp.ok) throw new Error("reorder failed");
      } catch (err) {
        window.ccToast({ message: "Could not save the new order", variant: "error" });
        if (origin && origin.parent) origin.parent.insertBefore(item, origin.next && origin.next.parentElement === origin.parent ? origin.next : null);
      }
    }

    function endDrag(e) {
      if (!dragItem || e.pointerId !== dragPointerId) return;
      const item = dragItem;
      const wasDragging = dragging;
      item.classList.remove("is-dragging");
      dragItem = null;
      dragging = false;
      dragPointerId = null;
      if (wasDragging) persistOrder(item, dragOrigin);
    }

    stack.querySelectorAll(".widget-stack-drag-handle").forEach((handle) => {
      handle.addEventListener("pointerdown", (e) => {
        if (e.button !== undefined && e.button !== 0) return;
        dragItem = handle.closest(".widget-stack-item");
        if (!dragItem) return;
        dragOrigin = { parent: dragItem.parentElement, next: dragItem.nextElementSibling };
        dragPointerId = e.pointerId;
        startX = e.clientX;
        startY = e.clientY;
        dragging = false;
        // Same lesson as the top-level grid drag above: capture on
        // `stack` (never itself relocated) rather than the handle
        // (relocated by reorderPreview's insertBefore on every crossing),
        // so capture survives every reorder instead of silently
        // releasing mid-drag.
        stack.setPointerCapture(e.pointerId);
      });
    });

    stack.addEventListener("pointermove", (e) => {
      if (!dragItem || e.pointerId !== dragPointerId) return;
      const dx = e.clientX - startX;
      const dy = e.clientY - startY;
      if (!dragging) {
        if (Math.abs(dx) < DRAG_THRESHOLD && Math.abs(dy) < DRAG_THRESHOLD) return;
        dragging = true;
        dragItem.classList.add("is-dragging");
      }
      reorderPreview(e.clientY);
    });

    stack.addEventListener("pointerup", endDrag);
    stack.addEventListener("pointercancel", endDrag);
    stack.addEventListener("lostpointercapture", endDrag);
  });
})();


// Action menu (three-dot dropdown for status cards) -- lightweight,
// accessible dropdown that closes on outside click/Escape/scroll and
// supports keyboard navigation. On open the panel is DETACHED to
// document.body (the same portal technique #color-popover /
// #multiselect-portal use): .status-card:hover carries a transform, and
// a transformed ancestor becomes the containing block for position:fixed
// descendants -- a panel left inside the card would be positioned
// relative to the card and teleport as hover toggles, and its clicks
// would still bubble into the wrapping <a>. At body level there is no
// transformed ancestor, so fixed coordinates mean the real viewport.
(function () {
  let activeMenu = null; // { trigger, panel } -- at most one open at a time

  function closeMenu() {
    if (!activeMenu) return;
    const { panel, trigger } = activeMenu;
    if (activeMenu.release) activeMenu.release();
    panel.classList.remove("is-open");
    panel.querySelectorAll("[data-cc-temp]").forEach((el) => el.remove()); // a phone's "Select", added for this opening only
    // Return the panel to where the template put it.
    if (panel.__ccHome && panel.__ccHome.parent && panel.__ccHome.parent.isConnected) {
      panel.__ccHome.parent.insertBefore(panel, panel.__ccHome.next);
    }
    trigger.setAttribute("aria-expanded", "false");
    activeMenu = null;
  }

  function showMenu(menu, point) {
    closeMenu();
    const { trigger, panel } = menu;
    if (!panel.__ccHome) {
      panel.__ccHome = { parent: panel.parentNode, next: panel.nextSibling };
    }
    document.body.appendChild(panel);
    panel.classList.add("is-open");
    // Right-aligned below its button, flipped above or to the other edge when that has more room (rule F15);
    // a right click puts it at the pointer instead.
    window.CCUI.place(panel, point ? { anchor: trigger, point } : { anchor: trigger, align: "end" });
    trigger.setAttribute("aria-expanded", "true");
    menu.release = window.CCUI.floating.open(closeMenu, { panel, anchor: trigger });
    activeMenu = menu;
  }

  function handleKeydown(e, menu) {
    const items = Array.from(menu.panel.querySelectorAll(".action-menu-item"));
    const currentIndex = items.indexOf(document.activeElement);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      closeMenu();
      menu.trigger.focus();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      (items[currentIndex + 1] || items[0])?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      (items[currentIndex - 1] || items[items.length - 1])?.focus();
    } else if (e.key === "Home") {
      e.preventDefault();
      items[0]?.focus();
    } else if (e.key === "End") {
      e.preventDefault();
      items[items.length - 1]?.focus();
    }
  }

  document.addEventListener("click", (e) => {
    if (!activeMenu) return;
    if (activeMenu.panel.contains(e.target) || activeMenu.trigger.contains(e.target)) return;
    closeMenu();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Tab" || !activeMenu) return;
    // Focus goes back to the trigger first, so Tab moves on from it (the panel lives at body level, outside any modal).
    if (activeMenu.panel.contains(document.activeElement)) activeMenu.trigger.focus();
    closeMenu();
  });

  // A fixed panel doesn't follow page scroll -- closing on any scroll
  // beats leaving it stranded next to content that has moved on.
  document.addEventListener("scroll", () => closeMenu(), true);

  function initActionMenus() {
    document.querySelectorAll(".action-menu").forEach((root) => {
      if (root.__ccMenu) return; // idempotent across pagereveal (a copied data-menu-bound attribute carries no handlers)
      root.dataset.menuBound = "1";
      const trigger = root.querySelector(".action-menu-trigger");
      const panel = root.querySelector(".action-menu-panel");
      if (!trigger || !panel) return;

      trigger.setAttribute("aria-haspopup", "true");
      trigger.setAttribute("aria-expanded", "false");

      const menu = { trigger, panel }; // ONE stable identity -- the toggle
      root.__ccMenu = menu; // a right click on the row opens this same menu (below)
      // below compares object identity, so a per-click literal would never
      // match activeMenu and the menu could open but never close.
      trigger.addEventListener("click", (e) => {
        e.preventDefault(); // keep the wrapping status-card <a> from navigating
        e.stopPropagation();
        if (activeMenu === menu) closeMenu();
        else {
          showMenu(menu);
          // A keyboard press (detail 0) puts focus on the first item, so the arrows work at once.
          if (e.detail === 0) panel.querySelector(".action-menu-item")?.focus();
        }
      }, true);
      trigger.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowDown" || activeMenu === menu) return;
        e.preventDefault();
        showMenu(menu);
        panel.querySelector(".action-menu-item")?.focus();
      });

      panel.addEventListener("keydown", (e) => handleKeydown(e, { trigger, panel }));

      // Any action closes the menu -- including plain anchor items (the
      // Export…/Import…/Restore a file…/Reset database dialog triggers),
      // which otherwise stayed open behind the opened modal overlay. The
      // click still completes: closing only re-homes the panel, the
      // activated item keeps working.
      panel.addEventListener("click", () => closeMenu());

      panel.querySelectorAll("form").forEach((form) => {
        form.addEventListener("submit", () => closeMenu());
      });
    });
  }

  // A right click on a row opens the row's own ⋯ menu at the pointer, on every page (audit 2026-12-16, 4A), as
  // Drive and Finder do. Pages with their own right-click menu (Explorer, Sound, Pineart) take the event first.
  // Text fields, links' chosen text, Shift and the header keep the browser's menu. A long press on a phone opens the
  // same menu; on rows that can be selected it starts with Select, which begins picking rows (touch_select.js).
  function rowMenuAt(target) {
    const main = target.closest("main");
    if (!main || target.closest("#modal-overlay, .header-bar, header, .action-menu-panel, input, textarea, select, [contenteditable], video, audio")) return null;
    for (let el = target; el && el !== main; el = el.parentElement) {
      if (el.matches(".card, .contact-list, ul, ol, table, tbody, section, [data-region]")) return null; // a list, not a row
      const menus = el.querySelectorAll(".action-menu");
      if (menus.length > 1) return null; // above the row: a list of rows
      if (menus.length === 1) {
        if (!menus[0].__ccMenu) initActionMenus(); // a list redrawn by its page's own script binds its menus late
        return menus[0].__ccMenu ? { row: el, menu: menus[0].__ccMenu } : null;
      }
    }
    return null;
  }

  // An event or a task that has no ⋯ of its own (the calendar's events, Home's rows) shows its window's ⋯ menu,
  // fetched as a hover fetches the window ahead, with Open first. Its forms are sent in the background; the page
  // then refreshes the part that changed, or reloads.
  const BORROW = 'a[data-modal][href^="/events/"], a[data-modal][href^="/tasks/"]';
  let borrowSeq = 0;
  function borrowLink(target) {
    const link = target.closest(BORROW);
    if (!link || !link.closest("main") || link.closest("#modal-overlay, .header-bar, header, .action-menu-panel, .action-menu")) return null;
    return link;
  }
  function menuItem(tag, iconName, label) {
    const item = document.createElement(tag);
    item.className = "action-menu-item";
    item.setAttribute("role", "menuitem");
    item.innerHTML = '<svg class="icon icon-sm" aria-hidden="true"><use href="#icon-' + iconName + '"></use></svg> ';
    item.appendChild(document.createTextNode(label));
    return item;
  }
  async function showBorrowed(link, point) {
    const url = link.getAttribute("href");
    const seq = ++borrowSeq;
    let html = "";
    try {
      html = await (window.ccPrefetch ? window.ccPrefetch.text(url) : fetch(url).then((resp) => resp.text()));
    } catch (err) {
      return;
    }
    if (seq !== borrowSeq) return; // another right click came first
    document.querySelectorAll("[data-cc-borrowed]").forEach((el) => el.remove());
    const source = new DOMParser().parseFromString(html, "text/html").querySelector(".modal-view-menu .action-menu-panel");
    const root = document.createElement("div");
    root.className = "action-menu";
    root.hidden = true;
    root.setAttribute("data-cc-borrowed", "");
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "action-menu-trigger";
    trigger.tabIndex = -1;
    const panel = document.createElement("div");
    panel.className = "action-menu-panel";
    panel.setAttribute("role", "menu");
    const first = document.createElement("div");
    first.className = "action-menu-section";
    const open = menuItem("a", "external-link", window.t("Open"));
    open.href = url;
    open.setAttribute("data-modal", "");
    first.appendChild(open);
    panel.appendChild(first);
    if (source) {
      source.querySelectorAll(".action-menu-section").forEach((section) => {
        // Buttons that only the window's own script knows what to do with stay behind.
        section.querySelectorAll('button.action-menu-item:not([type="submit"])').forEach((b) => b.remove());
        if (section.querySelector(".action-menu-item")) panel.appendChild(document.importNode(section, true));
      });
    }
    root.append(trigger, panel);
    document.body.appendChild(root);
    const menu = { trigger, panel };
    root.__ccMenu = menu;
    panel.addEventListener("click", () => closeMenu());
    panel.addEventListener("keydown", (e) => handleKeydown(e, menu));
    panel.addEventListener("submit", (e) => {
      const form = e.target;
      if (!(form instanceof HTMLFormElement) || form.hasAttribute("data-modal-follow") || form.hasAttribute("data-confirm-sheet")) return; // the page's own handlers
      e.preventDefault();
      e.stopPropagation();
      fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) })
        .then((resp) => {
          if (!resp.ok) throw new Error("not ok");
          const type = form.getAttribute("data-cc-change");
          const action = /\/delete/.test(form.action) ? "delete" : "edit";
          if (!(type && window.ccApi && window.ccApi.dispatchChange && window.ccApi.dispatchChange({ type, action }))) window.location.reload();
        })
        .catch(() => window.ccToast({ message: window.t("Not saved. Try again."), variant: "error" }));
    }, true);
    showMenu(menu, point);
  }

  document.addEventListener("contextmenu", (e) => {
    if (e.defaultPrevented || e.shiftKey || String(window.getSelection() || "").trim()) return;
    const found = e.target.closest ? rowMenuAt(e.target) : null;
    if (!found) {
      const link = e.target.closest ? borrowLink(e.target) : null;
      if (!link) return;
      e.preventDefault();
      showBorrowed(link, { x: e.clientX, y: e.clientY });
      return;
    }
    e.preventDefault();
    closeMenu();
    const touch = e.pointerType ? e.pointerType === "touch" : window.matchMedia("(hover: none)").matches;
    const box = touch ? found.row.querySelector(".row-select") : null;
    if (box && !box.checked && window.ccTouchSelect) {
      const section = document.createElement("div");
      section.className = "action-menu-section";
      section.setAttribute("data-cc-temp", "");
      const pick = menuItem("button", "check-square", window.t("Select"));
      pick.type = "button";
      pick.addEventListener("click", () => window.ccTouchSelect.toggle(box));
      section.appendChild(pick);
      found.menu.panel.prepend(section);
    }
    showMenu(found.menu, { x: e.clientX, y: e.clientY });
  });

  document.addEventListener("DOMContentLoaded", initActionMenus);
  // Cross-document view transitions swap page content without a reload --
  // pagereveal fires as the new page's content becomes live.
  document.addEventListener("pagereveal", initActionMenus);
  // A refreshed region brings new row menus, which need their handlers too.
  document.addEventListener("cc-region-refreshed", initActionMenus);
  document.addEventListener("cc-region-swapped", initActionMenus);
  window.CCActionMenu = { close: closeMenu, init: initActionMenus };
})();

// A button with data-copy puts its value on the clipboard. The fallback covers a plain-HTTP address, where the
// clipboard API is not available.
document.addEventListener("click", (e) => {
  const btn = e.target.closest && e.target.closest("[data-copy]");
  if (!btn) return;
  const text = btn.getAttribute("data-copy") || "";
  const done = () => window.ccToast && window.ccToast({ message: "Copied" });
  const fallback = () => {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    if (ok) done();
    else if (window.ccToast) window.ccToast({ message: "Could not copy; select the text and copy it by hand.", variant: "error" });
  };
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback);
  else fallback();
});
