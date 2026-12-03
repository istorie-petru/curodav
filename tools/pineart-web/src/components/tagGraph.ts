/**
 * Tag graph — architecture §4.
 *
 * A running force simulation (force.ts), not a one-shot layout: repulsion between
 * nodes, spring links whose rest length scales with co-occurrence weight,
 * centre gravity, and collision. Dragging pins a node for the duration of the
 * drag and releases it back into the simulation on drop, so it visibly springs
 * back to equilibrium instead of staying where it was dropped.
 *
 * Clicking a node opens the inline editor; it does *not* navigate away. That
 * split is deliberate — a click that also jumped to the filtered collection
 * meant you could not glance at a tag's metadata without losing your place in
 * the graph.
 */

import { simulation as makeSimulation, type SimEdge, type SimNode } from "./force";

import { icon } from "../icons";
import type { GraphEdge, GraphNode, TagCategory } from "../types";
import { el, tagColor } from "../ui";

/**
 * Tag nodes and category nodes are drawn in the same simulation, but they come
 * from independent id sequences on the backend — tag 3 and category 3 both
 * exist. `graphId` (not the raw numeric `id`) is what d3-force and the DOM
 * selections key off of, so the two spaces can never collide; `id` stays
 * around only so a click can be mapped back to the real tag or category.
 */
interface Node extends SimNode, Omit<GraphNode, "id"> {
  kind: "tag" | "category";
  graphId: string;
  id: number;
  radius: number;
  /** Present only on category nodes — the full record, for the click handler. */
  categoryRecord?: TagCategory;
}
interface Edge extends SimEdge<Node> {
  weight: number;
  /** Co-occurrence edges come from the backend; category edges are synthesized
   * client-side from each tag's `category` field — see `renderTagGraph`. */
  kind: "cooccurrence" | "category";
}

export interface TagGraphOptions {
  /** Overlay one extra node per category, sized by its tags' combined usage
   * and linked only to the tags actually filed under it. */
  showCategories?: boolean;
  /** Called instead of `onSelect` when a category node is clicked. */
  onSelectCategory?: (category: TagCategory) => void;
}

/**
 * The physics knobs exposed in Settings → Tags. Defaults here match
 * `settings_store.DEFAULTS` on the backend — used whenever the caller has no
 * saved preference yet (a fresh install, or while settings are still loading).
 */
export interface TagGraphForces {
  /** Repulsion between nodes; more negative spreads the graph out further. */
  chargeStrength: number;
  /** Base spring length before the per-edge weight discount. */
  linkDistance: number;
  /** How rigidly an edge holds its target distance; low values feel loose. */
  linkStrength: number;
  /** Pull toward the canvas center (via forceX/forceY on each node); higher
   * keeps the graph gathered. Unlike `forceCenter`, this behaves sensibly
   * across its whole range rather than only near 1. */
  centerStrength: number;
}

export const DEFAULT_GRAPH_FORCES: TagGraphForces = {
  chargeStrength: -420,
  linkDistance: 110,
  linkStrength: 0.2,
  // Matches settings_store.DEFAULTS. A tag with no edges at all is held only
  // by this force and pushed only by charge, so it needs to be strong enough
  // on its own — a lower value here let isolated tags drift toward the edge
  // of the canvas with nothing pulling them back.
  centerStrength: 0.1,
};

export interface TagGraphHandle {
  /** Live-update a node after an inline edit, without restarting the layout. */
  updateNode: (
    id: number,
    changes: { name?: string; color?: string | null; category?: GraphNode["category"] },
  ) => void;
  /**
   * Re-tune the running simulation in place — nodes keep their current
   * position, only the forces acting on them change. Used for the settings
   * sliders, where rebuilding the whole graph on every drag tick would be
   * both wasteful and visually jarring (positions and zoom would jump).
   */
  updateForces: (forces: TagGraphForces) => void;
  destroy: () => void;
}

export function renderTagGraph(
  container: HTMLElement,
  data: { nodes: GraphNode[]; edges: GraphEdge[] },
  onSelect: (node: GraphNode) => void,
  forces: TagGraphForces = DEFAULT_GRAPH_FORCES,
  options: TagGraphOptions = {},
): TagGraphHandle {
  container.replaceChildren();
  const width = container.clientWidth || 700;
  const height = container.clientHeight || 460;

  // A category's own usage isn't tracked anywhere — it's derived here as the
  // combined usage of the tags actually filed under it, so a category
  // covering several popular tags reads as bigger than any one of them, the
  // same "size reflects weight" idea the tag nodes already use.
  const categoryGroups = new Map<number, { category: TagCategory; usage: number; tagIds: number[] }>();
  if (options.showCategories) {
    for (const tagNode of data.nodes) {
      if (!tagNode.category) continue;
      const group = categoryGroups.get(tagNode.category.id) ?? {
        category: tagNode.category,
        usage: 0,
        tagIds: [],
      };
      group.usage += tagNode.usage_count;
      group.tagIds.push(tagNode.id);
      categoryGroups.set(tagNode.category.id, group);
    }
  }

  // Node size scales with usage, with a floor so a brand-new tag is still
  // clickable and a ceiling so one dominant tag doesn't swallow the canvas.
  // Category totals share the same scale as tag usage so the two stay
  // visually comparable rather than living on separate axes.
  const maxUsage = Math.max(
    1,
    ...data.nodes.map((n) => n.usage_count),
    ...[...categoryGroups.values()].map((g) => g.usage),
  );
  const nodes: Node[] = data.nodes.map((node) => ({
    ...node,
    kind: "tag",
    graphId: `t${node.id}`,
    radius: 12 + 18 * Math.sqrt(node.usage_count / maxUsage),
  }));
  const edges: Edge[] = data.edges.map((edge) => ({
    source: `t${edge.source}`,
    target: `t${edge.target}`,
    weight: edge.weight,
    kind: "cooccurrence",
  }));

  // Category nodes and their membership edges. Only ever linked to the tags
  // actually filed under that category — never to other categories, and
  // never following co-occurrence, so a category's neighbourhood in the
  // graph is exactly "its own tags", nothing inferred.
  for (const group of categoryGroups.values()) {
    nodes.push({
      kind: "category",
      graphId: `c${group.category.id}`,
      id: group.category.id,
      name: group.category.name,
      color: group.category.color,
      usage_count: group.usage,
      link_url: null,
      nsfw: false,
      icon: group.category.icon ?? null,
      categoryRecord: group.category,
      radius: 12 + 18 * Math.sqrt(group.usage / maxUsage),
    });
    for (const tagId of group.tagIds) {
      edges.push({ source: `c${group.category.id}`, target: `t${tagId}`, weight: 1, kind: "category" });
    }
  }

  const NS = "http://www.w3.org/2000/svg";
  const make = <K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number> = {}) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    return node;
  };
  const svg = make("svg", { width: "100%", height: "100%", viewBox: `0 0 ${width} ${height}` });
  const root = make("g");
  svg.append(root);
  container.append(svg);

  // Pan and zoom of the whole drawing.
  const view = { x: 0, y: 0, k: 1 };
  const applyView = () => root.setAttribute("transform", `translate(${view.x},${view.y}) scale(${view.k})`);
  // A point of the screen in the drawing's own coordinates, before and after pan and zoom.
  const screen = (event: { clientX: number; clientY: number }) => {
    const matrix = svg.getScreenCTM();
    if (!matrix) return { x: event.clientX, y: event.clientY };
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    return { x: point.x, y: point.y };
  };
  svg.addEventListener("wheel", (event) => {
    event.preventDefault();
    const at = screen(event);
    const k = Math.min(3, Math.max(0.4, view.k * Math.exp(-event.deltaY / 500)));
    view.x = at.x - ((at.x - view.x) * k) / view.k;
    view.y = at.y - ((at.y - view.y) * k) / view.k;
    view.k = k;
    applyView();
  }, { passive: false });
  svg.addEventListener("pointerdown", (event) => {
    if (event.target !== svg) return;
    const from = screen(event);
    const start = { x: view.x, y: view.y };
    svg.setPointerCapture(event.pointerId);
    const move = (next: PointerEvent) => {
      const at = screen(next);
      view.x = start.x + at.x - from.x;
      view.y = start.y + at.y - from.y;
      applyView();
    };
    svg.addEventListener("pointermove", move);
    svg.addEventListener("lostpointercapture", () => svg.removeEventListener("pointermove", move), { once: true });
  });

  const recenterBtn = el(
    "button",
    { type: "button", class: "icon-btn graph-recenter-btn", title: "Recenter", "aria-label": "Recenter graph" },
    icon("focus", true),
  );
  recenterBtn.addEventListener("click", () => {
    Object.assign(view, { x: 0, y: 0, k: 1 });
    applyView();
  });
  container.append(recenterBtn);

  const linkLayer = make("g");
  const nodeLayer = make("g");
  root.append(linkLayer, nodeLayer);

  const byId = new Map(nodes.map((n) => [n.graphId, n]));
  const joined = edges.filter((e) => byId.has(e.source as string) && byId.has(e.target as string));
  for (const edge of joined) {
    edge.source = byId.get(edge.source as string)!;
    edge.target = byId.get(edge.target as string)!;
  }
  const lines = joined.map((edge) => {
    const source = edge.source as Node;
    const line = make("line", { stroke: edge.kind === "category" ? source.color ?? "#999" : "#999", "stroke-width": 1.5 });
    line.style.strokeOpacity = edge.kind === "category" ? "0.35" : "0.45";
    if (edge.kind === "category") line.setAttribute("stroke-dasharray", "4,3");
    linkLayer.append(line);
    return line;
  });

  const sim = makeSimulation<Node>(nodes, joined, width, height, forces, () => {
    joined.forEach((edge, i) => {
      const a = edge.source as Node;
      const b = edge.target as Node;
      lines[i].setAttribute("x1", String(a.x));
      lines[i].setAttribute("y1", String(a.y));
      lines[i].setAttribute("x2", String(b.x));
      lines[i].setAttribute("y2", String(b.y));
    });
    nodes.forEach((n, i) => groups[i].setAttribute("transform", `translate(${n.x},${n.y})`));
  });

  const groups = nodes.map((d) => {
    const group = make("g", { class: d.kind === "category" ? "graph-node graph-node--category" : "graph-node" });
    group.style.cursor = "pointer";
    const circle = make("circle", { r: d.radius });
    circle.style.fill = tagColor(d);
    if (d.kind === "category") {
      circle.style.stroke = "var(--color-surface)";
      circle.style.strokeWidth = "3";
    }
    const label = make("text", { dy: d.radius + 13, "text-anchor": "middle" });
    label.textContent = d.name;
    group.append(circle, label);
    nodeLayer.append(group);

    let wasDragged = false;
    group.addEventListener("pointerdown", (event) => {
      wasDragged = false;
      const from = screen(event);
      const start = { x: d.x!, y: d.y! };
      group.setPointerCapture(event.pointerId);
      d.fixed = { x: d.x, y: d.y };
      const move = (next: PointerEvent) => {
        const at = screen(next);
        if (Math.hypot(at.x - from.x, at.y - from.y) > 3) wasDragged = true;
        d.fixed = { x: start.x + (at.x - from.x) / view.k, y: start.y + (at.y - from.y) / view.k };
        sim.heat(0.3);
      };
      group.addEventListener("pointermove", move);
      group.addEventListener("lostpointercapture", () => {
        group.removeEventListener("pointermove", move);
        d.fixed = undefined;
        if (wasDragged) return;
        if (d.kind === "category") {
          if (d.categoryRecord) options.onSelectCategory?.(d.categoryRecord);
        } else onSelect(d);
      }, { once: true });
    });
    group.addEventListener("pointerenter", () => {
      const near = new Set<Node>([d]);
      for (const edge of joined) {
        if (edge.source === d) near.add(edge.target as Node);
        if (edge.target === d) near.add(edge.source as Node);
      }
      nodes.forEach((n, i) => { groups[i].style.opacity = near.has(n) ? "1" : "0.15"; });
      joined.forEach((edge, i) => { lines[i].style.opacity = edge.source === d || edge.target === d ? "1" : "0.1"; });
    });
    group.addEventListener("pointerleave", () => {
      groups.forEach((g) => { g.style.opacity = "1"; });
      lines.forEach((l) => { l.style.opacity = "1"; });
    });
    return group;
  });
  sim.start();

  return {
    updateNode(id, changes) {
      const index = nodes.findIndex((n) => n.kind === "tag" && n.id === id);
      if (index < 0) return;
      const target = nodes[index];
      if (changes.name !== undefined) target.name = changes.name;
      if (changes.color !== undefined) target.color = changes.color;
      if (changes.category !== undefined) target.category = changes.category;
      groups[index].querySelector("text")!.textContent = target.name;
      groups[index].querySelector("circle")!.style.fill = tagColor(target);
    },
    updateForces(next) {
      sim.forces(next);
    },
    destroy() {
      sim.stop();
      container.replaceChildren();
    },
  };
}
