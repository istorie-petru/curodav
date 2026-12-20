// Shared script-built modal for the web apps: the main app's window (overlay, header, body, footer, close, mobile sheet).
// Windows can stack; Escape and the Tab key work on the top one only. Server-rendered windows stay CCModal's.
// Feature document: curodav-notes/documentation/plan-shared-web-tools-2026-12-06.md
(function () {
  const stack = []; // {overlay, dialog, close, focus}
  let serial = 0;

  function make(tag, className, attrs) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    return node;
  }

  const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

  // options: {title, header (an empty custom header to fill), className (dialog), overlayClass, bodyClass, maxWidth, bare, onClose, canClose}
  // canClose() runs before a close that was not forced; returning false (or a promise of false) keeps the window open.
  // `bare` leaves out header, body and footer so the caller lays the dialog out itself.
  function open(options) {
    const { title, header: wantsHeader, className, overlayClass, bodyClass, maxWidth, bare, onClose, canClose } = options || {};
    const overlay = make("div", "modal-overlay" + (overlayClass ? " " + overlayClass : ""));
    const dialog = make("div", "modal" + (className ? " " + className : ""), { role: "dialog", "aria-modal": "true", tabindex: "-1" });
    overlay.style.zIndex = String(100 + stack.length * 2);
    if (maxWidth) dialog.style.maxWidth = maxWidth;

    const handle = make("div", "modal-handle", { "aria-hidden": "true" });
    const closeButton = make("button", "modal-close", { type: "button", "aria-label": "Close" });
    closeButton.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#icon-x"></use></svg>';
    dialog.append(handle);

    let header = null;
    let body = null;
    let footer = null;
    const titleId = "cc-modal-title-" + ++serial;
    if (!bare) {
      if (title || wantsHeader) {
        header = make("div", "modal-header");
        if (title) {
          const heading = make("h1", "", { id: titleId });
          heading.textContent = title;
          header.append(heading);
          dialog.setAttribute("aria-labelledby", titleId);
        }
        dialog.append(header);
      }
      body = make("div", "modal-body" + (bodyClass ? " " + bodyClass : ""));
      footer = make("div", "modal-footer");
      footer.style.display = "none"; // shown once something is put in it
      new MutationObserver(() => { footer.style.display = footer.childElementCount ? "" : "none"; }).observe(footer, { childList: true });
      dialog.append(body, footer);
      // A heading the caller builds into the body names the window when no title was given.
      if (!header) {
        const watch = new MutationObserver(() => {
          const found = body.querySelector("h1, h2, h3");
          if (!found) return;
          found.id = found.id || titleId;
          dialog.setAttribute("aria-labelledby", found.id);
          watch.disconnect();
        });
        watch.observe(body, { childList: true });
      }
    }
    dialog.append(closeButton);
    overlay.append(dialog);
    document.body.append(overlay);
    document.body.classList.add("modal-open");
    overlay.getBoundingClientRect(); // the first frame is drawn closed, so the fade runs
    overlay.classList.add("is-open");

    const returnTo = document.activeElement;
    let closed = false;
    const entry = { overlay, dialog };
    let asking = false;
    async function close(force) {
      if (closed || asking) return;
      if (force !== true && canClose) {
        asking = true;
        let ok = true;
        try { ok = (await canClose()) !== false; } finally { asking = false; }
        if (!ok || closed) return;
      }
      closed = true;
      stack.splice(stack.indexOf(entry), 1);
      if (!stack.length) document.body.classList.remove("modal-open");
      overlay.classList.remove("is-open");
      setTimeout(() => overlay.remove(), 200);
      if (onClose) onClose();
      if (returnTo && returnTo.focus && returnTo.isConnected) returnTo.focus({ preventScroll: true });
    }
    entry.close = close;
    stack.push(entry);

    // Only a press that also began on the dim area closes it, so a drag that ends there does not.
    let downOnOverlay = false;
    overlay.addEventListener("mousedown", (e) => { downOnOverlay = e.target === overlay; });
    overlay.addEventListener("click", (e) => { if (e.target === overlay && downOnOverlay) close(); });
    closeButton.addEventListener("click", () => close());

    // Drag the handle down to dismiss, below the mobile breakpoint.
    let pointer = null;
    let startY = 0;
    handle.addEventListener("pointerdown", (e) => {
      if (!window.matchMedia("(max-width: 720px)").matches) return;
      pointer = e.pointerId;
      startY = e.clientY;
      dialog.style.transition = "none";
      handle.setPointerCapture(e.pointerId);
    });
    handle.addEventListener("pointermove", (e) => {
      if (pointer !== e.pointerId) return;
      dialog.style.transform = "translateY(" + Math.max(0, e.clientY - startY) + "px)";
    });
    const endDrag = (e) => {
      if (pointer !== e.pointerId) return;
      const moved = Math.max(0, e.clientY - startY);
      pointer = null;
      dialog.style.transition = "";
      if (e.type === "pointerup" && moved > dialog.getBoundingClientRect().height * 0.25) {
        dialog.style.transform = "translateY(100%)";
        setTimeout(() => close(true), 180);
      } else dialog.style.transform = "";
    };
    handle.addEventListener("pointerup", endDrag);
    handle.addEventListener("pointercancel", endDrag);

    closeButton.focus({ preventScroll: true });
    return { overlay, dialog, header, body, footer, close };
  }

  // Escape and Tab belong to the top window; text fields that handle Escape themselves stop it first.
  document.addEventListener("keydown", (e) => {
    const top = stack[stack.length - 1];
    if (!top) return;
    if (e.key === "Escape") {
      // A confirm or a floating menu above the window takes Escape first.
      if ((window.CCUI.confirmOpen && window.CCUI.confirmOpen()) || document.querySelector(".cc-menu.is-open, .action-menu-panel.is-open")) return;
      top.close();
      return;
    }
    if (e.key !== "Tab") return;
    const items = [...top.dialog.querySelectorAll(FOCUSABLE)].filter((node) => node.offsetParent !== null);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (e.shiftKey && active === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && active === last) { e.preventDefault(); first.focus(); }
    else if (!top.dialog.contains(active)) { e.preventDefault(); first.focus(); }
  });

  window.CCUI = Object.assign(window.CCUI || {}, { modal: { open, closeAll: () => [...stack].reverse().forEach((m) => m.close()), isOpen: () => stack.length > 0 } });
})();
