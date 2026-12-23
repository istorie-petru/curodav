// What the app says back: cd.toast(message, options), cd.confirm(message, options) -> promise, cd.saving(host), <cd-empty>.
(function () {
  "use strict";
  const { h, icon: glyph, tr } = cd;
  const stack = document.createElement("div");
  stack.className = "toast-stack";
  stack.setAttribute("aria-live", "polite");
  if (document.body) document.body.appendChild(stack);
  else document.addEventListener("DOMContentLoaded", () => document.body.appendChild(stack));

  const VARIANT_CONFIG = {
    default: { icon: "check-circle", title: tr("Done") },
    error: { icon: "alert-circle", title: tr("Something went wrong") },
    warning: { icon: "alert-triangle", title: tr("Heads up") },
  };
  const BARRIER_MS = 4000;
  const HOVER_GRACE_MS = 2500;
  const recent = new Map(); // dedupe key -> last-shown timestamp

  function dedupeKey({ variant, title, message }) {
    return [variant, title, message].join("|");
  }

  // How loud a toast is. "corner": it shows in the corner. "quiet": no corner toast; it goes straight into the bell's
  // list (static/notifications.js), already read. A toast that asks for something (an error, a warning, a button, a
  // typed confirm, progress, one that stays) is always in the corner; a plain success on a Settings page is quiet
  // (István 2026-12-13: a setting's "Saved" stays silent); any other caller may pass level: "quiet".
  function levelOf({ level, variant, actions, actionLabel, typedConfirm, persistent, progressValue }) {
    const asks = variant !== "default" || (actions && actions.length) || actionLabel || typedConfirm || persistent || progressValue !== undefined;
    if (asks) return "corner";
    if (level === "quiet" || level === "corner") return level;
    return /^\/settings(\/|$)/.test(window.location.pathname) ? "quiet" : "corner";
  }

  function keepQuiet(title, body) {
    fetch("/notifications/quiet", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ title, body: body || "", url: window.location.pathname + window.location.search }),
      keepalive: true,
    }).then(() => document.dispatchEvent(new CustomEvent("cc-notif-changed"))).catch(() => {});
  }

  const GONE = { dismiss: () => {}, set: () => false, isAlive: () => false };

  // cd.toast(text), cd.toast(text, { variant: "error" }) or cd.toast({ title, message, actions... }).
  // Options: title, message, icon, variant (default | error | warning), duration, persistent, actions [{label, onAction}],
  // actionLabel + onAction, progress (0 to 1, null for "working"), level ("quiet" | "corner"), onDismiss, typedConfirm.
  function toast(text, more) {
    return show(text && typeof text === "object" ? text : { message: text, ...(more || {}) });
  }

  function show({ message, title, icon, className, actions, actionLabel, onAction, duration = 4500, variant = "default", persistent = false, typedConfirm, progress: progressValue, onDismiss, level }) {
    const config = VARIANT_CONFIG[variant] || VARIANT_CONFIG.default;
    const phrase = window.ccPhrase || ((t) => t);
    message = phrase(message);
    title = phrase(title);
    // A plain success says only what happened ("Saved"), not "Done" above it; an error or a warning keeps its heading.
    const solo = !title && variant === "default" && !!message && !typedConfirm;
    const titleText = solo ? message : title || config.title;
    const key = dedupeKey({ variant, title: titleText, message });
    const now = Date.now();
    if (!persistent && recent.has(key) && now - recent.get(key) < BARRIER_MS) return GONE;
    if (!persistent) recent.set(key, now);
    if (levelOf({ level, variant, actions, actionLabel, typedConfirm, persistent, progressValue }) === "quiet") {
      keepQuiet(titleText, solo ? document.title : message);  // a bare "Saved" says on which page
      return GONE;
    }

    const el = document.createElement("div");
    el.className = "toast" + (variant !== "default" ? " toast-" + variant : "") + (className ? " " + className : "");
    el.setAttribute("role", variant === "error" ? "alert" : "status");

    const chip = document.createElement("span");
    chip.className = "toast-icon";
    chip.append(glyph(icon || config.icon, ""));
    el.appendChild(chip);

    const content = document.createElement("span");
    content.className = "toast-content";
    const titleEl = document.createElement("span");
    titleEl.className = "toast-title";
    titleEl.textContent = titleText;
    content.appendChild(titleEl);
    const bodyEl = document.createElement("span");
    bodyEl.className = "toast-body";
    bodyEl.hidden = !message || solo;
    bodyEl.textContent = solo ? "" : message || "";
    content.appendChild(bodyEl);

    // A progress bar for work that takes a while: a fraction from 0 to 1, or null for "working" with no known end.
    let bar = null;
    let barFill = null;
    function setBar(value) {
      if (value === undefined) return;
      if (value === false) {
        if (bar) bar.hidden = true;
        return;
      }
      if (!bar) {
        bar = document.createElement("span");
        bar.className = "toast-bar";
        bar.setAttribute("role", "progressbar");
        barFill = document.createElement("span");
        barFill.className = "toast-bar-fill";
        bar.appendChild(barFill);
        content.appendChild(bar);
      }
      bar.hidden = false;
      bar.classList.toggle("is-indeterminate", value === null);
      if (value === null) {
        barFill.style.width = "";
        bar.removeAttribute("aria-valuenow");
      } else {
        const pct = Math.max(0, Math.min(1, value)) * 100;
        barFill.style.width = pct + "%";
        bar.setAttribute("aria-valuenow", String(Math.round(pct)));
      }
    }
    setBar(progressValue);

    let typedInput = null;
    if (typedConfirm) {
      const typedWrap = document.createElement("span");
      typedWrap.className = "toast-typed-confirm";
      typedInput = document.createElement("input");
      typedInput.type = "text";
      typedInput.className = "toast-typed-input";
      typedInput.autocomplete = "off";
      typedInput.spellcheck = false;
      typedInput.placeholder = typedConfirm.placeholder || typedConfirm.matchValue;
      typedInput.setAttribute(
        "aria-label",
        typedConfirm.ariaLabel || ('Type "' + typedConfirm.matchValue + '" to confirm')
      );
      typedWrap.appendChild(typedInput);
      content.appendChild(typedWrap);
    }

    let gatedButtons = [];
    if (actions && actions.length) {
      const row = document.createElement("span");
      row.className = "toast-actions";
      actions.forEach((a) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "toast-action" + (a.className ? " " + a.className : "");
        btn.textContent = a.label;
        if (a.gated) {
          btn.disabled = true;
          gatedButtons.push(btn);
        }
        btn.addEventListener("click", () => {
          if (btn.disabled) return;
          if (a.onAction) a.onAction();
          dismiss();
        });
        row.appendChild(btn);
      });
      content.appendChild(row);
    }
    el.appendChild(content);

    if (typedConfirm && typedInput) {
      typedInput.addEventListener("input", () => {
        const armed = typedInput.value === typedConfirm.matchValue;
        gatedButtons.forEach((btn) => { btn.disabled = !armed; });
        typedInput.classList.toggle("is-armed", armed);
      });
      typedInput.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        const armedBtn = gatedButtons.find((btn) => !btn.disabled);
        if (armedBtn) armedBtn.click();
      });
      requestAnimationFrame(() => typedInput.focus());
    }

    let dismissed = false;
    let timer = null;
    let currentRatio = 1; // bar width fraction at the start of the current arm
    let remaining = 0; // ms budget of the current arm
    let deadline = 0; // performance.now() when the current arm ends

    // Expiry bar -- drains 100% -> 0% in lockstep with the countdown below.
    // Skipped for persistent toasts (no countdown to track, see arm below).
    let progress = null;
    if (!persistent) {
      progress = document.createElement("span");
      progress.className = "toast-progress";
      progress.setAttribute("aria-hidden", "true");
      el.appendChild(progress);
    }

    function tick() {
      const left = deadline - performance.now();
      if (left <= 0) {
        dismiss();
        return;
      }
      if (progress) progress.style.transform = "scaleX(" + currentRatio * (left / remaining) + ")";
      timer = requestAnimationFrame(tick);
    }

    function clear() {
      if (timer != null) cancelAnimationFrame(timer);
      timer = null;
    }

    function dismiss() {
      if (dismissed) return;
      dismissed = true;
      clear();
      if (onDismiss) { try { onDismiss(); } catch (err) { console.error(err); } }
      el.classList.remove("is-in");
      el.addEventListener("transitionend", () => el.remove(), { once: true });
      setTimeout(() => el.remove(), 400); // fallback if transitionend never fires
    }

    function arm(ms) {
      clear();
      remaining = Math.max(0, ms);
      if (remaining === 0) {
        dismiss();
        return;
      }
      deadline = performance.now() + remaining;
      timer = requestAnimationFrame(tick);
    }

    // Pause while hovered -- a toast under the cursor must not vanish; the
    // countdown (and the expiry bar with it) only resumes once the pointer
    // leaves, capped at a short grace so a read-at-leisure toast still
    // auto-dismisses. The bar freezes at its current width on enter and
    // continues from exactly that width on leave. Persistent toasts have no
    // countdown, so hover-pause is a no-op and the handlers are skipped.
    if (!persistent) {
      el.addEventListener("mouseenter", () => {
        if (dismissed) return;
        const left = deadline - performance.now();
        if (left <= 0) {
          dismiss();
          return;
        }
        currentRatio = currentRatio * (left / remaining);
        remaining = left;
        clear();
      });
      el.addEventListener("mouseleave", () => {
        if (dismissed) return;
        arm(Math.min(remaining, HOVER_GRACE_MS));
      });
    }

    if (actionLabel && onAction) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "toast-action";
      btn.textContent = actionLabel;
      btn.addEventListener("click", () => {
        onAction();
        dismiss();
      });
      el.appendChild(btn);
    }

    const close = document.createElement("button");
    close.type = "button";
    close.className = "toast-close";
    close.setAttribute("aria-label", tr("Dismiss"));
    close.append(glyph("x"));
    close.addEventListener("click", dismiss);
    el.appendChild(close);

    stack.appendChild(el);
    requestAnimationFrame(() => el.classList.add("is-in"));

    // In-place content update -- used by persistent status toasts
    // (offline_status.js's sync indicator) to change what the toast says
    // without flashing a fresh element in and out on every status change.
    // Returns false if the toast has already been dismissed (the caller
    // should then create a new one rather than assume the old is live).
    function set(newOpts) {
      if (dismissed) return false;
      const cfg = VARIANT_CONFIG[newOpts.variant] || VARIANT_CONFIG.default;
      el.classList.remove("toast-error", "toast-warning", "toast-default");
      if (newOpts.variant && newOpts.variant !== "default") el.classList.add("toast-" + newOpts.variant);
      chip.replaceChildren(glyph(newOpts.icon || cfg.icon, ""));
      const message = phrase(newOpts.message);
      const alone = !newOpts.title && (newOpts.variant || "default") === "default" && !!message;
      titleEl.textContent = alone ? message : phrase(newOpts.title) || cfg.title;
      if (message && !alone) {
        bodyEl.textContent = message;
        bodyEl.hidden = false;
      } else {
        bodyEl.hidden = true;
      }
      setBar(newOpts.progress);
      return true;
    }

    if (!persistent) arm(duration);
    return { dismiss, set, isAlive: () => !dismissed };
  }

  // The "are you sure?" of something that cannot be undone, as a toast that stays. One at a time; Cancel, Escape and its X
  // answer no.
  let openConfirm = null;
  function closeConfirm() {
    if (!openConfirm) return;
    openConfirm.dismiss();
    openConfirm = null;
  }
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !openConfirm || !openConfirm.isAlive()) return;
    // The confirm is the innermost thing open, so Esc closes it alone.
    e.stopImmediatePropagation();
    closeConfirm();
  }, true);

  // A confirmation shows once: asking again while the same one is open (a second click on a window's close, say) keeps
  // it as it is and gives it a nudge instead of putting up another. Returns false when it was already open.
  let openMessage = null;
  function ask({ message, confirmLabel, cancelLabel, onConfirm, onCancel, onDismiss, typedConfirm }) {
    if (openConfirm && openConfirm.isAlive() && openMessage === message) {
      const el = document.querySelector(".toast-confirm");
      if (el) {
        el.classList.remove("is-nudged");
        void el.offsetWidth;  // restart the nudge
        el.classList.add("is-nudged");
      }
      return false;
    }
    closeConfirm();
    openMessage = message;
    openConfirm = show({
      title: tr("Please confirm"),
      message,
      variant: "error",
      persistent: true,
      className: "toast-confirm" + (typedConfirm ? " toast-confirm-typed" : ""),
      typedConfirm,
      onDismiss,
      actions: [
        { label: cancelLabel || tr("Cancel"), className: "toast-confirm-cancel", onAction: () => { if (onCancel) onCancel(); } },
        { label: confirmLabel, className: "toast-confirm-ok", onAction: onConfirm, gated: !!typedConfirm },
      ],
    });
    if (!openConfirm || !openConfirm.isAlive()) openConfirm = null;
    // Focus on the yes, so Enter confirms (a delete too) and Esc says no (István 2026-12-22); a typed confirm keeps its box focused.
    const ok = !typedConfirm && document.querySelector(".toast-confirm .toast-confirm-ok");
    if (ok) ok.focus({ preventScroll: true });
    return true;
  }

  // Resolves true on confirm; false on Cancel, Escape, the X, or when another question takes its place.
  // options: {confirmLabel, cancelLabel, typedConfirm: {matchValue, placeholder}}.
  function confirm(message, options) {
    const { confirmLabel = tr("Delete"), cancelLabel, typedConfirm } = options || {};
    return new Promise((resolve) => {
      const asked = ask({ message, confirmLabel, cancelLabel, typedConfirm, onConfirm: () => resolve(true), onDismiss: () => resolve(false) });
      if (!asked) resolve(false); // the same question is already open and answers its own caller
    });
  }
  confirm.isOpen = () => !!(openConfirm && openConfirm.isAlive());

  // The quiet save sign of a row edited in place: a spinner while the server answers, then a tick and "Saved" for a moment.
  function saving(host) {
    let sign = host.querySelector(":scope > .vi-state");
    if (!sign) host.append((sign = h("span", { class: "vi-state", "aria-live": "polite" })));
    clearTimeout(host.cdSavedTimer);
    host.classList.remove("is-saved");
    host.classList.add("is-saving");
    sign.replaceChildren(h("span", { class: "vi-spinner", "aria-hidden": "true" }));
    return {
      done() {
        host.classList.remove("is-saving");
        host.classList.add("is-saved");
        sign.replaceChildren(glyph("check"), h("span", {}, tr("Saved")));
        host.cdSavedTimer = setTimeout(() => { host.classList.remove("is-saved"); sign.replaceChildren(); }, 1400);
      },
      failed() {
        host.classList.remove("is-saving");
        sign.replaceChildren();
      },
    };
  }

  // <cd-empty title="No tasks yet" icon="check" text="..." size="compact|inset">buttons</cd-empty>: a list with nothing in it.
  // Without a size it is the large one of a whole page. From a script: cd("empty", { title, size: "compact" }).
  cd.define("empty", class extends cd.Element {
    build() {
      const kids = [...this.childNodes].filter((n) => n.nodeType === 1 || n.textContent.trim());
      const size = this.getAttribute("size");
      this.classList.add("empty-state", size ? "empty-state-" + size : "empty-state-rich");
      this.replaceChildren(...[
        this.getAttribute("icon") ? h("div", { class: "empty-state-icon" }, glyph(this.getAttribute("icon"), "")) : null,
        h("div", { class: "empty-state-title" }, this.getAttribute("title")),
        this.getAttribute("text") ? h("div", { class: "empty-state-text" }, this.getAttribute("text")) : null, ...kids].filter(Boolean));
      this.removeAttribute("title"); // it would show as a tooltip
    }
  });

  // A redirect carries its message as ?note= / ?error=; the template renders it
  // as a [data-dm-flash] banner (the no-JS fallback) and this turns it into a toast.
  // cd.toast.next(options): a toast for the next page load, for a save that reloads or leaves the page (a switch that saves when it changes).
  // A redirect's own ?note= or ?error= wins over it.
  const NEXT_KEY = "ccToastNext";
  toast.next = (options) => {
    try {
      sessionStorage.setItem(NEXT_KEY, JSON.stringify({ at: Date.now(), options }));
    } catch (_) {}
  };

  function pendingToast(hasFlash) {
    let pending = null;
    try {
      pending = JSON.parse(sessionStorage.getItem(NEXT_KEY) || "null");
      sessionStorage.removeItem(NEXT_KEY);
    } catch (_) {}
    if (pending && !hasFlash && Date.now() - pending.at < 15000) show(pending.options);
  }

  function flashToToast() {
    const flashes = document.querySelectorAll("[data-dm-flash]");
    pendingToast(flashes.length > 0);
    if (!flashes.length) return;
    flashes.forEach((el) => {
      show({
        message: el.textContent.trim(),
        variant: el.getAttribute("data-dm-flash") === "error" ? "error" : "default",
      });
      el.remove();
    });
    if (window.history && window.history.replaceState) {
      const url = new URL(window.location.href);
      url.searchParams.delete("note");
      url.searchParams.delete("error");
      window.history.replaceState({}, document.title, url.pathname + url.search + url.hash);
    }
  }
  Object.assign(cd, { toast, confirm, saving });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", flashToToast);
  else flashToToast();
})();
