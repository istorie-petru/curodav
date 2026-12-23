/* The explorer's file viewers, wired when their window opens (templates/viewer_*_modal.html): a code editor with
   highlighting and line numbers, Markdown files in the note editor, a picture editor (rotate, flip, crop, resize) and a video player with its controls in
   the footer. Editor settings are kept per browser. */
(function () {
    const toast = (message, variant) => { cd.toast({ message, variant }); };
    const footerOf = () => document.getElementById("modal-footer") || document;
    const dialogOf = () => document.getElementById("modal-dialog") || document;

    /* Text editor ----------------------------------------------------------------------------------------------- */
    const SETTINGS_KEY = "cc-code-editor";
    const defaults = { numbers: true, wrap: false, highlight: true, size: 14, tabs: 4 };
    function loadSettings() { try { return { ...defaults, ...JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}") }; } catch (e) { return { ...defaults }; } }
    function saveSettings(s) { try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(s)); } catch (e) { /* kept for this window only */ } }
    const loaded = {};
    function addScript(src) {
        return loaded[src] || (loaded[src] = new Promise((resolve, reject) => {
            const tag = document.createElement("script");
            tag.src = src;
            tag.onload = resolve;
            tag.onerror = () => { delete loaded[src]; reject(new Error(src)); };
            document.head.appendChild(tag);
        }));
    }
    function addCss(href) {
        if (!href || document.querySelector('link[href="' + href + '"]')) return;
        const link = document.createElement("link");
        link.rel = "stylesheet";
        link.href = href;
        document.head.appendChild(link);
    }

    async function saveText(path, text) {
        const response = await fetch("/explorer/files/save-text", { method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
            body: JSON.stringify({ path, text }) });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "Not saved");
    }

    // Text and code files: CodeMirror (static/notebook/vendor/codemirror.bundle.js, createCode) with Prism's colours.
    async function wireEditor(box) {
        if (box.dataset.wired) return;
        box.dataset.wired = "1";
        const source = box.querySelector(".ce-source");
        const footer = footerOf(), status = footer.querySelector("[data-ce-status]"), saveBtn = footer.querySelector("[data-ce-save]");
        const lang = status ? status.dataset.ceLabel : "";
        const readOnly = box.hasAttribute("data-readonly");
        let settings = loadSettings(), saved = source.value, editor = null;
        addCss(box.dataset.prismCss);
        try {
            if (!window.Prism) await addScript(box.dataset.prism);
            if (!(window.CurodavRawEditor && window.CurodavRawEditor.createCode)) await addScript(box.dataset.cm);
        } catch (e) { toast("Could not open the editor", "error"); return; }
        if (!box.isConnected) return;

        function where() {
            if (!status || !editor) return;
            const at = editor.caret();
            status.textContent = lang + " · Ln " + at.line + ", Col " + at.col + (editor.getText() !== saved ? " · not saved" : "");
        }
        async function save() {
            if (!saveBtn || readOnly || saveBtn.disabled) return;
            saveBtn.disabled = true;
            const text = editor.getText();
            try {
                await saveText(box.dataset.path, text);
                saved = text;
                toast("Saved");
                where();
            } catch (err) { toast(err.message, "error"); }
            saveBtn.disabled = false;
        }
        const head = document.getElementById("modal-dialog") || document; // the settings are in the header's menu
        const choices = [...head.querySelectorAll("[data-ce-setting]")], tabs = head.querySelector("[data-ce-tabs]"); // found now: an open menu is out of the window
        function apply() {
            box.style.setProperty("--ce-size", settings.size + "px");
            choices.forEach((b) => {
                const k = b.dataset.ceSetting;
                if (k in settings && typeof settings[k] === "boolean") b.setAttribute("aria-checked", String(settings[k]));
            });
            if (tabs) tabs.textContent = settings.tabs;
        }
        const styled = document.querySelector("style[nonce], script[nonce]");
        editor = window.CurodavRawEditor.createCode(box, {
            text: source.value, lang: box.dataset.lang, readOnly, nonce: styled ? styled.nonce : "", label: box.dataset.label,
            numbers: settings.numbers, wrap: settings.wrap, tabs: settings.tabs, highlight: settings.highlight,
            onCaret: where, keys: { "Mod-s": save },
        });
        if (saveBtn) saveBtn.addEventListener("click", save);
        choices.forEach((b) => b.addEventListener("click", () => {
            const k = b.dataset.ceSetting;
            if (k === "smaller") settings.size = Math.max(10, settings.size - 1);
            else if (k === "larger") settings.size = Math.min(24, settings.size + 1);
            else if (k === "tabs") settings.tabs = settings.tabs === 4 ? 2 : settings.tabs === 2 ? 8 : 4;
            else settings[k] = !settings[k];
            if (k in { numbers: 1, wrap: 1, tabs: 1, highlight: 1 }) editor.set(k, settings[k]);
            saveSettings(settings);
            apply();
        }));
        apply();
        where();
        editor.focus();
    }

    // Markdown files: the note editor's compact core (static/md_field.js), saved back as Markdown with Save or Ctrl+S.
    function wireMarkdown(box) {
        if (box.dataset.wired) return;
        box.dataset.wired = "1";
        const area = box.querySelector("textarea[data-md]");
        const footer = footerOf(), status = footer.querySelector("[data-ce-status]"), saveBtn = footer.querySelector("[data-ce-save]");
        const lang = status ? status.dataset.ceLabel : "";
        let saved = area.value;
        const ending = /\n$/.test(saved) ? "\n" : "";
        const current = () => (area.value.endsWith(ending) ? area.value : area.value + ending);
        const mark = () => { if (status) status.textContent = lang + (current() !== saved ? " · not saved" : ""); };
        async function save() {
            if (!saveBtn || saveBtn.disabled) return;
            saveBtn.disabled = true;
            const text = current();
            try {
                await saveText(box.dataset.path, text);
                saved = text;
                toast("Saved");
                mark();
            } catch (err) { toast(err.message, "error"); }
            saveBtn.disabled = false;
        }
        area.addEventListener("input", mark);
        box.addEventListener("keydown", (e) => {
            if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "s") { e.preventDefault(); e.stopPropagation(); save(); }
        }, true);
        if (saveBtn) saveBtn.addEventListener("click", save);
        if (window.ccMdField) window.ccMdField.attach(area);
    }

    /* Picture editor -------------------------------------------------------------------------------------------- */
    // Edits are kept as a recipe (crop in source pixels, rotation, flip, output size) and drawn from the original each time,
    // so nothing loses quality until the picture is saved.
    function wireImage(box) {
        if (box.dataset.wired) return;
        box.dataset.wired = "1";
        const canvas = box.querySelector(".iv-canvas"), cropEl = box.querySelector("[data-iv-cropbox]");
        const tools = box.querySelector("[data-iv-tools]"), cropBar = box.querySelector("[data-iv-cropbar]"), cropSize = box.querySelector("[data-iv-cropsize]");
        const footer = footerOf(), hint = footer.querySelector("[data-iv-hint]"), ctx = canvas.getContext("2d");
        const wIn = box.querySelector('[data-iv-size="w"]'), hIn = box.querySelector('[data-iv-size="h"]'), pIn = box.querySelector('[data-iv-size="pct"]');
        const original = new Image();
        let state = null, lock = true, changed = false, rect = null, aspect = 0;

        const fresh = () => ({ rotate: 0, flip: false, crop: null, width: 0, height: 0 });
        function baseSize() {
            const c = state.crop || { x: 0, y: 0, w: original.naturalWidth, h: original.naturalHeight };
            const turned = state.rotate % 180 !== 0;
            return { c, w: turned ? c.h : c.w, h: turned ? c.w : c.h };
        }
        function draw() {
            const { c, w, h } = baseSize();
            const outW = state.width || w, outH = state.height || h;
            canvas.width = outW;
            canvas.height = outH;
            ctx.save();
            ctx.imageSmoothingQuality = "high";
            ctx.translate(outW / 2, outH / 2);
            ctx.rotate((state.rotate * Math.PI) / 180);
            if (state.flip) ctx.scale(-1, 1);
            const turned = state.rotate % 180 !== 0;
            const dw = turned ? outH : outW, dh = turned ? outW : outH;
            ctx.drawImage(original, c.x, c.y, c.w, c.h, -dw / 2, -dh / 2, dw, dh);
            ctx.restore();
            if (document.activeElement !== wIn) wIn.value = outW;
            if (document.activeElement !== hIn) hIn.value = outH;
            if (document.activeElement !== pIn) pIn.value = Math.round((outW / w) * 100);
            footer.querySelectorAll('[data-iv="save-copy"], [data-iv="save-replace"]').forEach((b) => { b.disabled = !changed; });
            box.querySelector('[data-iv="reset"]').disabled = !changed;
            box.querySelector('[data-iv="flip"]').setAttribute("aria-pressed", String(state.flip));
            hint.textContent = original.naturalWidth + " × " + original.naturalHeight + (changed ? " → " + outW + " × " + outH : "");
        }
        function change(fn) { fn(); changed = true; draw(); }

        // The crop box lives in the picture's on-screen pixels; Apply maps it back to the source pixels.
        function shown() {
            const r = canvas.getBoundingClientRect();
            return { w: r.width, h: r.height, scale: canvas.width / r.width };
        }
        function placeCrop() {
            const v = shown();
            Object.assign(cropEl.style, { left: rect.x + "px", top: rect.y + "px", width: rect.w + "px", height: rect.h + "px" });
            cropSize.textContent = Math.round(rect.w * v.scale) + " × " + Math.round(rect.h * v.scale);
        }
        function fitAspect(anchor) {
            if (!aspect) return;
            const v = shown();
            let w = rect.w, h = w / aspect;
            if (h > v.h) { h = v.h; w = h * aspect; }
            if (rect.x + w > v.w) { w = v.w - rect.x; h = w / aspect; }
            if (rect.y + h > v.h) { h = v.h - rect.y; w = h * aspect; }
            if (anchor === "center") { rect.x = (v.w - w) / 2; rect.y = (v.h - h) / 2; }
            rect.w = w; rect.h = h;
        }
        function startCrop() {
            const v = shown();
            rect = { x: v.w * 0.08, y: v.h * 0.08, w: v.w * 0.84, h: v.h * 0.84 };
            fitAspect("center");
            cropEl.hidden = false; cropBar.hidden = false; tools.hidden = true;
            placeCrop();
        }
        function endCrop(keep) {
            if (keep && rect && rect.w > 2 && rect.h > 2) {
                const area = toSource(rect);
                change(() => { state.crop = area; state.width = state.height = 0; });
            }
            rect = null; cropEl.hidden = true; cropBar.hidden = true; tools.hidden = false;
        }
        function toSource(r) {
            const v = shown();
            const { c } = baseSize();
            const W = state.rotate % 180 ? c.h : c.w, H = state.rotate % 180 ? c.w : c.h;
            const kx = W / canvas.width, ky = H / canvas.height;
            let x = r.x * v.scale * kx, y = r.y * v.scale * ky, cw = r.w * v.scale * kx, ch = r.h * v.scale * ky;
            if (state.flip) x = W - x - cw;
            let out;
            if (state.rotate === 0) out = { x, y, w: cw, h: ch };
            else if (state.rotate === 90) out = { x: y, y: W - x - cw, w: ch, h: cw };
            else if (state.rotate === 180) out = { x: W - x - cw, y: H - y - ch, w: cw, h: ch };
            else out = { x: H - y - ch, y: x, w: ch, h: cw };
            return { x: Math.round(c.x + out.x), y: Math.round(c.y + out.y), w: Math.max(1, Math.round(out.w)), h: Math.max(1, Math.round(out.h)) };
        }
        cropEl.addEventListener("pointerdown", (e) => {
            e.preventDefault();
            const handle = e.target.dataset.handle || "move", v = shown(), start = { ...rect }, x0 = e.clientX, y0 = e.clientY;
            cropEl.setPointerCapture(e.pointerId);
            const min = 16;
            const move = (ev) => {
                const dx = ev.clientX - x0, dy = ev.clientY - y0;
                let { x, y, w, h } = start;
                if (handle === "move") { x = Math.min(Math.max(0, x + dx), v.w - w); y = Math.min(Math.max(0, y + dy), v.h - h); }
                else {
                    if (handle.includes("e")) w = Math.min(Math.max(min, w + dx), v.w - x);
                    if (handle.includes("s")) h = Math.min(Math.max(min, h + dy), v.h - y);
                    if (handle.includes("w")) { const nx = Math.min(Math.max(0, x + dx), x + w - min); w += x - nx; x = nx; }
                    if (handle.includes("n")) { const ny = Math.min(Math.max(0, y + dy), y + h - min); h += y - ny; y = ny; }
                    if (aspect) {
                        if (handle === "n" || handle === "s") w = h * aspect; else h = w / aspect;
                        if (handle.includes("n")) y = start.y + start.h - h;
                        if (handle.includes("w")) x = start.x + start.w - w;
                        if (x < 0 || y < 0 || x + w > v.w || y + h > v.h) return;
                    }
                }
                rect = { x, y, w, h };
                placeCrop();
            };
            cropEl.addEventListener("pointermove", move);
            cropEl.addEventListener("pointerup", () => cropEl.removeEventListener("pointermove", move), { once: true });
        });
        box.querySelectorAll("[data-iv-aspect]").forEach((chip) => chip.addEventListener("click", () => {
            const key = chip.dataset.ivAspect;
            box.querySelectorAll("[data-iv-aspect]").forEach((c) => { c.classList.toggle("is-on", c === chip); c.setAttribute("aria-checked", String(c === chip)); });
            if (key === "free") aspect = 0;
            else if (key === "original") aspect = canvas.width / canvas.height;
            else { const [a, b] = key.split(":").map(Number); aspect = a / b; }
            if (rect) { fitAspect("center"); placeCrop(); }
        }));
        dialogOf().addEventListener("keydown", (e) => {
            if (!box.isConnected || !rect) return;
            if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); endCrop(false); }
            else if (e.key === "Enter") { e.preventDefault(); endCrop(true); }
        }, true);
        // When the picture's size on screen changes (window resized, bars swapped), the crop box scales with it.
        let lastW = 0;
        new ResizeObserver(() => {
            const w = canvas.getBoundingClientRect().width;
            if (rect && lastW && w && w !== lastW) { const k = w / lastW; rect = { x: rect.x * k, y: rect.y * k, w: rect.w * k, h: rect.h * k }; placeCrop(); }
            lastW = w;
        }).observe(canvas);

        function sized(which) {
            const { w, h } = baseSize();
            const cur = { w: state.width || w, h: state.height || h };
            let nw = cur.w, nh = cur.h;
            if (which === "pct") { const p = Math.min(400, Math.max(1, parseFloat(pIn.value) || 100)) / 100; nw = Math.round(w * p); nh = Math.round(h * p); }
            else {
                nw = parseInt(wIn.value, 10) || cur.w; nh = parseInt(hIn.value, 10) || cur.h;
                if (lock) { if (which === "w") nh = Math.round((nw * h) / w); else nw = Math.round((nh * w) / h); }
            }
            change(() => { state.width = Math.min(20000, Math.max(1, nw)); state.height = Math.min(20000, Math.max(1, nh)); });
        }
        [[wIn, "w"], [hIn, "h"], [pIn, "pct"]].forEach(([input, which]) => {
            input.addEventListener("change", () => sized(which));
            input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } });
        });

        async function save(replace) {
            const blob = await new Promise((r) => canvas.toBlob(r, box.dataset.type, 0.92));
            if (!blob) { toast("The picture could not be prepared", "error"); return; }
            const form = new FormData();
            form.append("path", box.dataset.path);
            form.append("mode", replace ? "replace" : "copy");
            form.append("file", blob, "picture");
            const response = await fetch("/explorer/files/save-image", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: form });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) { toast(data.error || "Not saved", "error"); return; }
            toast(replace ? t("Picture saved") : t("Saved as %(name)s", { name: data.path.split("/").pop() }));
            if (typeof explorerNavigate === "function" && document.getElementById("explorer")) explorerNavigate(window.location.href, false);
            else window.location.reload();
        }
        const act = (what, b) => {
            if (!state) return;
            if (what === "rotate-left") change(() => { state.rotate = (state.rotate + 270) % 360; [state.width, state.height] = [state.height, state.width]; });
            else if (what === "rotate-right") change(() => { state.rotate = (state.rotate + 90) % 360; [state.width, state.height] = [state.height, state.width]; });
            else if (what === "flip") change(() => { state.flip = !state.flip; });
            else if (what === "reset") { state = fresh(); changed = false; endCrop(false); draw(); }
            else if (what === "lock") { lock = !lock; b.setAttribute("aria-pressed", String(lock)); }
            else if (what === "crop") startCrop();
            else if (what === "crop-apply") endCrop(true);
            else if (what === "crop-cancel") endCrop(false);
            else if (what === "save-copy") save(false);
            else if (what === "save-replace") save(true);
        };
        box.querySelectorAll("[data-iv]").forEach((b) => b.addEventListener("click", () => act(b.dataset.iv, b)));
        footer.querySelectorAll("[data-iv]").forEach((b) => b.addEventListener("click", () => act(b.dataset.iv, b)));
        original.addEventListener("load", () => { state = fresh(); draw(); });
        original.addEventListener("error", () => { hint.textContent = t("This picture could not be opened"); });
        original.src = box.dataset.src;
    }

    /* Video player ---------------------------------------------------------------------------------------------- */
    function wireVideo(box) {
        if (box.dataset.wired) return;
        box.dataset.wired = "1";
        const video = box.querySelector("video");
        if (window.ccMusic && window.ccMusic.pause) window.ccMusic.pause();
        // The controls are the shared ones (cd.video) that Curodav Sound's cinema uses too.
        const controls = cd.video(video, {
            controls: footerOf(box), stage: document.getElementById("modal-dialog") || box, keys: dialogOf(), active: () => box.isConnected,
            idleClass: "is-idle", fullClass: "is-video-full", idleOnlyFull: true,
        });
        const observer = new MutationObserver(() => {
            if (document.body.contains(video)) return;
            observer.disconnect();
            controls.close();
        });
        observer.observe(document.body, { childList: true, subtree: true });
        video.play().catch(controls.paint);
    }

    function wireAll() {
        document.querySelectorAll("[data-code-editor]").forEach(wireEditor);
        document.querySelectorAll("[data-md-file]").forEach(wireMarkdown);
        document.querySelectorAll("[data-image-viewer]").forEach(wireImage);
        document.querySelectorAll("[data-video-viewer]").forEach(wireVideo);
    }
    document.addEventListener("cc-modal-content", wireAll);
    wireAll();
})();
