/** A small force layout for the tag graph: nodes push each other apart, edges are springs, everything is drawn gently to
 * the middle and circles do not overlap. It cools as it settles and wakes when a node is dragged. */

export interface SimNode {
  x?: number;
  y?: number;
  vx?: number;
  vy?: number;
  radius: number;
  fixed?: { x?: number; y?: number };
}
export interface SimEdge<N> {
  source: N | string;
  target: N | string;
  weight: number;
}
export interface Forces {
  chargeStrength: number;
  linkDistance: number;
  linkStrength: number;
  centerStrength: number;
}

export function simulation<N extends SimNode>(nodes: N[], edges: SimEdge<N>[], width: number, height: number, initial: Forces, tick: () => void) {
  let forces = initial;
  let alpha = 1;
  let frame = 0;

  // Start on a spiral, so nothing begins on top of anything else.
  nodes.forEach((n, i) => {
    const angle = i * 2.4;
    const reach = 12 * Math.sqrt(i + 1);
    n.x = width / 2 + reach * Math.cos(angle);
    n.y = height / 2 + reach * Math.sin(angle);
    n.vx = 0;
    n.vy = 0;
  });

  const step = () => {
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        let dx = b.x! - a.x!;
        let dy = b.y! - a.y!;
        if (!dx && !dy) { dx = 0.5 - Math.random(); dy = 0.5 - Math.random(); }
        const d2 = dx * dx + dy * dy;
        const push = (forces.chargeStrength * alpha) / Math.max(d2, 100);
        a.vx! += dx * push;
        a.vy! += dy * push;
        b.vx! -= dx * push;
        b.vy! -= dy * push;
        const room = a.radius + b.radius + 40;
        const d = Math.sqrt(d2);
        if (d < room) {
          const apart = ((room - d) / Math.max(d, 1)) * 0.2;
          a.vx! -= dx * apart;
          a.vy! -= dy * apart;
          b.vx! += dx * apart;
          b.vy! += dy * apart;
        }
      }
    }
    for (const edge of edges) {
      const a = edge.source as N;
      const b = edge.target as N;
      const dx = b.x! - a.x!;
      const dy = b.y! - a.y!;
      const d = Math.max(1, Math.hypot(dx, dy));
      const rest = Math.max(50, forces.linkDistance - edge.weight * 6);
      const pull = ((d - rest) / d) * forces.linkStrength * alpha * 0.5;
      a.vx! += dx * pull;
      a.vy! += dy * pull;
      b.vx! -= dx * pull;
      b.vy! -= dy * pull;
    }
    for (const n of nodes) {
      n.vx! += (width / 2 - n.x!) * forces.centerStrength * alpha;
      n.vy! += (height / 2 - n.y!) * forces.centerStrength * alpha;
      n.vx! *= 0.68;
      n.vy! *= 0.68;
      if (n.fixed) { n.x = n.fixed.x; n.y = n.fixed.y; n.vx = 0; n.vy = 0; }
      else { n.x! += n.vx!; n.y! += n.vy!; }
    }
  };

  const run = () => {
    step();
    tick();
    alpha *= 0.99;
    frame = alpha > 0.005 ? window.requestAnimationFrame(run) : 0;
  };
  const heat = (value: number) => {
    alpha = Math.max(alpha, value);
    if (!frame) frame = window.requestAnimationFrame(run);
  };
  return {
    start() {
      tick();
      heat(1);
    },
    heat,
    forces(next: Forces) {
      forces = next;
      heat(0.3);
    },
    stop() {
      window.cancelAnimationFrame(frame);
      frame = 0;
    },
  };
}
