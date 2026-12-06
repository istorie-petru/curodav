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

  window.CCUI = Object.assign(window.CCUI || {}, { icon, emptyState: (text) => window.ccEmptyState(text), toast, confirm, confirmOpen: () => window.ccConfirmOpen() });
})();
