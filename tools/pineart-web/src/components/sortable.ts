/** Drag cards of a grid into a new order, with mouse or finger. A press that does not move stays a click. */
export function sortableGrid(grid: HTMLElement, handlers: { onStart: () => void; onEnd: (moved: boolean) => void }): () => void {
  let held: HTMLElement | null = null;
  let dragging = false;
  let from = { x: 0, y: 0 };
  let timer = 0;

  const cardAt = (target: EventTarget | null) => {
    let node = target as HTMLElement | null;
    while (node && node.parentElement !== grid) node = node.parentElement;
    return node;
  };
  const start = () => {
    if (!held || dragging) return;
    dragging = true;
    held.classList.add("sortable-ghost");
    handlers.onStart();
  };
  const move = (event: PointerEvent) => {
    if (!held) return;
    const far = Math.hypot(event.clientX - from.x, event.clientY - from.y) > 8;
    if (!dragging) {
      // A finger that moves before the hold is done is scrolling, not dragging.
      if (event.pointerType === "touch") {
        if (far) stop();
        return;
      }
      if (!far) return;
      start();
    }
    const over = cardAt(document.elementFromPoint(event.clientX, event.clientY));
    if (over && over !== held) {
      const after = Boolean(held.compareDocumentPosition(over) & Node.DOCUMENT_POSITION_FOLLOWING);
      grid.insertBefore(held, after ? over.nextSibling : over);
    }
  };
  const stop = () => {
    window.clearTimeout(timer);
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", stop);
    window.removeEventListener("pointercancel", stop);
    if (dragging) {
      held?.classList.remove("sortable-ghost");
      // The click that follows a drag must not open the picture.
      const swallow = (event: Event) => { event.stopPropagation(); event.preventDefault(); };
      grid.addEventListener("click", swallow, { capture: true, once: true });
      window.setTimeout(() => grid.removeEventListener("click", swallow, { capture: true }), 50);
      handlers.onEnd(true);
    }
    held = null;
    dragging = false;
  };
  const down = (event: PointerEvent) => {
    if (event.button !== 0 || (event.target as HTMLElement).closest("button")) return;
    held = cardAt(event.target);
    if (!held) return;
    from = { x: event.clientX, y: event.clientY };
    if (event.pointerType === "touch") timer = window.setTimeout(start, 350);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  };
  const noNativeDrag = (event: Event) => event.preventDefault();
  const noScroll = (event: Event) => { if (dragging) event.preventDefault(); };
  grid.addEventListener("pointerdown", down);
  grid.addEventListener("dragstart", noNativeDrag);
  grid.addEventListener("touchmove", noScroll, { passive: false });
  return () => {
    stop();
    grid.removeEventListener("pointerdown", down);
    grid.removeEventListener("dragstart", noNativeDrag);
    grid.removeEventListener("touchmove", noScroll);
  };
}
