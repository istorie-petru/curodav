(function () {
  const STAGE_MAX = 480; // px, the editor's on-screen canvas box
  const MIN_SIDE = 24; // px, smallest the crop box's shorter side may get

  // Per-`kind` defaults -- everything that varies between "cropping an
  // avatar" and "cropping a banner." `kind` is derived from which
  // selector matched the input (see KINDS below), never guessed from the
  // image itself, so behavior is deterministic per upload surface.
  const KIND_CONFIG = {
    avatar: {
      maxOutput: 240,
      ratio: 1,
      ratioLabel: "Square (1:1)",
      outputName: "avatar",
      alwaysSubmit: false, // gated behind the form's own data-autosubmit, as before
    },
    banner: {
      maxOutput: 2400, // px, matches the old CCBannerUpload's own "long edge" cap -- a banner's own on-screen size (up to the full page width) has no fixed cap the way an avatar circle does, so this stays generous
      ratio: 12,
      ratioLabel: "Banner (12:1)",
      outputName: "banner",
      alwaysSubmit: true, // banner_editor.html's upload form always auto-submitted on file selection, even before this editor existed
    },
  };
  KIND_CONFIG.cover = { maxOutput: 900, ratio: 2 / 3, ratioLabel: "Cover (2:3)", outputName: "cover", alwaysSubmit: true };
  // Sound's pictures (song and album covers, artist and playlist pictures): square, kept large, never auto-submitted.
  KIND_CONFIG.square = { maxOutput: 1200, ratio: 1, ratioLabel: "Square (1:1)", outputName: "picture", alwaysSubmit: false };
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
          if (!file) return;
          openEditor(file, input, kind);
        });
      });
    });
  }

  // A square-upload-input may be cloned from a <template> at any time (Sound's windows), so it is caught by delegation.
  // After Apply the input gets the cropped file and a second `change`, marked so it does not reopen the editor; the
  // upload box's name and the form's own listeners then see the cropped picture.
  document.addEventListener("change", (e) => {
    const input = e.target;
    if (!input.matches || !input.matches(".square-upload-input")) return;
    if (input.dataset.ccCropped) { delete input.dataset.ccCropped; return; }
    const file = input.files && input.files[0];
    if (file) openEditor(file, input, "square");
  });

  // Crop a picture that no input holds (a hidden picker built in script): resolves to the cropped File, or null when
  // the editor is closed without Apply.
  function crop(file, kind) {
    return new Promise((resolve) => openEditor(file, null, kind, resolve));
  }

  function openEditor(file, input, kind, done) {
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => buildEditor(img, file.type, input, kind, done);
      img.onerror = () => { if (done) done(null); };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  }

  function buildEditor(img, mimeType, input, kind, done) {
    const config = KIND_CONFIG[kind] || KIND_CONFIG.avatar;
    const state = {
      rotation: 0, // 0 | 90 | 180 | 270
      ratio: config.ratio, // w/h, fixed for this kind -- never changes mid-edit
      // Box is in *display* (on-screen canvas) pixel space, top-left origin.
      box: { x: 0, y: 0, w: 0, h: 0 },
      naturalCanvas: document.createElement("canvas"), // full-res, current rotation
      scale: 1, // display px per natural px
    };

    const overlay = document.createElement("div");
    overlay.className = "cropper-overlay";
    overlay.innerHTML = `
      <div class="cropper-panel">
        <div class="cropper-header">
          <h2>Adjust image</h2>
          <button type="button" class="icon-btn" data-cropper-close aria-label="Close">${useIcon("x")}</button>
        </div>
        <div class="cropper-stage">
          <canvas class="cropper-canvas"></canvas>
          <div class="cropper-box">
            <div class="cropper-box-handle" data-handle="n"></div>
            <div class="cropper-box-handle" data-handle="ne"></div>
            <div class="cropper-box-handle" data-handle="e"></div>
            <div class="cropper-box-handle" data-handle="se"></div>
            <div class="cropper-box-handle" data-handle="s"></div>
            <div class="cropper-box-handle" data-handle="sw"></div>
            <div class="cropper-box-handle" data-handle="w"></div>
            <div class="cropper-box-handle" data-handle="nw"></div>
          </div>
        </div>
        <div class="cropper-toolbar">
          <span class="cropper-ratio-label">${config.ratioLabel}</span>
          <div class="cropper-rotate-group">
            <button type="button" class="icon-btn" data-rotate="-90" title="Rotate left" aria-label="Rotate left">&#8634;</button>
            <button type="button" class="icon-btn" data-rotate="90" title="Rotate right" aria-label="Rotate right">&#8635;</button>
          </div>
        </div>
        <div class="cropper-footer">
          <button type="button" class="btn ghost" data-cropper-cancel>Cancel</button>
          <button type="button" class="btn primary" data-cropper-apply>Apply</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);
    // rAF, not immediate -- lets the freshly-appended element get its
    // layout/paint before the opacity/transform transition (style.css)
    // runs, same "one frame of undropped '.is-open'" pattern modal.js uses.
    requestAnimationFrame(() => overlay.classList.add("is-open"));

    const canvas = overlay.querySelector(".cropper-canvas");
    const ctx = canvas.getContext("2d");
    const stage = overlay.querySelector(".cropper-stage");
    const boxEl = overlay.querySelector(".cropper-box");

    function renderRotatedSource() {
      const swap = state.rotation === 90 || state.rotation === 270;
      const nw = swap ? img.naturalHeight : img.naturalWidth;
      const nh = swap ? img.naturalWidth : img.naturalHeight;
      const nc = state.naturalCanvas;
      nc.width = nw;
      nc.height = nh;
      const nctx = nc.getContext("2d");
      nctx.save();
      nctx.translate(nw / 2, nh / 2);
      nctx.rotate((state.rotation * Math.PI) / 180);
      nctx.drawImage(img, -img.naturalWidth / 2, -img.naturalHeight / 2);
      nctx.restore();
    }

    function renderDisplay() {
      const nc = state.naturalCanvas;
      const fit = Math.min(STAGE_MAX / nc.width, STAGE_MAX / nc.height, 1);
      canvas.width = Math.round(nc.width * fit);
      canvas.height = Math.round(nc.height * fit);
      state.scale = canvas.width / nc.width;
      ctx.drawImage(nc, 0, 0, canvas.width, canvas.height);
      stage.style.width = canvas.width + "px";
      stage.style.height = canvas.height + "px";
    }

    function defaultBox() {
      const w = canvas.width;
      const h = canvas.height;
      let bw = w * 0.8;
      let bh = h * 0.8;
      if (bw / bh > state.ratio) bw = bh * state.ratio;
      else bh = bw / state.ratio;
      state.box = { x: (w - bw) / 2, y: (h - bh) / 2, w: bw, h: bh };
      paintBox();
    }

    function clampBox() {
      const b = state.box;
      // Shrink both sides together (never one axis alone, which is what
      // used to let a drag past the canvas edge squash the ratio).
      b.w = Math.min(b.w, canvas.width, canvas.height * state.ratio);
      b.h = b.w / state.ratio;
      b.x = Math.max(0, Math.min(b.x, canvas.width - b.w));
      b.y = Math.max(0, Math.min(b.y, canvas.height - b.h));
    }

    function paintBox() {
      clampBox();
      const b = state.box;
      boxEl.style.left = b.x + "px";
      boxEl.style.top = b.y + "px";
      boxEl.style.width = b.w + "px";
      boxEl.style.height = b.h + "px";
    }

    function rotate(delta) {
      state.rotation = ((state.rotation + delta) % 360 + 360) % 360;
      renderRotatedSource();
      renderDisplay();
      defaultBox(); // resetting the box on rotate is simpler and more
                     // predictable than trying to remap an arbitrary
                     // rectangle through a 90-degree axis swap
    }

    // --- Drag to move, drag handles to resize -----------------------------
    let drag = null; // { mode: 'move'|'nw'|'n'|..., startX, startY, startBox }

    function pointerDown(mode, e) {
      e.preventDefault();
      const p = pointFromEvent(e);
      drag = { mode, startX: p.x, startY: p.y, startBox: { ...state.box } };
      window.addEventListener("pointermove", pointerMove);
      window.addEventListener("pointerup", pointerUp);
    }

    function pointFromEvent(e) {
      const rect = canvas.getBoundingClientRect();
      return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    }

    function pointerMove(e) {
      if (!drag) return;
      const p = pointFromEvent(e);
      const dx = p.x - drag.startX;
      const dy = p.y - drag.startY;
      const sb = drag.startBox;
      let b = { ...sb };

      if (drag.mode === "move") {
        b.x = sb.x + dx;
        b.y = sb.y + dy;
      } else {
        // Resize from whichever edge(s) the handle represents; the ratio
        // lock then recomputes the other dimension (a pure n/s handle
        // drives height, every other handle drives width).
        const m = drag.mode;
        if (m === "n" || m === "s") {
          b.h = m === "s" ? sb.h + dy : sb.h - dy;
          b.w = b.h * state.ratio;
        } else {
          b.w = m.includes("e") ? sb.w + dx : sb.w - dx;
        }
        // Cap the size by the room actually available on the side(s)
        // being dragged toward, measured from the edge(s) that stay put,
        // so hitting the canvas edge stops the box instead of letting
        // clampBox() shove it sideways.
        const roomW = m.includes("w") ? sb.x + sb.w : canvas.width - sb.x;
        const roomH = m.includes("n") ? sb.y + sb.h : canvas.height - sb.y;
        const minW = Math.max(MIN_SIDE, MIN_SIDE * state.ratio);
        b.w = Math.max(minW, Math.min(b.w, roomW, roomH * state.ratio));
        b.h = b.w / state.ratio;
        // Re-anchor the edge(s) that shouldn't have moved.
        if (m.includes("w")) b.x = sb.x + sb.w - b.w;
        if (m.includes("n")) b.y = sb.y + sb.h - b.h;
      }
      state.box = b;
      paintBox();
    }

    function pointerUp() {
      drag = null;
      window.removeEventListener("pointermove", pointerMove);
      window.removeEventListener("pointerup", pointerUp);
    }

    boxEl.addEventListener("pointerdown", (e) => {
      if (e.target.dataset.handle) return; // handled by its own listener below
      pointerDown("move", e);
    });
    overlay.querySelectorAll(".cropper-box-handle").forEach((h) => {
      h.addEventListener("pointerdown", (e) => pointerDown(h.dataset.handle, e));
    });

    // --- Toolbar -------------------------------------------------------
    overlay.querySelectorAll("[data-rotate]").forEach((b) => {
      b.addEventListener("click", () => rotate(parseInt(b.dataset.rotate, 10)));
    });

    let settled = false;
    function closeEditor(clearInput) {
      overlay.classList.remove("is-open");
      setTimeout(() => overlay.remove(), 160);
      if (done) { if (clearInput && !settled) { settled = true; done(null); } return; }
      if (clearInput && input) {
        input.value = "";
        if (kind === "square") input.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
    overlay.querySelector("[data-cropper-close]").addEventListener("click", () => closeEditor(true));
    overlay.querySelector("[data-cropper-cancel]").addEventListener("click", () => closeEditor(true));

    overlay.querySelector("[data-cropper-apply]").addEventListener("click", () => {
      const b = state.box;
      // Map the display-space box back to the (rotated) natural-resolution
      // source so the output isn't limited to the on-screen stage size.
      const sx = b.x / state.scale;
      const sy = b.y / state.scale;
      const sw = b.w / state.scale;
      const sh = b.h / state.scale;

      const outScale = Math.min(1, config.maxOutput / sw, config.maxOutput / sh);
      const out = document.createElement("canvas");
      out.width = Math.max(1, Math.round(sw * outScale));
      // Derived from width, not rounded independently, so the saved file
      // is exactly the locked ratio rather than off by a rounding pixel.
      out.height = Math.max(1, Math.round(out.width / state.ratio));
      const octx = out.getContext("2d");
      // White underneath transparent pixels (a cropped PNG/WEBP source
      // with alpha) so a JPEG-fallback encode doesn't turn transparency
      // black -- JPEG has no alpha channel, and an un-filled canvas
      // defaults to transparent, which browsers encode as black. Applied
      // unconditionally (not just on the JPEG-fallback branch below) so
      // the output looks identical regardless of which format a given
      // browser ends up encoding to -- an avatar/banner is always shown
      // over a white/card background in this app anyway, so there's
      // nothing lost by not preserving alpha even when WebP could.
      octx.fillStyle = "#ffffff";
      octx.fillRect(0, 0, out.width, out.height);
      octx.drawImage(state.naturalCanvas, sx, sy, sw, sh, 0, 0, out.width, out.height);

      const supportsWebp = out.toDataURL("image/webp").indexOf("data:image/webp") === 0;
      const outType = supportsWebp ? "image/webp" : "image/jpeg";
      const outExt = supportsWebp ? "webp" : "jpg";

      out.toBlob(
        (blob) => {
          if (!blob) return;
          const croppedFile = new File([blob], `${config.outputName}.${outExt}`, { type: outType });
          if (done) { settled = true; closeEditor(false); done(croppedFile); return; }
          const dt = new DataTransfer();
          dt.items.add(croppedFile);
          input.files = dt.files;
          updatePreview(input, out.toDataURL(outType, 0.9));
          closeEditor(false);
          if (kind === "square") { input.dataset.ccCropped = "1"; input.dispatchEvent(new Event("change", { bubbles: true })); }
          const form = input.form;
          if (form && (config.alwaysSubmit || form.hasAttribute("data-autosubmit"))) form.requestSubmit();
        },
        outType,
        0.88
      );
    });

    renderRotatedSource();
    renderDisplay();
    defaultBox();
  }

  function updatePreview(input, dataUrl) {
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
    img.src = dataUrl;
  }

  // Minimal inline-SVG helper -- this overlay is built at runtime, not
  // server-rendered, so it can't call the Jinja `icon()` global. Reuses
  // the same sprite (templates/_icons_sprite.html, included once in
  // base.html) via <use>, exactly like every server-rendered icon does.
  function useIcon(name) {
    return `<svg class="icon icon-sm" aria-hidden="true"><use href="#icon-${name}"></use></svg>`;
  }

  // Re-open the crop editor on an image that is already stored (the upload
  // modal's Edit button): fetch it, then run the same editor a freshly picked
  // file gets. Apply fills `input` and the form's autosubmit takes it from there.
  async function edit(url, input, kind) {
    const resp = await fetch(url);
    if (!resp.ok) return;
    const blob = await resp.blob();
    openEditor(new File([blob], "current", { type: blob.type }), input, kind);
  }

  window.CCAvatarCropper = { init, edit, crop };
  document.addEventListener("DOMContentLoaded", () => init(document));
})();
