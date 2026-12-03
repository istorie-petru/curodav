// A checklist's "[ ]" and "[x]" drawn as boxes to tap; the text underneath stays plain Markdown, and a tap is undoable.
import { Decoration, EditorView, MatchDecorator, ViewPlugin, WidgetType } from "@codemirror/view";

class Box extends WidgetType {
  constructor(done) {
    super();
    this.done = done;
  }
  eq(other) {
    return other.done === this.done;
  }
  toDOM(view) {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = this.done;
    box.className = "cm-task-box";
    box.setAttribute("aria-label", this.done ? "Done, tap to open again" : "Open, tap to finish");
    // mousedown is held back so the keyboard neither opens nor closes when a box is tapped.
    box.addEventListener("mousedown", (event) => event.preventDefault());
    box.addEventListener("click", (event) => {
      event.preventDefault();
      // The box stands for the list marker and the brackets; the letter to change is the one after "[".
      const from = view.posAtDOM(box);
      const at = from + view.state.doc.sliceString(from, from + 12).indexOf("[");
      view.dispatch({ changes: { from: at + 1, to: at + 2, insert: this.done ? " " : "x" }, userEvent: "input" });
    });
    return box;
  }
  ignoreEvent() {
    return true;
  }
}

const boxes = new MatchDecorator({
  regexp: /^(\s*)((?:[-*+] )?)((?:\d+[.)] )?)(\[[ xX]\])(?= )/gm,
  decorate(add, from, to, match) {
    // A bullet's dash goes under the box; a numbered item keeps its number.
    if (!match[2] && !match[3]) return;
    const start = from + match[1].length;
    const end = start + match[2].length + match[3].length + 3;
    add(match[3] ? end - 3 : start, end, Decoration.replace({ widget: new Box(match[4] !== "[ ]") }));
  },
});

export const taskBoxes = ViewPlugin.fromClass(
  class {
    constructor(view) {
      this.decorations = boxes.createDeco(view);
    }
    update(update) {
      this.decorations = boxes.updateDeco(update, this.decorations);
    }
  },
  { decorations: (v) => v.decorations, provide: (plugin) => EditorView.atomicRanges.of((view) => view.plugin(plugin)?.decorations || Decoration.none) },
);
