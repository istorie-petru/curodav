// Shared feedback for every web app: one promise-based confirm and one toast entry point over toast.js.
// Feature document: curodav-notes/documentation/plan-shared-web-tools-2026-12-06.md
(function () {
  function toast(message, options) {
    return window.ccToast({ message, ...(options || {}) });
  }

  // Resolves true on confirm; false on Cancel, Escape, the toast's X or when another confirm replaces it.
  function confirm(message, options) {
    const { confirmLabel = "Delete", typedConfirm } = options || {};
    return new Promise((resolve) => {
      window.ccConfirmSheet({
        message,
        confirmLabel,
        typedConfirm,
        onConfirm: () => resolve(true),
        onDismiss: () => resolve(false),
      });
    });
  }

  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    svg.setAttribute("class", "icon icon-sm");
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
  }


  // The quiet save sign of a row edited in place (ui/inspector.js and view_inline.js): a spinner while the server answers,
  // then a small tick and "Saved" for a moment. Returns {done(), failed()}.
  function savingSign(host) {
    let sign = host.querySelector(":scope > .vi-state");
    if (!sign) {
      sign = document.createElement("span");
      sign.className = "vi-state";
      sign.setAttribute("aria-live", "polite");
      host.append(sign);
    }
    clearTimeout(host.ccSavedTimer);
    host.classList.remove("is-saved");
    host.classList.add("is-saving");
    const spin = document.createElement("span");
    spin.className = "vi-spinner";
    spin.setAttribute("aria-hidden", "true");
    sign.replaceChildren(spin);
    return {
      done() {
        host.classList.remove("is-saving");
        host.classList.add("is-saved");
        const word = document.createElement("span");
        word.textContent = window.t ? window.t("Saved") : "Saved";
        sign.replaceChildren(icon("check"), word);
        host.ccSavedTimer = setTimeout(() => { host.classList.remove("is-saved"); sign.replaceChildren(); }, 1400);
      },
      failed() {
        host.classList.remove("is-saving");
        sign.replaceChildren();
      },
    };
  }

  window.CCUI = Object.assign(window.CCUI || {}, { savingSign, icon, emptyState: (text) => window.ccEmptyState(text), toast, confirm, confirmOpen: () => window.ccConfirmOpen() });
})();
