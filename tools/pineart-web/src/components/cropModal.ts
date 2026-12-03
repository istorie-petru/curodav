/**
 * Crop modal: one mechanism for the avatar, the banner, a board cover and a free crop. A box over the picture is moved
 * by dragging it and sized by its corner; the preset targets keep their ratio.
 */

import { api } from "../api";
import { store } from "../store";
import type { CropTarget, Item } from "../types";
import { createSelect } from "./select";
import { appendModalActions, el, guard, openModal, toggleSwitch } from "../ui";

const PRESETS: Record<CropTarget, { title: string; aspect: number; round: boolean }> = {
  avatar: { title: "Crop for avatar", aspect: 1, round: true },
  banner: { title: "Crop for banner", aspect: 3.2, round: false },
  board_cover: { title: "Crop for board cover", aspect: 1.5, round: false },
};

const RATIO_CHOICES: { label: string; value: string }[] = [
  { label: "Free", value: "" },
  { label: "1:1", value: "1" },
  { label: "4:3", value: String(4 / 3) },
  { label: "3:2", value: String(3 / 2) },
  { label: "16:9", value: String(16 / 9) },
  { label: "3:4 (portrait)", value: String(3 / 4) },
  { label: "9:16 (portrait)", value: String(9 / 16) },
];

export interface CropModalOptions {
  item: Item;
  target: CropTarget | null;
  boardId?: number;
  onDone: (derived: Item) => void;
}

export function openCropModal(options: CropModalOptions): void {
  const preset = options.target ? PRESETS[options.target] : null;
  const modal = openModal({ className: "crop-modal-body", maxWidth: "560px", title: preset ? preset.title : "Crop / resize" });

  const stage = el("div", { class: `crop-stage-wrap${preset?.round ? " crop-round" : ""}` });
  const frame = el("div", { class: "crop-frame" });
  const image = el("img", { src: options.item.urls.display, alt: "", draggable: "false" }) as HTMLImageElement;
  const boxEl = el("div", { class: "crop-box" });
  const handle = el("div", { class: "crop-handle" });
  boxEl.append(handle);
  frame.append(image, boxEl);
  stage.append(frame);

  // The box in fractions of the picture, which is what survives the modal being resized.
  const box = { x: 0.1, y: 0.1, w: 0.8, h: 0.8 };
  let aspect = preset?.aspect ?? Number(store.lastCropAspect ?? "") ?? 0;

  const draw = () => {
    boxEl.style.left = `${box.x * 100}%`;
    boxEl.style.top = `${box.y * 100}%`;
    boxEl.style.width = `${box.w * 100}%`;
    boxEl.style.height = `${box.h * 100}%`;
    syncResize();
  };
  // Height of the box as a fraction, for a width fraction, at the chosen ratio.
  const heightFor = (w: number) => (w * options.item.width) / aspect / options.item.height;
  const fit = () => {
    if (aspect) {
      box.w = 0.8;
      box.h = heightFor(box.w);
      if (box.h > 0.8) {
        box.h = 0.8;
        box.w = (box.h * options.item.height * aspect) / options.item.width;
      }
    } else {
      box.w = 0.8;
      box.h = 0.8;
    }
    box.x = (1 - box.w) / 2;
    box.y = (1 - box.h) / 2;
    draw();
  };

  boxEl.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    const sizing = event.target === handle;
    const start = { x: event.clientX, y: event.clientY, box: { ...box } };
    boxEl.setPointerCapture(event.pointerId);
    const move = (next: PointerEvent) => {
      const rect = frame.getBoundingClientRect();
      const dx = (next.clientX - start.x) / rect.width;
      const dy = (next.clientY - start.y) / rect.height;
      if (!sizing) {
        box.x = Math.min(1 - box.w, Math.max(0, start.box.x + dx));
        box.y = Math.min(1 - box.h, Math.max(0, start.box.y + dy));
      } else {
        box.w = Math.min(1 - box.x, Math.max(0.05, start.box.w + dx));
        box.h = aspect ? heightFor(box.w) : Math.min(1 - box.y, Math.max(0.05, start.box.h + dy));
        if (box.h > 1 - box.y) {
          box.h = 1 - box.y;
          box.w = (box.h * options.item.height * aspect) / options.item.width;
        }
      }
      draw();
    };
    boxEl.addEventListener("pointermove", move);
    boxEl.addEventListener("lostpointercapture", () => boxEl.removeEventListener("pointermove", move), { once: true });
  });

  const apply = el("button", { class: "btn btn-filled" }) as HTMLButtonElement;
  apply.textContent = "Apply crop";

  const ratioRow = el("div", { class: "field-row", style: "margin-top:12px;" });
  const ratioLabel = el("label", { class: "hint" });
  ratioLabel.textContent = "Ratio";
  const ratioSelect = createSelect(RATIO_CHOICES, preset ? "" : store.lastCropAspect ?? "", (value) => {
    aspect = Number(value) || 0;
    store.lastCropAspect = value;
    fit();
  }, { ariaLabel: "Ratio" });
  ratioRow.append(ratioLabel, ratioSelect.element);
  ratioRow.hidden = !!preset;

  const canonicalRow = el("div", { class: "hint", style: "display:flex; gap:8px; align-items:center; margin-top:12px;" });
  const canonicalToggle = toggleSwitch(true, undefined, "Show this crop as the artwork's image");
  canonicalRow.append(canonicalToggle.element, document.createTextNode("Show this crop as the artwork's image"));
  if (preset) canonicalRow.hidden = true;

  // Resizing only ever makes the result smaller; the ratio stays that of the box.
  const resizeRow = el("div", { class: "hint", style: "display:flex; gap:8px; align-items:center; margin-top:14px;" });
  const resizeSwitch = toggleSwitch(false, undefined, "Also resize the result");
  resizeRow.append(resizeSwitch.element, document.createTextNode("Also resize the result"));
  const sizeLine = el("div", { class: "hint", style: "display:flex; gap:8px; align-items:center;" });
  const slider = el("div", { class: "crop-size", role: "slider", tabindex: "0", "aria-label": "Output width" }, "<span></span>");
  const sizeText = el("span");
  sizeLine.append(slider, sizeText);
  let scale = 1;
  const selected = () => ({ w: Math.round(box.w * options.item.width), h: Math.round(box.h * options.item.height) });
  function syncResize(): void {
    sizeLine.style.display = resizeSwitch.input.checked ? "flex" : "none";
    const full = selected();
    const width = Math.max(1, Math.round(full.w * scale));
    slider.style.setProperty("--fill", `${scale * 100}%`);
    slider.setAttribute("aria-valuenow", String(width));
    sizeText.textContent = `${width} × ${Math.round(full.h * scale)} px`;
  }
  const setScale = (value: number) => {
    scale = Math.min(1, Math.max(0.1, value));
    syncResize();
  };
  slider.addEventListener("pointerdown", (event) => {
    const to = (x: number) => {
      const rect = slider.getBoundingClientRect();
      setScale((x - rect.left) / rect.width);
    };
    to(event.clientX);
    slider.setPointerCapture(event.pointerId);
    const move = (next: PointerEvent) => to(next.clientX);
    slider.addEventListener("pointermove", move);
    slider.addEventListener("lostpointercapture", () => slider.removeEventListener("pointermove", move), { once: true });
  });
  slider.addEventListener("keydown", (event) => {
    const step = event.key === "ArrowLeft" ? -0.05 : event.key === "ArrowRight" ? 0.05 : 0;
    if (step) {
      event.preventDefault();
      setScale(scale + step);
    }
  });
  resizeSwitch.input.addEventListener("change", syncResize);

  modal.body.append(stage, ratioRow, canonicalRow, resizeRow, sizeLine);
  appendModalActions(modal, apply);
  fit();

  apply.addEventListener(
    "click",
    guard(async () => {
      apply.disabled = true;
      try {
        const full = selected();
        const derived = await api.crop(options.item.id, {
          x: Math.round(box.x * options.item.width),
          y: Math.round(box.y * options.item.height),
          w: full.w,
          h: full.h,
          target: options.target,
          ...(options.boardId ? { board_id: options.boardId } : {}),
          ...(resizeSwitch.input.checked && scale < 1 ? { output_width: Math.round(full.w * scale) } : {}),
          ...(preset ? {} : { make_canonical: canonicalToggle.input.checked }),
        });
        options.onDone(derived);
        modal.close();
      } finally {
        apply.disabled = false;
      }
    }),
  );
}
