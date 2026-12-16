// The slash menu: typing "/" on an empty line (also in a list, a quote, a callout or a table cell) lists the blocks that can
// be added, filtered as you type; after a space within a line it offers what goes inside a line (links, citations, endnotes).
// Arrow keys choose, Enter or Tab adds, Escape closes. The toolbar only edits; adding blocks happens here.
import { Extension } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";

const ITEMS = [
  { label: "Heading 1", hint: "#", words: "title h1", run: (c) => c.setHeading({ level: 1 }) },
  { label: "Heading 2", hint: "##", words: "h2", run: (c) => c.setHeading({ level: 2 }) },
  { label: "Heading 3", hint: "###", words: "h3", run: (c) => c.setHeading({ level: 3 }) },
  { label: "Heading 4", hint: "####", words: "h4", run: (c) => c.setHeading({ level: 4 }) },
  { label: "Heading 5", hint: "#####", words: "h5", run: (c) => c.setHeading({ level: 5 }) },
  { label: "Bulleted list", hint: "-", words: "bullets unordered", run: (c) => c.toggleBulletList() },
  { label: "Numbered list", hint: "1.", words: "ordered", run: (c) => c.toggleOrderedList() },
  { label: "Checklist", hint: "[ ]", words: "tasks todo", run: (c) => c.toggleTaskList() },
  { label: "Quote", hint: ">", words: "blockquote", run: (c) => c.toggleBlockquote() },
  { label: "Callout", hint: "> [!tip]", words: "note tip warning danger important", run: (c) => c.insertContent({ type: "callout", attrs: { type: "note" }, content: [{ type: "calloutTitle" }, { type: "calloutMessage" }] }) },
  { label: "Timeline", hint: "", words: "events dates", run: (c) => c.insertContent({ type: "timeline", content: [{ type: "timelineItem", content: [{ type: "timelineDate" }, { type: "timelineTitle" }, { type: "timelineDescription" }] }] }).timelineFocusFirst() },
  { label: "Table", hint: "", words: "grid rows columns", run: (c) => c.insertTable({ rows: 3, cols: 3, withHeaderRow: true }) },
  { label: "Code block", hint: "```", words: "source", run: (c) => c.toggleCodeBlock() },
  { label: "Divider", hint: "---", words: "line rule separator", run: (c) => c.setHorizontalRule() },
  { label: "Figure", hint: "", words: "image picture photo", event: "nb-add-figure", page: true },
  // A grid of four empty places, two by two, to fill with pictures later (each place takes the picture chosen for it).
  { label: "Picture grid", hint: "", words: "figure gallery images photos placeholders empty", page: true, run: (c) => c.insertContent({ type: "figure", attrs: { data: { images: [0, 1, 2, 3].map(() => ({ src: "", alt: "" })), columns: 2, width: 100, caption: "", credit: "", numbered: false } } }) },
  { label: "Endnote", hint: "", words: "footnote note reference", event: "nb-add-endnote", page: true, inline: true },
  { label: "Link to a note", hint: "[[", words: "wikilink entry mention", insert: "[[", inline: true },
  { label: "Cite a source", hint: "[@", words: "citation reference library endnote", insert: "[@", page: true, inline: true },
];

const key = new PluginKey("slashMenu");

function find(state) {
  const { selection } = state;
  if (!selection.empty) return null;
  const { $from } = selection;
  if ($from.parent.type.name !== "paragraph") return null;
  const before = $from.parent.textBetween(0, $from.parentOffset, undefined, "\ufffc");
  const match = /(^|\s)\/([^\s/]*)$/.exec(before);
  if (!match) return null;
  const at = match.index + match[1].length;
  const after = $from.parent.textBetween($from.parentOffset, $from.parent.content.size, undefined, "\ufffc");
  return { query: match[2].toLowerCase(), from: $from.start() + at, to: $from.pos, inline: at > 0 || after.length > 0 };
}

// Each typed word must start a word of the label or its keywords ("ordered" finds Numbered list, not Bulleted list via "unordered").
// A text field in a window (`data-md-field`) has no figures, endnotes or citations: those belong to a note page.
// Within a line only what goes inside a line is offered: a block chosen there would turn the whole line into it.
const matches = (query, field = false, inline = false) => ITEMS.filter((item) => !(field && item.page) && !(inline && !item.inline)).filter((item) => !query || query.split(/\s+/).every((q) => `${item.label} ${item.words}`.toLowerCase().split(/\s+/).some((w) => w.startsWith(q))));

export const SlashMenu = Extension.create({
  name: "slashMenu",
  addProseMirrorPlugins() {
    const editor = this.editor;
    const field = () => !!(editor.options.element && editor.options.element.closest && editor.options.element.closest("[data-md-field]"));
    let menu = null;

    let unlist = null;
    const close = () => {
      if (unlist) { const fn = unlist; unlist = null; fn(); }
      if (menu) menu.remove();
      menu = null;
      shown = null;
    };
    // The menu hangs under the slash itself (not under the caret, so it stays put while the word is typed) and follows the page when it scrolls.
    let shown = null;
    const place = (view, spot) => {
      if (!menu) return;
      shown = { view, spot };
      try {
        const at = view.coordsAtPos(spot.from);
        // Below the slash, or above it when there is more room: the app's one positioner (static/ui/menu.js, rule F15).
        if (window.CCUI && window.CCUI.place) window.CCUI.place(menu, { rect: at, gap: 6 });
        else {
          menu.style.left = `${Math.max(8, Math.min(at.left, window.innerWidth - 248))}px`;
          const below = at.bottom + 6;
          const flip = below + menu.offsetHeight > window.innerHeight;
          menu.style.top = `${flip ? Math.max(8, at.top - menu.offsetHeight - 6) : below}px`;
        }
      } catch (err) {
        /* no layout (tests) */
      }
    };
    const follow = () => shown && place(shown.view, shown.spot);
    window.addEventListener("scroll", follow, true);
    window.addEventListener("resize", follow);

    const choose = (item, spot) => {
      const chain = editor.chain().focus().deleteRange({ from: spot.from, to: spot.to });
      if (item.insert) {
        chain.run();
        document.execCommand("insertText", false, item.insert);
        return;
      }
      if (item.event) {
        chain.run();
        editor.view.dom.dispatchEvent(new CustomEvent(item.event));
        return;
      }
      item.run(chain).run();
    };

    return [
      new Plugin({
        key,
        state: {
          init: () => ({ spot: null, index: 0, dismissed: null }),
          apply(tr, prev, _old, state) {
            const spot = find(state);
            const meta = tr.getMeta(key);
            let { index, dismissed } = prev;
            if (!spot) return { spot: null, index: 0, dismissed: null };
            if (!prev.spot || prev.spot.query !== spot.query) index = 0;
            if (meta && meta.dismiss) dismissed = spot.from;
            if (meta && meta.move) {
              const count = matches(spot.query, field(), spot.inline).length;
              index = count ? (index + meta.move + count) % count : 0;
            }
            return { spot, index, dismissed };
          },
        },
        props: {
          handleDOMEvents: {
            blur: () => { close(); return false; },
          },
          handleKeyDown(view, event) {
            const data = key.getState(view.state);
            if (!data.spot || data.dismissed === data.spot.from) return false;
            const list = matches(data.spot.query, field(), data.spot.inline);
            if (!list.length) return false;
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              view.dispatch(view.state.tr.setMeta(key, { move: event.key === "ArrowDown" ? 1 : -1 }));
              return true;
            }
            if (event.key === "Enter" || event.key === "Tab") {
              choose(list[data.index], data.spot);
              return true;
            }
            if (event.key === "Escape") {
              view.dispatch(view.state.tr.setMeta(key, { dismiss: true }));
              return true;
            }
            return false;
          },
        },
        view() {
          return {
            update(view) {
              const data = key.getState(view.state);
              const list = data.spot ? matches(data.spot.query, field(), data.spot.inline) : [];
              // Only the editor being written in shows it: a hidden live view that follows the Markdown text must not.
              if (!data.spot || data.dismissed === data.spot.from || !list.length || !view.hasFocus()) {
                close();
                return;
              }
              if (!menu) {
                menu = document.createElement("div");
                menu.className = "nbslash";
                menu.setAttribute("role", "listbox");
                menu.setAttribute("aria-label", "Add a block");
                document.body.appendChild(menu);
                // One floating element at a time across the app (rule F15).
                if (window.CCUI && window.CCUI.floating) unlist = window.CCUI.floating.open(close, { panel: menu });
              }
              menu.replaceChildren();
              list.forEach((item, i) => {
                const row = document.createElement("div");
                row.className = "nbslash-item" + (i === data.index ? " is-active" : "");
                row.setAttribute("role", "option");
                row.setAttribute("aria-selected", i === data.index ? "true" : "false");
                const name = document.createElement("span");
                name.textContent = item.label;
                const hint = document.createElement("span");
                hint.className = "nbslash-hint";
                hint.textContent = item.hint;
                row.append(name, hint);
                row.addEventListener("mousedown", (event) => {
                  event.preventDefault();
                  choose(item, data.spot);
                });
                menu.appendChild(row);
              });
              place(view, data.spot);
              const active = menu.querySelector(".is-active");
              if (active && active.scrollIntoView) active.scrollIntoView({ block: "nearest" });
            },
            destroy: close,
          };
        },
      }),
    ];
  },
});
