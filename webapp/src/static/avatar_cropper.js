// Curodav's one crop editor (István 2026-12-17: every app uses Curodav's, made a bit better). Used by the upload
// windows (avatar, banner, cover), Sound's and Plack's pictures and Pineart's crops.
//
//   CCCrop.open({source, ratio, ratios, round, title, applyLabel, maxOutput, outputName, output, rotate, extras, onRatio})
//     source      a File, a Blob or a same-origin picture address
//     ratio       width / height to start with; 0 = free, "original" = the picture's own
//     ratios      when given, the ratio can be changed: [[label, value], ...]
//     round       shows a round mask (avatars)
//     output      "file" (default): resolves to the cropped File; "box": resolves to {box: [x0, y0, x1, y1]} in
//                 fractions of the original picture (the server crops; turning is then not offered)
//     extras      nodes shown under the tools (Pineart's switches)
//   Resolves null when closed without Apply.
//
// Better than before: the stage uses the room the window has, the picture zooms (wheel, pinch, the zoom buttons or
// + and -) by sizing the frame around its centre, a thirds grid shows while moving, a live preview shows the result
// and its size in pixels, Reset, a double click fills the picture, arrow keys move the frame, Enter applies.
(function () {
  const MIN_SIDE = 24; // px, smallest the crop frame's side may get on screen
  const t = (text, vars) => (window.t ? window.t(text, vars) : text);

  // Per-`kind` defaults for the upload surfaces that hand an <input type=file> to the editor.
  const KIND_CONFIG = {
    avatar: { maxOutput: 240, ratio: 1, round: true, outputName: "avatar", alwaysSubmit: false },
    banner: { maxOutput: 2400, ratio: 12, outputName: "banner", alwaysSubmit: true },
    cover: { maxOutput: 900, ratio: 2 / 3, outputName: "cover", alwaysSubmit: true },
    // Sound's and Plack's pictures (covers, artist and playlist pictures): square, kept large, never auto-submitted.
    square: { maxOutput: 1200, ratio: 1, outputName: "picture", alwaysSubmit: false },
  };
  const KINDS = [
    { selector: ".cover-upload-input", kind: "cover" },
    { selector: ".avatar-upload-input", kind: "avatar" },
    { selector: ".banner-upload-input", kind: "banner" },
  ];

  function init(root) {
    KINDS.forEach(({ selector, kind }) => {
      (root || document).querySelectorAll(selector).forEach((input) => {
        if (input.dataset.ccCropperWired) return;
        input.dataset.ccCropperWired = "1";
        input.addEventListener("change", () => {
          const file = input.files && input.files[0];
          if (file) toInput(file, input, kind);
        });
      });
    });
  }

  // A square-upload-input may be cloned from a <template> at any time (Sound's and Plack's windows), so it is caught
  // by delegation. After Apply the input gets the cropped file and a second `change`, marked so it does not reopen
  // the editor; the upload box's name and the form's own listeners then see the cropped picture.
  document.addEventListener("change", (e) => {
    const input = e.target;
    if (!input.matches || !input.matches(".square-upload-input")) return;
    if (input.dataset.ccCropped) { delete input.dataset.ccCropped; return; }
    const file = input.files && input.files[0];
    if (file) toInput(file, input, "square");
  });

  function settings(kind) {
    const config = KIND_CONFIG[kind] || KIND_CONFIG.avatar;
    return { ratio: config.ratio, round: config.round, maxOutput: config.maxOutput, outputName: config.outputName };
  }

  // Crop a picture that no input holds: resolves to the cropped File, or null.
  function crop(file, kind) {
    return open({ source: file, ...settings(kind) });
  }

  async function toInput(file, input, kind) {
    const config = KIND_CONFIG[kind] || KIND_CONFIG.avatar;
    const made = await open({ source: file, ...settings(kind) });
    if (!made) {
      input.value = "";
      if (kind === "square") input.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }
    const dt = new DataTransfer();
    dt.items.add(made);
    input.files = dt.files;
    updatePreview(input, URL.createObjectURL(made));
    if (kind === "square") { input.dataset.ccCropped = "1"; input.dispatchEvent(new Event("change", { bubbles: true })); }
    const form = input.form;
    if (form && (config.alwaysSubmit || form.hasAttribute("data-autosubmit"))) form.requestSubmit();
  }

  // Re-open the editor on a stored picture (the upload window's Edit button).
  async function edit(url, input, kind) {
    const resp = await fetch(url);
    if (!resp.ok) return;
    const blob = await resp.blob();
    toInput(new File([blob], "current", { type: blob.type }), input, kind);
  }

  // A chosen file is read as a data: address; the main pages' CSP allows data: pictures but not blob: ones.
  function loadImage(source) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = reject;
      if (typeof source === "string") { img.src = source; return; }
      const reader = new FileReader();
      reader.onload = () => { img.src = String(reader.result); };
      reader.onerror = reject;
      reader.readAsDataURL(source);
    });
  }

  function el(tag, cls, attrs) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    for (const [k, v] of Object.entries(attrs || {})) if (v != null) node.setAttribute(k, v);
    return node;
  }
  function iconButton(name, label, onClick) {
    const b = el("button", "icon-btn", { type: "button", title: label, "aria-label": label });
    b.innerHTML = `<svg class="icon icon-sm" aria-hidden="true"><use href="#icon-${name}"></use></svg>`;
    b.addEventListener("click", onClick);
    return b;
  }

  async function open(opts) {
    let img;
    try { img = await loadImage(opts.source); } catch (e) { return null; }
    return new Promise((resolve) => build(img, opts, resolve));
  }

  function build(img, opts, resolve) {
    const output = opts.output || "file";
    const canTurn = opts.rotate !== false && output === "file";
    const ratioOf = (v) => (v === "original" ? img.naturalWidth / img.naturalHeight : Number(v) || 0);
    const state = { rotation: 0, ratio: ratioOf(opts.ratio || 0), box: { x: 0, y: 0, w: 0, h: 0 }, scale: 1, source: document.createElement("canvas") };
    const name = opts.title || t("Adjust picture");

    const overlay = el("div", "cropper-overlay");
    const panel = el("div", "cropper-panel", { role: "dialog", "aria-modal": "true", "aria-label": name });
    const header = el("div", "cropper-header");
    const title = el("h2");
    title.textContent = name;
    header.append(title, iconButton("x", t("Close"), () => finish(null)));

    const stage = el("div", "cropper-stage");
    const canvas = el("canvas", "cropper-canvas");
    const boxEl = el("div", "cropper-box" + (opts.round ? " is-round" : ""), { tabindex: "0", role: "group", "aria-label": t("Crop frame") });
    ["n", "ne", "e", "se", "s", "sw", "w", "nw"].forEach((h) => boxEl.append(el("div", "cropper-box-handle", { "data-handle": h })));
    stage.append(canvas, boxEl);

    // Tools: the ratio choices (none when the ratio is fixed), zoom, turn, reset, and the live preview.
    const tools = el("div", "cropper-toolbar");
    const ratios = el("div", "cropper-ratios", { role: "group", "aria-label": t("Ratio") });
    (opts.ratios || []).forEach(([label, value]) => {
      const chip = el("button", "cropper-ratio", { type: "button", "aria-pressed": String(ratioOf(value) === state.ratio) });
      chip.textContent = label;
      chip.addEventListener("click", () => {
        state.ratio = ratioOf(value);
        ratios.querySelectorAll(".cropper-ratio").forEach((c) => c.setAttribute("aria-pressed", String(c === chip)));
        if (opts.onRatio) opts.onRatio(value);
        defaultBox();
      });
      ratios.append(chip);
    });
    const buttons = el("div", "cropper-tools");
    buttons.append(iconButton("zoom-out", t("Zoom out"), () => zoom(1.12)), iconButton("zoom-in", t("Zoom in"), () => zoom(1 / 1.12)));
    if (canTurn) buttons.append(iconButton("rotate-ccw", t("Rotate left"), () => rotate(-90)), iconButton("rotate-cw", t("Rotate right"), () => rotate(90)));
    buttons.append(iconButton("undo-2", t("Reset"), () => { state.rotation = 0; renderSource(); renderDisplay(); defaultBox(); }));
    const preview = el("div", "cropper-preview" + (opts.round ? " is-round" : ""));
    const previewCanvas = el("canvas");
    const size = el("span", "cropper-size");
    preview.append(previewCanvas, size);
    tools.append(ratios, buttons, preview);

    const body = el("div", "cropper-body");
    body.append(stage, tools);
    if (opts.extras && opts.extras.length) { const extras = el("div", "cropper-extras"); extras.append(...opts.extras); body.append(extras); }
    const footer = el("div", "cropper-footer");
    const cancel = el("button", "btn ghost", { type: "button" });
    cancel.textContent = t("Cancel");
    cancel.addEventListener("click", () => finish(null));
    const apply = el("button", "btn primary", { type: "button" });
    apply.textContent = opts.applyLabel || t("Apply");
    apply.addEventListener("click", () => applyCrop());
    footer.append(cancel, el("span", "spacer"), apply);
    panel.append(header, body, footer);
    overlay.append(panel);
    document.body.append(overlay);
    requestAnimationFrame(() => overlay.classList.add("is-open"));
    const ctx = canvas.getContext("2d");

    function renderSource() {
      const swap = state.rotation === 90 || state.rotation === 270;
      const nw = swap ? img.naturalHeight : img.naturalWidth;
      const nh = swap ? img.naturalWidth : img.naturalHeight;
      const src = state.source;
      src.width = nw;
      src.height = nh;
      const sctx = src.getContext("2d");
      sctx.save();
      sctx.translate(nw / 2, nh / 2);
      sctx.rotate((state.rotation * Math.PI) / 180);
      sctx.drawImage(img, -img.naturalWidth / 2, -img.naturalHeight / 2);
      sctx.restore();
    }

    // The stage takes the room the window has: up to 760 px wide and 60% of the window's height.
    function renderDisplay() {
      const src = state.source;
      const maxW = Math.max(200, Math.min(760, window.innerWidth - 48));
      const maxH = Math.max(200, Math.min(560, window.innerHeight * 0.6));
      const fit = Math.min(maxW / src.width, maxH / src.height, 1);
      canvas.width = Math.max(1, Math.round(src.width * fit));
      canvas.height = Math.max(1, Math.round(src.height * fit));
      state.scale = canvas.width / src.width;
      ctx.drawImage(src, 0, 0, canvas.width, canvas.height);
      stage.style.width = canvas.width + "px";
      stage.style.height = canvas.height + "px";
    }

    function biggest() {
      const w = canvas.width, h = canvas.height;
      if (!state.ratio) return { w, h };
      return w / h > state.ratio ? { w: h * state.ratio, h } : { w, h: w / state.ratio };
    }
    function centred(w, h) {
      state.box = { w, h, x: (canvas.width - w) / 2, y: (canvas.height - h) / 2 };
      paint();
    }
    function defaultBox() {
      const most = biggest();
      const k = state.ratio ? 0.9 : 0.85;
      centred(most.w * k, most.h * k);
    }
    function fill() {
      const most = biggest();
      centred(most.w, most.h);
    }

    function clamp() {
      const b = state.box;
      if (state.ratio) {
        b.w = Math.min(b.w, canvas.width, canvas.height * state.ratio);
        b.h = b.w / state.ratio;
      } else {
        b.w = Math.min(b.w, canvas.width);
        b.h = Math.min(b.h, canvas.height);
      }
      b.x = Math.max(0, Math.min(b.x, canvas.width - b.w));
      b.y = Math.max(0, Math.min(b.y, canvas.height - b.h));
    }

    let previewQueued = false;
    function paint() {
      clamp();
      const b = state.box;
      boxEl.style.left = b.x + "px";
      boxEl.style.top = b.y + "px";
      boxEl.style.width = b.w + "px";
      boxEl.style.height = b.h + "px";
      if (!previewQueued) { previewQueued = true; requestAnimationFrame(drawPreview); }
    }

    function sourceBox() {
      const b = state.box;
      return { sx: b.x / state.scale, sy: b.y / state.scale, sw: b.w / state.scale, sh: b.h / state.scale };
    }
    function outSize() {
      const { sw, sh } = sourceBox();
      const max = opts.maxOutput || Infinity;
      const k = Math.min(1, max / sw, max / sh);
      const w = Math.max(1, Math.round(sw * k));
      return { w, h: Math.max(1, state.ratio ? Math.round(w / state.ratio) : Math.round(sh * k)) };
    }
    function drawPreview() {
      previewQueued = false;
      const { sx, sy, sw, sh } = sourceBox();
      const k = Math.min(72 / sw, 72 / sh);
      previewCanvas.width = Math.max(1, Math.round(sw * k));
      previewCanvas.height = Math.max(1, Math.round(sh * k));
      previewCanvas.getContext("2d").drawImage(state.source, sx, sy, sw, sh, 0, 0, previewCanvas.width, previewCanvas.height);
      const out = output === "box" ? { w: Math.round(sw), h: Math.round(sh) } : outSize();
      size.textContent = out.w + " × " + out.h + " px";
    }

    function rotate(delta) {
      state.rotation = ((state.rotation + delta) % 360 + 360) % 360;
      renderSource();
      renderDisplay();
      defaultBox();
    }

    // Zoom = the frame grows or shrinks around its centre (a factor above 1 shows more of the picture).
    function zoom(factor) {
      const b = state.box;
      const cx = b.x + b.w / 2, cy = b.y + b.h / 2;
      const minW = state.ratio ? Math.max(MIN_SIDE, MIN_SIDE * state.ratio) : MIN_SIDE;
      let w = Math.max(minW, b.w * factor);
      let h = state.ratio ? w / state.ratio : Math.max(MIN_SIDE, b.h * factor);
      const most = biggest();
      if (state.ratio && w > most.w) { w = most.w; h = most.h; }
      state.box = { w, h, x: cx - w / 2, y: cy - h / 2 };
      paint();
    }

    // ---- moving and sizing the frame with the pointer; two fingers pinch to zoom ----
    let drag = null;
    const pointers = new Map();
    const pointIn = (e) => { const r = canvas.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
    const spread = () => { const [a, b] = [...pointers.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };

    function down(mode, e) {
      e.preventDefault();
      pointers.set(e.pointerId, pointIn(e));
      if (pointers.size === 2) { drag = { mode: "pinch", start: spread(), box: { ...state.box } }; return; }
      if (mode === "pinch") return; // one finger on the picture outside the frame does nothing
      const p = pointIn(e);
      drag = { mode, x: p.x, y: p.y, box: { ...state.box } };
      boxEl.classList.add("is-dragging");
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
      window.addEventListener("pointercancel", up);
    }
    function move(e) {
      if (!drag) return;
      if (pointers.has(e.pointerId)) pointers.set(e.pointerId, pointIn(e));
      if (drag.mode === "pinch") {
        if (pointers.size < 2) return;
        state.box = { ...drag.box };
        zoom(drag.start / Math.max(1, spread()));
        return;
      }
      const p = pointIn(e);
      const dx = p.x - drag.x, dy = p.y - drag.y, s = drag.box, m = drag.mode;
      const b = { ...s };
      if (m === "move") { b.x = s.x + dx; b.y = s.y + dy; state.box = b; paint(); return; }
      const roomW = m.includes("w") ? s.x + s.w : canvas.width - s.x;
      const roomH = m.includes("n") ? s.y + s.h : canvas.height - s.y;
      if (state.ratio) {
        if (m === "n" || m === "s") b.w = (m === "s" ? s.h + dy : s.h - dy) * state.ratio;
        else b.w = m.includes("e") ? s.w + dx : s.w - dx;
        b.w = Math.max(Math.max(MIN_SIDE, MIN_SIDE * state.ratio), Math.min(b.w, roomW, roomH * state.ratio));
        b.h = b.w / state.ratio;
      } else {
        if (m.includes("e")) b.w = s.w + dx;
        if (m.includes("w")) b.w = s.w - dx;
        if (m.includes("s")) b.h = s.h + dy;
        if (m.includes("n")) b.h = s.h - dy;
        b.w = Math.max(MIN_SIDE, Math.min(b.w, roomW));
        b.h = Math.max(MIN_SIDE, Math.min(b.h, roomH));
      }
      if (m.includes("w")) b.x = s.x + s.w - b.w;
      if (m.includes("n")) b.y = s.y + s.h - b.h;
      state.box = b;
      paint();
    }
    function up(e) {
      pointers.delete(e.pointerId);
      if (pointers.size) return;
      drag = null;
      boxEl.classList.remove("is-dragging");
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
    }
    boxEl.addEventListener("pointerdown", (e) => down(e.target.dataset.handle || "move", e));
    canvas.addEventListener("pointerdown", (e) => down("pinch", e));
    boxEl.addEventListener("dblclick", fill);
    stage.addEventListener("wheel", (e) => { e.preventDefault(); zoom(e.deltaY > 0 ? 1.06 : 1 / 1.06); }, { passive: false });

    // ---- keys: arrows move the frame (Shift: 10 px), + and - zoom, Enter applies, Escape closes ----
    overlay.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(null); return; }
      if (e.key === "Enter" && !e.target.closest("button, .cropper-extras")) { e.preventDefault(); applyCrop(); return; }
      if (e.target !== boxEl) return;
      const step = e.shiftKey ? 10 : 1;
      const at = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
      if (at) { e.preventDefault(); state.box.x += at[0]; state.box.y += at[1]; paint(); }
      else if (e.key === "+" || e.key === "=") { e.preventDefault(); zoom(1 / 1.06); }
      else if (e.key === "-") { e.preventDefault(); zoom(1.06); }
    });
    overlay.addEventListener("pointerdown", (e) => { if (e.target === overlay) finish(null); });

    let settled = false;
    function finish(value) {
      if (settled) return;
      settled = true;
      overlay.classList.remove("is-open");
      setTimeout(() => overlay.remove(), 160);
      resolve(value);
    }

    function applyCrop() {
      const { sx, sy, sw, sh } = sourceBox();
      if (output === "box") {
        const W = state.source.width, H = state.source.height;
        finish({ box: [sx / W, sy / H, (sx + sw) / W, (sy + sh) / H].map((v) => Math.min(1, Math.max(0, v))) });
        return;
      }
      const o = outSize();
      const out = document.createElement("canvas");
      out.width = o.w;
      out.height = o.h;
      const octx = out.getContext("2d");
      // White under transparent pixels, so a JPEG fallback never turns them black.
      octx.fillStyle = "#ffffff";
      octx.fillRect(0, 0, out.width, out.height);
      octx.drawImage(state.source, sx, sy, sw, sh, 0, 0, out.width, out.height);
      const webp = out.toDataURL("image/webp").indexOf("data:image/webp") === 0;
      const type = webp ? "image/webp" : "image/jpeg";
      out.toBlob((blob) => {
        finish(blob ? new File([blob], (opts.outputName || "picture") + (webp ? ".webp" : ".jpg"), { type }) : null);
      }, type, 0.9);
    }

    renderSource();
    renderDisplay();
    defaultBox();
    boxEl.focus({ preventScroll: true });
  }

  function updatePreview(input, url) {
    const wrap = input.closest(".avatar-upload");
    if (!wrap) return;
    let img = wrap.querySelector("img.avatar-circle");
    if (!img) {
      const placeholder = wrap.querySelector(".avatar-circle");
      img = document.createElement("img");
      img.className = placeholder ? placeholder.className : "avatar-circle avatar-large";
      img.alt = "";
      if (placeholder) placeholder.replaceWith(img);
      else wrap.insertBefore(img, wrap.firstChild);
    }
    img.src = url;
  }

  window.CCCrop = { open };
  window.CCAvatarCropper = { init, edit, crop, open };
  document.addEventListener("DOMContentLoaded", () => init(document));
})();
