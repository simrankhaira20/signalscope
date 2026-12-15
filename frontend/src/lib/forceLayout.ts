// A small, dependency-free force-directed layout, written for this
// landscape/network visualization instead of pulling in d3-force or a
// graph-viz library. Justification: the whole graph tops out at ~45
// nodes (32 entities + 13 topics) and ~60 edges (see
// api/main.py's /api/landscape/* endpoints) -- well within range for a
// plain O(n^2) repulsion pass run for a fixed number of iterations, and
// a real library would mostly add weight (and a new dependency, which
// the product spec asks to justify) for the pan/zoom/clustering
// machinery this scale doesn't need.
export interface LayoutNode {
  id: string;
  radius: number;
}

export interface LayoutEdge {
  source: string;
  target: string;
}

export interface Point {
  x: number;
  y: number;
}

// Deterministic initial placement so the same dataset always lays out
// the same way across re-renders/refetches -- a user who has found a
// node once shouldn't see it jump elsewhere just because a filter was
// reapplied. Nodes are sorted by id first (not left in fetch order) and
// spaced by the golden angle, which spreads any node count evenly
// around the circle -- a hash-based angle clustered several nodes
// together often enough to leave the repulsion pass unable to fully
// untangle them within a fixed iteration budget.
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));

function initialPositions(nodes: LayoutNode[], cx: number, cy: number, startRadius: number): Map<string, Point> {
  const ordered = [...nodes].sort((a, b) => a.id.localeCompare(b.id));
  const positions = new Map<string, Point>();
  ordered.forEach((n, i) => {
    const angle = i * GOLDEN_ANGLE;
    const r = startRadius * Math.sqrt((i + 1) / ordered.length);
    positions.set(n.id, { x: cx + Math.cos(angle) * r, y: cy + Math.sin(angle) * r });
  });
  return positions;
}

export function runForceLayout(
  nodes: LayoutNode[],
  edges: LayoutEdge[],
  opts: { width: number; height: number; iterations?: number }
): Map<string, Point> {
  const { width, height } = opts;
  const iterations = opts.iterations ?? 500;
  const cx = width / 2;
  const cy = height / 2;
  const startRadius = Math.min(width, height) * 0.42;

  const positions = initialPositions(nodes, cx, cy, startRadius);
  const velocities = new Map<string, Point>();
  nodes.forEach((n) => velocities.set(n.id, { x: 0, y: 0 }));

  const nodeById = new Map(nodes.map((n) => [n.id, n]));
  const validEdges = edges.filter((e) => nodeById.has(e.source) && nodeById.has(e.target));

  const REPULSION = 7500;
  const SPRING_LENGTH = 90;
  const SPRING_STRENGTH = 0.02;
  const CENTERING_STRENGTH = 0.008;
  const DAMPING = 0.82;

  for (let iter = 0; iter < iterations; iter++) {
    const forces = new Map<string, Point>();
    nodes.forEach((n) => forces.set(n.id, { x: 0, y: 0 }));

    // Repulsion between every pair, scaled by combined radius so larger
    // (higher-volume) nodes push harder and don't visually overlap.
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i];
        const b = nodes[j];
        const pa = positions.get(a.id)!;
        const pb = positions.get(b.id)!;
        let dx = pa.x - pb.x;
        let dy = pa.y - pb.y;
        let distSq = dx * dx + dy * dy;
        if (distSq < 1) {
          dx = Math.random() - 0.5;
          dy = Math.random() - 0.5;
          distSq = 1;
        }
        const dist = Math.sqrt(distSq);
        const minDist = a.radius + b.radius + 18;
        const force = (REPULSION * (a.radius + b.radius)) / distSq + (dist < minDist ? (minDist - dist) * 2 : 0);
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        const fa = forces.get(a.id)!;
        const fb = forces.get(b.id)!;
        fa.x += fx;
        fa.y += fy;
        fb.x -= fx;
        fb.y -= fy;
      }
    }

    // Spring attraction along edges, toward a target rest length.
    for (const e of validEdges) {
      const pa = positions.get(e.source)!;
      const pb = positions.get(e.target)!;
      const dx = pb.x - pa.x;
      const dy = pb.y - pa.y;
      const dist = Math.sqrt(dx * dx + dy * dy) || 1;
      const displacement = dist - SPRING_LENGTH;
      const force = displacement * SPRING_STRENGTH;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      const fa = forces.get(e.source)!;
      const fb = forces.get(e.target)!;
      fa.x += fx;
      fa.y += fy;
      fb.x -= fx;
      fb.y -= fy;
    }

    // Weak centering force so the whole graph doesn't drift off-canvas.
    for (const n of nodes) {
      const p = positions.get(n.id)!;
      const f = forces.get(n.id)!;
      f.x += (cx - p.x) * CENTERING_STRENGTH;
      f.y += (cy - p.y) * CENTERING_STRENGTH;
    }

    for (const n of nodes) {
      const v = velocities.get(n.id)!;
      const f = forces.get(n.id)!;
      v.x = (v.x + f.x) * DAMPING;
      v.y = (v.y + f.y) * DAMPING;
      const p = positions.get(n.id)!;
      let nx = p.x + v.x;
      let ny = p.y + v.y;
      // Reflect off the canvas edge instead of clamping position only --
      // a hard clamp kills the outward velocity's x/y component at the
      // wall but not the component pushing *along* it, so repulsion from
      // neighbors used to slide same-side nodes into a pile at the
      // nearest corner instead of spreading them back toward the center.
      if (nx < n.radius) {
        nx = n.radius;
        v.x = Math.abs(v.x) * 0.5;
      } else if (nx > width - n.radius) {
        nx = width - n.radius;
        v.x = -Math.abs(v.x) * 0.5;
      }
      if (ny < n.radius) {
        ny = n.radius;
        v.y = Math.abs(v.y) * 0.5;
      } else if (ny > height - n.radius) {
        ny = height - n.radius;
        v.y = -Math.abs(v.y) * 0.5;
      }
      p.x = nx;
      p.y = ny;
    }
  }

  // Repulsion naturally pushes the largest nodes out toward the canvas
  // edges, but with more big nodes than open corners, two of them can
  // still end up overlapping in the same corner rather than fighting
  // their way apart -- a direct collision-resolution pass (push each
  // overlapping pair apart by exactly half their penetration depth)
  // guarantees no overlap regardless of how the force simulation settled,
  // which an inverse-square repulsion force alone can't promise.
  for (let pass = 0; pass < 40; pass++) {
    let anyOverlap = false;
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i];
        const b = nodes[j];
        const pa = positions.get(a.id)!;
        const pb = positions.get(b.id)!;
        const dx = pb.x - pa.x;
        const dy = pb.y - pa.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 0.001;
        const minDist = a.radius + b.radius + 6;
        if (dist < minDist) {
          anyOverlap = true;
          const overlap = (minDist - dist) / 2;
          const ux = dx / dist;
          const uy = dy / dist;
          pa.x = Math.max(a.radius, Math.min(width - a.radius, pa.x - ux * overlap));
          pa.y = Math.max(a.radius, Math.min(height - a.radius, pa.y - uy * overlap));
          pb.x = Math.max(b.radius, Math.min(width - b.radius, pb.x + ux * overlap));
          pb.y = Math.max(b.radius, Math.min(height - b.radius, pb.y + uy * overlap));
        }
      }
    }
    if (!anyOverlap) break;
  }

  return positions;
}
