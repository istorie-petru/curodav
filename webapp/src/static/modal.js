// Generic modal: opens a server-rendered page's `#modal-target` fragment
// in a dialog instead of navigating to it, and submits any form inside via
// fetch instead of a full page load.
//
// Deliberately does NOT duplicate any form markup -- it fetches the exact
// same URL a full-page link would (e.g. /events/new?date=...), so
// event_form.html/schedule_class_form.html/calendars_list.html stay the
// single source of truth for those fields, prefill logic, and validation.
//
// Two submit behaviors, chosen per-form:
//  - Default: a "primary" action (Save on an event/task/contact/class
//    form) -- on success, close the modal and reload the underlying page.
//    This is "I'm done, complete the action."
//  - `data-modal-keep-open` on the <form>: an incremental tweak inside an
//    ongoing management panel (calendars_list.html's per-row color/name
//    changes, delete, add) -- on success, re-fetch the modal's own URL
//    and refresh just its content in place, WITHOUT closing. The modal
//    only actually reloads the underlying page once the user explicitly
//    closes it (X, Escape, backdrop click) -- and only if something
//    inside actually changed, via `pendingReload`. This is what "modals
//    shouldn't exit while you're doing something in them" means in
//    practice: picking a color is one tweak in a session that might
//    include several, not a "finish and leave" action.
//
// Usage: any element with `data-modal="/some/url"` opens that URL as a
// modal on click instead of following its href. Elements with
// `data-modal-cancel` close the modal instead of whatever they'd
// otherwise do (a "Cancel"/"Back" link that would normally navigate).

(function () {
    function friendlyErrorMessage(text) {
      try {
        const body = JSON.parse(text);
        if (Array.isArray(body && body.detail)) {
          const msgs = body.detail.map((d) => {
            const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null;
            return field ? field + ": " + d.msg : d.msg;
          });
          if (msgs.length) return msgs.join("; ").slice(0, 150);
        } else if (typeof (body && body.detail) === "string") {
          return body.detail.slice(0, 150);
        }
      } catch (err) {
        // Not JSON -- fall through to the raw-text fallback below.
      }
      return text.slice(0, 150);
    }

    function clearFieldErrors(form) {
      form.querySelectorAll(".field.has-error").forEach((f) => f.classList.remove("has-error"));
      form.querySelectorAll(".field-error").forEach((e) => e.remove());
    }

    // Returns the messages that had no matching input (still need the
    // toast), or null if `text` isn't the FastAPI/Pydantic detail shape at
    // all (caller falls back to the unchanged raw-text toast in that case).
    function applyFieldErrors(form, text) {
      clearFieldErrors(form);
      let detail;
      try {
        const body = JSON.parse(text);
        detail = Array.isArray(body && body.detail) ? body.detail : null;
      } catch (err) {
        return null;
      }
      if (!detail) return null;
      const unmatched = [];
      let firstInvalid = null;
      for (const d of detail) {
        const fieldName = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null;
        const input = fieldName ? form.querySelector(`[name="${CSS.escape(String(fieldName))}"]`) : null;
        const field = input ? input.closest(".field") : null;
        if (!field) {
          unmatched.push(fieldName ? fieldName + ": " + d.msg : d.msg);
          continue;
        }
        field.classList.add("has-error");
        const hint = document.createElement("span");
        hint.className = "field-error";
        hint.textContent = d.msg;
        field.appendChild(hint);
        if (!firstInvalid) firstInvalid = input;
      }
      if (firstInvalid) firstInvalid.focus();
      return unmatched;
    }

    const overlay = document.getElementById("modal-overlay");
    const dialog = document.getElementById("modal-dialog");
    const header = document.getElementById("modal-header");
    const body = document.getElementById("modal-body");
    const footer = document.getElementById("modal-footer");
    const closeBtn = document.getElementById("modal-close");
    const fullBtn = document.getElementById("modal-full");
    if (!overlay || !body) return;

  let currentUrl = null;
  // Back stack: the modals visited before the current one, so Escape and
  // Cancel can walk back to the original window like a browser does.
  const modalStack = [];
  let pendingReload = false;
  let pendingChange = null;
  let pendingForceReload = false;
  let customCloseHandler = null;
  // Unsaved-changes guard (modals-and-inputs.md): the forms' values when the modal content arrived, and the element
  // that opened the modal, which gets focus back on close.
  let cleanState = null;
  let opener = null;

  // The right panel (page frame, 2026-12-12): on a list page (main[data-panel-page]) on a wide screen, an item's view window
  // docks at the right as the page's panel instead of floating over a scrim. The list stays usable next to it, a click on
  // another row swaps the panel's item, and a save inside the panel refreshes the list at once. Phones keep the bottom sheet.
  const PANEL_WIDE = window.matchMedia("(min-width: 1100px)");
  let docked = false;
  let panelRow = null; // the URL of the item the panel shows, to mark its row
  function panelPage() {
    return !!document.querySelector("main[data-panel-page]");
  }
  // The docked panel slides in from the right edge and back out (style.css "Sidebar motion"); a closing one keeps its
  // content until it is out of sight, unless something opens in it first.
  let closingPanel = null;
  function slidePanel(open) {
    if (!dialog || !dialog.animate || (window.ccMotion && window.ccMotion.still())) return null;
    return dialog.animate([{ transform: "translateX(100%)" }, { transform: "none" }],
      { duration: 200, easing: "cubic-bezier(.2, 0, 0, 1)", direction: open ? "normal" : "reverse", fill: open ? "none" : "forwards" });
  }
  function setDocked(on) {
    docked = on;
    overlay.classList.toggle("is-docked", on);
    document.body.classList.toggle("panel-docked", on);
    if (dialog) dialog.setAttribute("aria-modal", on ? "false" : "true");
  }
  function markPanelRow() {
    document.querySelectorAll(".is-panel-open").forEach((el) => el.classList.remove("is-panel-open"));
    if (!docked || !panelRow) return;
    document.querySelectorAll("main [data-modal]").forEach((a) => {
      if ((a.getAttribute("data-modal") || a.getAttribute("href")) !== panelRow) return;
      (a.closest(".contact-row-wrap, .kanban-card, tr") || a).classList.add("is-panel-open");
    });
  }
  // A change saved inside the docked panel goes to the list beside it now, not when the panel closes.
  // A view window's own form names its kind of change (data-cc-change), which an inline edit's save does not pass on.
  function flushDocked() {
    if (!docked || !pendingReload) return;
    const own = body.querySelector("form[data-cc-change]");
    const change = pendingChange || (own ? { type: own.getAttribute("data-cc-change"), action: "edit" } : null);
    if (!change || !window.ccApi || !window.ccApi.dispatchChange) return;
    if (window.ccApi.dispatchChange(change)) {
      pendingReload = false;
      pendingChange = null;
      pendingForceReload = false;
    }
  }
  document.addEventListener("cc-region-swapped", markPanelRow);
  PANEL_WIDE.addEventListener("change", () => {
    if (!docked || PANEL_WIDE.matches) return;
    setDocked(false);
    document.body.classList.add("modal-open");
  });

  function formState() {
    if (!body) return "";
    const parts = [];
    body.querySelectorAll("form").forEach((form) => {
      if (form.hasAttribute("data-modal-get") || form.hasAttribute("data-view-form") || (form.method || "").toLowerCase() === "get") return;
      for (const [k, v] of new FormData(form)) parts.push(k + "=" + (typeof v === "string" ? v : v.name + ":" + v.size));
    });
    return parts.join("&");
  }

  function markClean() {
    cleanState = formState();
  }

  // The baseline is taken at the user's first press inside the modal, after every field script has set its own
  // starting values, so a script filling a hidden field on load never counts as a change.
  ["pointerdown", "keydown"].forEach((type) => {
    document.addEventListener(type, (e) => {
      if (cleanState !== null || !overlay.classList.contains("is-open") || !e.isTrusted) return;
      if (overlay.contains(e.target) || (e.target.closest && e.target.closest("#multiselect-portal"))) markClean();
    }, true);
  });

  function isDirty() {
    return (cleanState !== null && formState() !== cleanState) || !!(window.ccViewFormEdited && window.ccViewFormEdited());
  }

  // Runs `leave` (close, or go back) at once, or after the user agrees to drop what they typed.
  function guardLeave(leave) {
    if (!isDirty()) return leave();
    const back = document.activeElement;
    if (window.ccConfirmSheet({ message: "Discard your changes?", confirmLabel: t("Discard"), onConfirm: leave }) === false) return;
    // Enter discards, Esc keeps editing and returns focus to where it was.
    const ok = document.querySelector(".toast-confirm .toast-confirm-ok");
    if (ok) {
      ok.focus();
      const onKey = (e) => {
        if (e.key !== "Escape") return;
        window.removeEventListener("keydown", onKey, true);
        if (back && back.isConnected) setTimeout(() => back.focus(), 0);
      };
      window.addEventListener("keydown", onKey, true);
    }
  }

  // Split modals (modals-and-inputs.md): the side pane folds into a strip; the choice is kept per modal kind on
  // this device. Under 720px the pane sits under the main one and starts folded.
  const PHONE = window.matchMedia("(max-width: 720px)");

  function splitKey(split) {
    return "cc-split:" + split.getAttribute("data-modal-split") + (PHONE.matches ? ":phone" : "");
  }

  function setSplitCollapsed(split, collapsed, remember) {
    split.classList.toggle("is-collapsed", collapsed);
    const toggle = split.querySelector("[data-modal-split-toggle]");
    if (toggle) {
      toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
      const label = toggle.getAttribute(collapsed ? "data-label-show" : "data-label-hide");
      toggle.setAttribute("aria-label", label);
      toggle.setAttribute("title", label);
    }
    if (dialog) dialog.classList.toggle("is-wide", !!body.querySelector(".modal-split:not(.is-collapsed), [data-modal-wide]:not(.modal-split)"));
    if (remember) {
      try {
        localStorage.setItem(splitKey(split), collapsed ? "1" : "0");
      } catch (err) { /* storage blocked: the pane just opens again next time */ }
    }
  }

  function applySplits() {
    if (!body) return;
    body.querySelectorAll(".modal-split[data-modal-split]").forEach((split) => {
      let stored = null;
      try {
        stored = localStorage.getItem(splitKey(split));
      } catch (err) { /* ignore */ }
      setSplitCollapsed(split, stored === null ? PHONE.matches : stored === "1", false);
    });
  }

  document.addEventListener("click", (e) => {
    const toggle = e.target.closest && e.target.closest("[data-modal-split-toggle]");
    if (!toggle) return;
    const split = toggle.closest(".modal-split");
    if (split) setSplitCollapsed(split, !split.classList.contains("is-collapsed"), true);
  });

  // A folded pane never hides an error: an invalid field inside it unfolds it before the browser reports it.
  document.addEventListener("invalid", (e) => {
    const split = e.target.closest && e.target.closest(".modal-split.is-collapsed");
    if (split && split.querySelector(".modal-split-side").contains(e.target)) setSplitCollapsed(split, false, false);
  }, true);

  // A window with a text editor can fill the screen (the button beside Close); Esc leaves full screen before it closes.
  function setFull(on) {
    if (!dialog) return;
    dialog.classList.toggle("is-full", on);
    if (!fullBtn) return;
    const label = on ? "Leave full screen" : "Full screen";
    fullBtn.setAttribute("aria-label", label);
    fullBtn.title = label;
    fullBtn.setAttribute("aria-pressed", on ? "true" : "false");
    fullBtn.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#icon-' + (on ? "minimize-2" : "maximize-2") + '"></use></svg>';
  }

  // Back closes what was opened (audit 2026-12-16, 1A). An item's view window or a note's window gets its own address
  // (?open=<its URL>) and history entry: the browser's Back, a mouse's back button or a phone's back gesture closes it,
  // Forward and a reload open it again, and the address can be shared. Explorer keeps its own viewer history.
  const OPEN_PARAM = "open";
  let historyOwned = false; // the open window has a history entry of its own
  let leavingByCode = false; // closeModal stepped back over that entry; its popstate is ours
  let afterBack = null; // what closeModal still has to do once that step back has landed
  function rememberable(url, fragment) {
    if (document.getElementById("explorer") || typeof url !== "string" || !url.startsWith("/") || url.startsWith("//")) return false;
    if (/\/new(\/|\?|$)/.test(url.split("#")[0])) return false; // a blank "new" window is not something to come back to
    return fragment.getAttribute("data-modal-kind") === "view" || !!fragment.querySelector("[data-modal-full]");
  }
  function addressWith(url) {
    const u = new URL(window.location.href);
    if (url) u.searchParams.set(OPEN_PARAM, url); else u.searchParams.delete(OPEN_PARAM);
    return u.pathname + u.search + u.hash;
  }
  function stateWith(url) {
    const state = Object.assign({}, history.state || {});
    if (url) state.ccOpen = url; else delete state.ccOpen;
    return state;
  }
  window.addEventListener("popstate", (e) => {
    if (leavingByCode) {
      leavingByCode = false;
      e.stopImmediatePropagation(); // the page behind did not change: its own Back handling stays out of it
      const run = afterBack;
      afterBack = null;
      if (run) run();
      return;
    }
    const want = e.state && e.state.ccOpen;
    const isOpen = overlay.classList.contains("is-open");
    if (want) {
      e.stopImmediatePropagation();
      historyOwned = true;
      if (!isOpen || want !== currentUrl) openModal(want, null, true);
      return;
    }
    if (isOpen && historyOwned) {
      e.stopImmediatePropagation();
      historyOwned = false;
      guardLeave(closeModal);
      // Kept editing after "Discard your changes?": the entry comes back, so Back asks again.
      if (overlay.classList.contains("is-open")) {
        history.pushState(stateWith(currentUrl), "", addressWith(currentUrl));
        historyOwned = true;
      }
    }
  });

  function goBackOrClose() {
    if (modalStack.length) openModal(modalStack[modalStack.length - 1], null);
    else closeModal();
  }

   function closeModal() {
     // A modal that owns a buffer record (a new contact's draft) names the
     // URL that drops it; Save has already turned it into a real record by
     // the time it closes, so the server leaves a saved record alone.
     const discard = overlay.querySelector("[data-discard-url]");
     if (discard) {
       fetch(discard.getAttribute("data-discard-url"), { method: "POST", keepalive: true });
     }
     if (customCloseHandler) {
       const handler = customCloseHandler;
       customCloseHandler = null;
       handler();
     }
     const slideOut = docked ? slidePanel(false) : null;
     overlay.classList.remove("is-open");
     document.body.classList.remove("modal-open");
     if (docked && !slideOut) setDocked(false);
     panelRow = null;
     markPanelRow();
     const clear = () => {
       body.innerHTML = "";
       if (header) header.innerHTML = "";
       if (footer) footer.innerHTML = "";
     };
     if (slideOut) {
       closingPanel = slideOut;
       slideOut.finished.then(() => {
         if (closingPanel !== slideOut) return;
         closingPanel = null;
         if (overlay.classList.contains("is-open")) return;
         overlay.classList.add("is-undocking"); // no fade of an empty window where the panel was
         setDocked(false);
         slideOut.cancel();
         clear();
         requestAnimationFrame(() => overlay.classList.remove("is-undocking"));
       }, () => {});
     } else {
       clear();
     }
     currentUrl = null;
     cleanState = null;
     modalStack.length = 0;
     dialog && dialog.classList.remove("is-wide");
     setFull(false);
     if (opener && opener.isConnected && typeof opener.focus === "function") opener.focus({ preventScroll: true });
     opener = null;
     document.dispatchEvent(new CustomEvent("cc-modal-closed"));
     const finish = () => {
       if (!pendingReload) return;
       pendingReload = false;
       const change = pendingForceReload ? null : pendingChange;
       pendingChange = null;
       pendingForceReload = false;
       if (!(change && window.ccApi && window.ccApi.dispatchChange && window.ccApi.dispatchChange(change))) {
         refreshPage();
       }
     };
     // Closed by Done, ×, Esc or a click outside: the window's history entry goes too, and a reload waits for that
     // step back to land so it reloads the page, not the window.
     if (historyOwned && history.state && history.state.ccOpen) {
       historyOwned = false;
       leavingByCode = true;
       afterBack = finish;
       history.back();
       setTimeout(() => { if (leavingByCode) { leavingByCode = false; const run = afterBack; afterBack = null; if (run) run(); } }, 600);
       return;
     }
     historyOwned = false;
     finish();
   }

   // 2026-09-24 (CSP fix): a modal URL returns a full page, and its
   // base.html head carries `<style nonce="...">` with *that response's*
   // nonce. DOMParser's document inherits this page's CSP, so parsing it
   // logged a style-src-elem violation on every modal open. Those <style>
   // blocks could never apply here anyway (wrong nonce; the accent rule is
   // already live from this page's own head), so strip them before parsing
   // rather than loosening the policy.
   const STYLE_BLOCK_RE = /<style\b[^>]*>[\s\S]*?<\/style\s*>/gi;

   function injectModalContent(html) {
     const doc = new DOMParser().parseFromString(html.replace(STYLE_BLOCK_RE, ""), "text/html");
     const fragment = doc.getElementById("modal-target");
     if (!fragment) return null;
     const inner = fragment.innerHTML;
     const temp = document.createElement("div");
     temp.innerHTML = inner;
     const hasSections = temp.querySelector(".modal-header, .modal-body, .modal-footer");
     if (hasSections) {
       if (header) {
         const h = temp.querySelector(".modal-header");
         header.innerHTML = h ? h.innerHTML : "";
         header.style.display = h ? "" : "none";
       }
       if (body) {
         const b = temp.querySelector(".modal-body");
         body.innerHTML = b ? b.innerHTML : (inner);
         body.style.display = b ? "" : "none";
       }
       if (footer) {
         const f = temp.querySelector(".modal-footer");
         footer.innerHTML = f ? f.innerHTML : "";
         footer.style.display = f ? "" : "none";
       }
     } else {
       if (header) { header.innerHTML = ""; header.style.display = "none"; }
       if (body) body.innerHTML = inner;
       if (footer) { footer.innerHTML = ""; footer.style.display = "none"; }
     }
     return fragment;
   }

   async function refreshModalContent() {
     if (!currentUrl) return;
     const resp = await fetch(currentUrl);
     const html = await resp.text();
     const fragment = injectModalContent(html);
     if (!fragment) return;
     wireContent();
     applySplits();
     stabilizeHeight(fragment);
     applyHeightTier(fragment);
     applyCoverHandle();
     animateContentSwap();
     cleanState = null;
   }

   // The first visible text field gets focus, so the user can type straight away.
  // Re-renders the page's smart regions in place; a page without any is reloaded.
  // The toast a save just raised, carried over when the page has to reload to show the change.
  let lastSaveToast = null;

  function reloadKeepingToast() {
    if (lastSaveToast && window.ccToastNext) window.ccToastNext(lastSaveToast);
    window.location.reload();
  }

  function refreshPage() {
    if (!window.ccSmartRefresh) return reloadKeepingToast();
    window.ccSmartRefresh().then((done) => { if (!done) reloadKeepingToast(); });
  }

  function focusFirstField(root) {
    const fields = root.querySelectorAll(
      "input:not([data-no-autofocus]):not([type=hidden]):not([type=radio]):not([type=checkbox]):not([type=file]), textarea:not([data-no-autofocus])"
    );
    for (const el of fields) {
      if (el.disabled || el.readOnly || !el.getClientRects().length) continue;
      el.focus();
      return;
    }
  }

  // Details opens by itself when a field inside it already holds a value, so nothing stored stays hidden.
  function openFilledDetails() {
    body.querySelectorAll("details.form-details:not([open])").forEach((d) => {
      const filled = Array.from(d.querySelectorAll("input, textarea")).some(
        (el) => /^(text|url|email|tel|number|textarea)$/.test(el.type) && !el.classList.contains("multiselect-new-input") && el.value.trim() !== ""
      );
      if (filled) d.open = true;
    });
  }

  function wireContent() {
    openFilledDetails();
    // Lets a page script (e.g. push_settings.js) set itself up on content
    // that was injected after the page loaded.
    if (window.CCActionMenu) window.CCActionMenu.init();
    document.dispatchEvent(new CustomEvent("cc-modal-content"));
     body.querySelectorAll("[data-modal-cancel]").forEach((el) => {
       el.addEventListener("click", (e) => {
         e.preventDefault();
         guardLeave(closeModal);
       });
     });
     if (footer) {
       footer.querySelectorAll("[data-modal-cancel]").forEach((el) => {
         el.addEventListener("click", (e) => {
           e.preventDefault();
           guardLeave(closeModal);
         });
       });
     }

    if (window.CCAvatarCropper) {
      window.CCAvatarCropper.init(body);
      if (footer) window.CCAvatarCropper.init(footer);
    }
    if (window.CCContactPhoneEmailRows) window.CCContactPhoneEmailRows.init(body);
    // task_form.html's Daily target visibility -- same re-init reasoning.
    // label_edit_modal.html's Role picker (Space/Project date-field
    // reveal + switch-away confirm) -- same re-init reasoning.
    if (window.CCLabelRolePicker) window.CCLabelRolePicker.init(body);
    // label_form_modal.html's Space/Project checkbox toggles -- same
    // re-init reasoning.
    if (window.CCLabelFormPicker) window.CCLabelFormPicker.init(body);
    // _event_form_fields.html's Format field (clears the other field's
    // value on switch) -- same re-init reasoning.
    if (window.CCEventFormatToggle) window.CCEventFormatToggle.init(body);
    // holiday_edit_modal.html's Start/End date auto-sync -- same re-init
    // reasoning.
    if (window.CCHolidayDateSync) window.CCHolidayDateSync.init(body);
    // notebook_properties_modal.html's Properties add/remove rows -- same
    // re-init reasoning.
    if (window.CCNotebookPropertyRows) window.CCNotebookPropertyRows.init(body);
    // notebook_field_edit_modal.html's Type toggle + Options add/remove
    // rows -- same re-init reasoning.
    if (window.CCNotebookFieldOptionRows) window.CCNotebookFieldOptionRows.init(body);
    if (window.CCQuickAdd) window.CCQuickAdd.init(body);

    if (window.CCWidgetPreview) window.CCWidgetPreview.init(body);

    const wireForm = (form) => {
      // data-modal-get forms (a search box) are handled by their own
      // document-level listener below instead -- this per-form handler
      // assumes a POST-and-fetch shape (method: form.method || "POST",
      // sends a body), which is meaningless for a GET request and would
      // throw trying to attach a body to one. Skip entirely rather than
      // let both handlers fight over the same submit.
      if (form.hasAttribute("data-modal-get")) return;
      let submitting = false;
      const keepOpen = form.hasAttribute("data-modal-keep-open") || !!form.closest("[data-keep-open]");
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        // Forms inside a modal submit via this handler directly (not the
        // document-level delegated one in app.js -- this listener is
        // attached straight to the form and runs before that one ever
        // sees the event), so a data-confirm-sheet form in here (e.g.
        // tags_manage.html's "Delete everywhere") needs its own check
        // here rather than relying on app.js's fallback, or the delete
        // would fire immediately with no confirmation at all.
        const confirmMsg = form.getAttribute("data-confirm-sheet");
        if (confirmMsg && !form.dataset.confirmed) {
          window.ccConfirmSheet({
            anchor: e.submitter || form,
            message: confirmMsg,
            onConfirm: () => {
              form.dataset.confirmed = "1";
              form.requestSubmit(e.submitter);
            },
          });
          return;
        }
        // Guards against a double-submit (e.g. Enter in a text field and a
        // near-simultaneous click on Save both firing "submit" before the
        // button's disabled state takes effect) sending two create
        // requests -- belt-and-suspenders alongside the server-side fix
        // for the same race (caldav_bridge.py's save_event_row/
        // save_task_row now retry-as-update on a 409 from the CalDAV
        // server, whatever caused the duplicate).
        if (submitting) return;
        submitting = true;
        const submitBtn = form.querySelector('button[type="submit"]');
        if (submitBtn) {
          submitBtn.disabled = true;
          submitBtn.classList.add("is-loading");
        }
        try {
          const resp = await fetch(form.action, {
            method: form.method || "POST",
            headers: { "X-Requested-With": "fetch" },
            body: new FormData(form),
          });
          if (resp.ok) {
            // A handler that answers a fetch with `redirect(...?note=/?error=)`
            // (the settings pages) reports through a toast, since the
            // redirected page itself is never shown here.
            lastSaveToast = null;
            if (resp.redirected) {
              const q = new URL(resp.url, window.location.href).searchParams;
              if (q.get("error")) lastSaveToast = { message: q.get("error"), variant: "error" };
              else if (q.get("note")) lastSaveToast = { message: q.get("note") };
              if (lastSaveToast) window.ccToast(lastSaveToast);
            }
            if (form.hasAttribute("data-modal-follow") && resp.redirected) {
              // The answer is the next window (a pairing code after Connect): it replaces this one, and closing it reloads the page.
              pendingReload = true;
              pendingForceReload = true;
              currentUrl = null;
              await openModal(resp.url);
              return;
            }
            if (keepOpen) {
              pendingReload = true;
              const keepChange = form.getAttribute("data-cc-change");
              if (keepChange) {
                pendingChange = { type: keepChange, action: form.getAttribute("data-cc-action") || "edit" };
              } else {
                pendingForceReload = true;
              }
              await refreshModalContent(); // re-render in place, modal stays open
              flushDocked();
            } else {
              closeModal();
              if (form.hasAttribute("data-follow-redirect") && resp.redirected) {
                const dest = new URL(resp.url, window.location.href);
                if (dest.origin === window.location.origin && dest.pathname !== window.location.pathname) {
                  window.location.href = dest.pathname + dest.search;
                  return;
                }
              }
              // async-CRUD (features/async-crud.md): a form marked
              // data-cc-change opts out of the full-page reload -- on
              // success we dispatch a document-level cc-entity-changed event
              // and let the page underneath refresh just its own region.
              // If no surface listener claims the event (this page has no
              // live region for that entity type), fall back to a reload so
              // the page can't silently go stale.
              const changeType = form.getAttribute("data-cc-change");
              const changeAction = form.getAttribute("data-cc-action") || "edit";
              if (changeType && window.ccApi && window.ccApi.dispatchChange) {
                if (!window.ccApi.dispatchChange({ type: changeType, action: changeAction })) {
                  refreshPage();
                }
              } else {
                refreshPage();
              }
            }
          } else {
            const text = await resp.text().catch(() => "");
            const unmatched = applyFieldErrors(form, text);
            if (unmatched === null) {
              window.ccToast({ message: t("Could not save: %(why)s", { why: friendlyErrorMessage(text) }), variant: "error" });
            } else if (unmatched.length) {
              window.ccToast({ message: t("Could not save: %(why)s", { why: unmatched.join("; ").slice(0, 150) }), variant: "error" });
            }
            submitting = false;
            if (submitBtn) {
              submitBtn.disabled = false;
              submitBtn.classList.remove("is-loading");
            }
          }
        } catch (err) {
          window.ccToast({ message: "Could not save -- network error. Please try again.", variant: "error" });
          submitting = false;
          if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.classList.remove("is-loading");
          }
        }
      });
    };
    body.querySelectorAll("form").forEach(wireForm);
    if (footer) footer.querySelectorAll("form").forEach(wireForm);
  }

  function stabilizeHeight(fragment) {
    if (!dialog) return;
    const stable = fragment && fragment.classList &&
      fragment.classList.contains("modal-stable-height");
    dialog.classList.toggle("is-stable-height", !!stable);
  }

  function applyHeightTier(fragment) {
    if (!dialog) return;
    const isMd = fragment && fragment.classList && fragment.classList.contains("modal-height-md");
    const isLg = fragment && fragment.classList && fragment.classList.contains("modal-height-lg");
    dialog.classList.toggle("is-height-md", !!isMd && !isLg);
    dialog.classList.toggle("is-height-lg", !!isLg);
  }
  function applyCoverHandle() {
    if (!dialog || !header) return;
    dialog.classList.toggle("has-cover", !!header.querySelector(".detail-cover-wrap"));
  }
  function animateContentSwap() {
    if (!dialog) return;
    dialog.classList.remove("is-swapped");
    void dialog.offsetWidth; // restart the animation cleanly
    dialog.classList.add("is-swapped");
  }

   async function openModal(url, trigger, fromHistory) {
     const wasOpen = overlay.classList.contains("is-open");
     if (!wasOpen) opener = trigger || document.activeElement;
     if (trigger) trigger.classList.add("is-loading");
     let html;
     const endBusy = window.ccBusy ? window.ccBusy.begin() : null;
     try {
       html = await (window.ccPrefetch ? window.ccPrefetch.text(url) : fetch(url).then((resp) => resp.text()));
     } catch (err) {
       window.location.href = url; // offline/network failure -- fall back to a normal navigation
       return;
     } finally {
       if (endBusy) endBusy();
       if (trigger) trigger.classList.remove("is-loading");
     }
     const fragment = injectModalContent(html);
     if (!fragment) {
       // The page didn't opt into modal rendering (no #modal-target) --
       // don't guess, just navigate normally.
       window.location.href = url;
       return;
     }
     if (wasOpen && currentUrl && url !== currentUrl) {
       // Returning to the modal below this one pops it; anything else pushes.
       if (modalStack.length && modalStack[modalStack.length - 1] === url) modalStack.pop();
       else modalStack.push(currentUrl);
     }
     currentUrl = url;
     if (rememberable(url, fragment) && !fromHistory) {
       if (!wasOpen || !historyOwned) {
         if (!wasOpen) history.pushState(stateWith(url), "", addressWith(url));
         else history.replaceState(stateWith(url), "", addressWith(url));
         historyOwned = true;
       } else {
         history.replaceState(stateWith(url), "", addressWith(url)); // another item in the same window or panel
       }
     }
     if (closingPanel) { closingPanel.cancel(); closingPanel = null; }
     // A view window opened from a list page docks as the right panel; whatever opens inside the panel stays in it.
     const dock = PANEL_WIDE.matches && panelPage() && (wasOpen ? docked : fragment.getAttribute("data-modal-kind") === "view");
     if (dock !== docked) setDocked(dock);
     if (dock && trigger && !overlay.contains(trigger)) panelRow = url;
     // Navigating inside an already-open modal (e.g. a habit's month
     // arrows) keeps any change made earlier in it pending for close.
     if (!wasOpen) {
       pendingReload = false;
       pendingChange = null;
       pendingForceReload = false;
     }
     overlay.classList.add("is-open");
     if (dock && !wasOpen) slidePanel(true);
     // See closeModal()'s own comment -- style.css hides the mobile
     // bottom bar (.mobile-tabbar) for as long as this class is present,
     // so it can't sit on top of the open dialog's footer.
     if (!dock) document.body.classList.add("modal-open");
     markPanelRow();
     if (dialog) {
       const size = trigger ? trigger.getAttribute("data-modal-size") : null;
       dialog.classList.toggle("is-wide", size === "wide" || !!(body && body.querySelector("[data-modal-wide]")));
     }
     applySplits();
     // Show/hide the modal header based on whether the fragment
     // populated it -- the close button stays visible regardless
     // so the user always has an escape route.
     if (header) header.style.display = header.innerHTML.trim() ? "" : "none";
     if (footer) footer.style.display = footer.innerHTML.trim() ? "" : "none";
     wireContent();
     stabilizeHeight(fragment);
     applyHeightTier(fragment);
     applyCoverHandle();
     if (wasOpen) animateContentSwap();
     cleanState = null;
     // data-no-autofocus (habits H3): a view modal's secondary inputs
     // (the habit detail's "Log a day" form) shouldn't grab focus -- and
     // scroll the modal / raise a phone keyboard -- on open.
     focusFirstField(body);
   }

   function buildFooter(primary) {
     const frag = document.createDocumentFragment();
     function button(cls, icon, label, onClick) {
       const b = document.createElement("button");
       b.type = "button";
       b.className = "btn " + cls;
       b.innerHTML = '<svg class="icon icon-sm" aria-hidden="true"><use href="#icon-' + icon + '"></use></svg> ';
       b.appendChild(document.createTextNode(label));
       b.addEventListener("click", onClick);
       return b;
     }
     frag.appendChild(button("ghost", "chevron-left", "Cancel", closeModal));
     const spacer = document.createElement("span");
     spacer.className = "spacer";
     frag.appendChild(spacer);
     if (primary) frag.appendChild(button("primary", primary.icon || "check-square", primary.label, primary.onClick));
     return frag;
   }

   function openCustomModal(opts) {
     if (!opts || !opts.bodyNode) return;
     // An already-open modal (shouldn't normally happen -- callers open
     // this for a single focused picker, not stacked on top of another
     // modal) is closed first so its own onClose still runs rather than
     // being silently dropped by the overwrite below.
     if (overlay.classList.contains("is-open")) closeModal();
     customCloseHandler = opts.onClose || null;
     if (header) {
       header.innerHTML = "";
       if (opts.title) {
         const h1 = document.createElement("h1");
         h1.textContent = opts.title;
         header.appendChild(h1);
         header.style.display = "";
       } else {
         header.style.display = "none";
       }
     }
     body.innerHTML = "";
     body.appendChild(opts.bodyNode);
     body.style.display = "";
     if (footer) {
       footer.innerHTML = "";
       if (opts.footerNode) {
         footer.appendChild(opts.footerNode);
         footer.style.display = "";
       } else {
         footer.style.display = "none";
       }
     }
     currentUrl = null;
     pendingReload = false;
     pendingChange = null;
     pendingForceReload = false;
     overlay.classList.add("is-open");
     document.body.classList.add("modal-open");
     if (dialog) dialog.classList.toggle("is-wide", opts.size === "wide");
     stabilizeHeight(null);
     applyHeightTier(null);
     applyCoverHandle();
     focusFirstField(body);
   }

  document.addEventListener("click", (e) => {
    // Event blocks on the Calendar time-grid (calendar.js) are both
    // `[data-modal]` links AND drag targets -- their own click handler
    // already calls
    // preventDefault() when a click turns out to have been a real drag,
    // specifically to stop the "open this" navigation from firing. This
    // listener runs after that one (bubble order: element before
    // document), so respecting defaultPrevented here is what stops a
    // completed drag from *also* popping the edit modal open.
    if (e.defaultPrevented) return;
    // The header's Back chevron is a plain link; it goes to the previous window through the same stack.
    const trigger = e.target.closest("[data-modal], .modal-header-back");
    if (!trigger) return;
    e.preventDefault();
    if (trigger.classList.contains("modal-header-back")) {
      guardLeave(() => openModal(trigger.getAttribute("href"), trigger));
      return;
    }
    // Another row clicked while the panel is docked: its item replaces the panel's, with no Back to the one before.
    if (docked && !overlay.contains(trigger)) {
      const url = trigger.getAttribute("data-modal") || trigger.getAttribute("href");
      const swap = () => {
        flushDocked();
        modalStack.length = 0;
        currentUrl = null;
        openModal(url, trigger);
      };
      // Like Notes or Notion: what was typed in the panel is saved as the next item opens, not thrown away.
      const saveFirst = window.ccViewFormSaveAll ? window.ccViewFormSaveAll() : Promise.resolve(true);
      saveFirst.then((ok) => { if (ok) guardLeave(swap); });
      return;
    }
    // Loading feedback (style.css's .is-loading) between tap and the
    // modal actually appearing -- previously nothing acknowledged the
    // click at all until the fetch resolved, which read as a dead tap on
    // a slow connection.
    openModal(trigger.getAttribute("data-modal") || trigger.getAttribute("href"), trigger);
  });

  // GET forms (a search box) inside the modal -- not something the click
  // delegation above covers at all, so without this a plain Enter-to-
  // search would submit as a normal navigation and silently kick the
  // user out of the modal (schedule_classes.html's search bar is the
  // first real case of this). Opt-in via `data-modal-get` rather than
  // handling every GET form generically, same "the page decides, not a
  // blanket rule" reasoning as data-modal/data-modal-size.
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-modal-get")) return;
    e.preventDefault();
    const params = new URLSearchParams(new FormData(form));
    const query = params.toString();
    openModal(form.action + (query ? "?" + query : ""), form);
  });

  if (closeBtn) closeBtn.addEventListener("click", () => guardLeave(closeModal));
  if (fullBtn) {
    fullBtn.addEventListener("mousedown", (e) => e.preventDefault()); // the text being written keeps the focus
    fullBtn.addEventListener("click", () => setFull(!dialog.classList.contains("is-full")));
  }
  // Esc in full screen only leaves full screen, before any row or field takes it (an editor's own menu still comes first).
  window.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !dialog || !dialog.classList.contains("is-full") || !overlay.classList.contains("is-open")) return;
    if ((window.ccConfirmOpen && window.ccConfirmOpen()) || (window.ccMdField && window.ccMdField.popupOpen(e))) return;
    e.stopPropagation();
    e.preventDefault();
    setFull(false);
  }, true);
  overlay.addEventListener("click", (e) => {
    if (e.target === overlay) guardLeave(closeModal);
  });

  const FOCUSABLE_SELECTOR = [
    "a[href]",
    "button:not([disabled])",
    "input:not([disabled]):not([type=hidden])",
    "select:not([disabled])",
    "textarea:not([disabled])",
    "[tabindex]:not([tabindex='-1'])",
  ].join(",");

  function getFocusableElements() {
    if (!dialog) return [];
    return Array.prototype.filter.call(
      dialog.querySelectorAll(FOCUSABLE_SELECTOR),
      (el) => el.offsetParent !== null // skip hidden (display:none) elements
    );
  }

  function trapTabKey(e) {
    if (!overlay.classList.contains("is-open") || !dialog || docked) return;
    const focusable = getFocusableElements();
    if (focusable.length === 0) {
      e.preventDefault();
      dialog.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = document.activeElement;
    if (e.shiftKey) {
      // Shift+Tab off the first focusable (or from outside the dialog
      // entirely, e.g. focus landed on the overlay backdrop) wraps to last.
      if (active === first || !dialog.contains(active)) {
        e.preventDefault();
        last.focus();
      }
    } else {
      if (active === last || !dialog.contains(active)) {
        e.preventDefault();
        first.focus();
      }
    }
  }

  document.addEventListener("keydown", (e) => {
    // A docked panel is part of the page: typing in the page's own fields (its search) never closes or saves it.
    const a = document.activeElement;
    if (docked && a && !overlay.contains(a) && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))) return;
    if (e.key === "Escape" && overlay.classList.contains("is-open")) {
      // An open confirm toast takes Esc for itself.
      if (window.ccConfirmOpen && window.ccConfirmOpen()) return;
      if (window.ccMdField && window.ccMdField.popupOpen(e)) return;
      guardLeave(goBackOrClose);
    }
    // Ctrl+Enter (Cmd+Enter) presses the primary from anywhere in the form, a long text box included.
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && overlay.classList.contains("is-open") && footer) {
      const primary = footer.querySelector('.btn.primary[type="submit"]:not([disabled]), .btn-split-main:not([disabled]), .modal-done');
      if (primary) {
        e.preventDefault();
        primary.click();
      }
    }
    if (e.key === "Tab" && overlay.classList.contains("is-open")) trapTabKey(e);
  });

  // Drag-down-to-dismiss for the mobile bottom-sheet form of .modal (see
  // style.css's max-width:720px block) -- Pointer Events rather than
  // mouse/touch separately, since this is a new gesture (not a port of an
  // existing mouse-only handler) and Pointer Events cover mouse, touch,
  // and pen with one listener. Only the handle bar is a drag target, not
  // the whole sheet, so it doesn't fight scrolling within .modal-body.
  const handle = document.getElementById("modal-handle");
  if (dialog && handle) {
    let dragging = false;
    let startY = 0;
    let currentY = 0;

    handle.addEventListener("pointerdown", (e) => {
      dragging = true;
      startY = e.clientY;
      currentY = 0;
      dialog.style.transition = "none";
      handle.setPointerCapture(e.pointerId);
    });
    handle.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      currentY = Math.max(0, e.clientY - startY);
      dialog.style.transform = `translateY(${currentY}px)`;
    });
    function endDrag() {
      if (!dragging) return;
      dragging = false;
      dialog.style.transition = "";
      dialog.style.transform = "";
      // Past ~90px of drag, treat it as an intentional dismiss rather
      // than a small accidental nudge -- matches the "flick past a
      // threshold" feel of native iOS/Material sheets.
      if (currentY > 90) closeModal();
    }
    handle.addEventListener("pointerup", endDrag);
    handle.addEventListener("pointercancel", endDrag);
  }

  // A page form marked data-modal-follow opens the window its POST redirects to (Settings > Connections, Connect).
  document.addEventListener("submit", async (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-modal-follow") || overlay.contains(form)) return;
    if (e.defaultPrevented || (form.getAttribute("data-confirm-sheet") && !form.dataset.confirmed)) return;
    e.preventDefault();
    const btn = e.submitter || form.querySelector('button[type="submit"]');
    if (btn) btn.classList.add("is-loading");
    try {
      const resp = await fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) });
      if (resp.ok && resp.redirected) {
        await openModal(resp.url, btn);
        pendingReload = true; // after opening, which starts a fresh modal with nothing pending
        pendingForceReload = true;
      } else {
        window.ccToast({ message: "Could not connect. Please try again.", variant: "error" });
      }
    } catch (err) {
      form.submit();
    } finally {
      if (btn) btn.classList.remove("is-loading");
    }
  });

  // An address with ?open= (a reload, a shared link, Forward into a new tab) opens that window over the page. The page's
  // own entry is the one without it, so Back closes the window and stays on the page.
  (function openFromAddress() {
    const want = new URL(window.location.href).searchParams.get(OPEN_PARAM);
    if (!want || !want.startsWith("/") || want.startsWith("//") || document.getElementById("explorer")) return;
    history.replaceState(stateWith(null), "", addressWith(null));
    openModal(want, null);
  })();

  window.CCModal = {
    open: openModal,
    // The open modal now lives at `url` (a form whose GET created its own
    // record, so going back must reopen that record, not make a new one).
    setUrl: function (url) {
      currentUrl = url;
    },
    openCustom: openCustomModal,
    footer: buildFooter,
    close: closeModal,
    markChanged: function () {
      pendingReload = true;
      pendingForceReload = true;
      flushDocked();
    },
    markChangedWith: function (change) {
      pendingReload = true;
      pendingChange = change;
      flushDocked();
    },
    refresh: function () {
      return refreshModalContent();
    },
  };
})();

// An action-menu item with data-submit-form sets one field of that form and submits it (the split Save button's alternatives).
document.addEventListener("click", (e) => {
  const item = e.target.closest("[data-submit-form]");
  if (!item) return;
  const form = document.getElementById(item.dataset.submitForm);
  if (!form) return;
  let field = form.querySelector('input[name="' + item.dataset.setName + '"]');
  if (!field) {
    field = document.createElement("input");
    field.type = "hidden";
    field.name = item.dataset.setName;
    form.appendChild(field);
  }
  field.value = item.dataset.setValue;
  form.requestSubmit();
});
