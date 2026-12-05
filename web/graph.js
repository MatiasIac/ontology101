const icons = {
  database:
    '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.65 3.58 3 8 3s8-1.35 8-3V5M4 12c0 1.65 3.58 3 8 3s8-1.35 8-3"/>',
  refresh:
    '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.5 8a7.5 7.5 0 0 1 12.9-2L20 9M4 15l1.6 3A7.5 7.5 0 0 0 18.5 16"/>',
  network:
    '<circle cx="6" cy="6" r="2.8"/><circle cx="18" cy="9" r="2.8"/><circle cx="10" cy="19" r="2.8"/><path d="m8.7 6.8 6.6 1.5m1.2 3.2-4.7 5.3M6.8 8.7l2.2 7.6"/>',
  work: '<path d="M3 5.5c3-.9 6-.4 9 1.4 3-1.8 6-2.3 9-1.4v13c-3-.9-6-.4-9 1.4-3-1.8-6-2.3-9-1.4zM12 7v12.5"/>',
  author:
    '<circle cx="12" cy="8" r="3.3"/><path d="M5 20v-1.4a7 7 0 0 1 14 0V20z"/>',
  edition: '<path d="m3 9 9-5 9 5-9 5zM3 13l9 5 9-5M3 17l9 5 9-5"/>',
  copy: '<rect x="8" y="4" width="12" height="14" rx="1.5"/><path d="M5 8H4v12a1 1 0 0 0 1 1h11v-1"/>',
  branch: '<path d="m3 9 9-5 9 5zM4 20h16M6 11v6m4-6v6m4-6v6m4-6v6"/>',
  genre:
    '<path d="M3 5v7l8.3 8.3a1.5 1.5 0 0 0 2.1 0l6.9-6.9a1.5 1.5 0 0 0 0-2.1L12 3H5a2 2 0 0 0-2 2Z"/><circle cx="7.5" cy="7.5" r="1"/>',
  terminal:
    '<rect x="2.5" y="4" width="19" height="16" rx="2"/><path d="m6 9 3 3-3 3m6.5.5h4"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  fit: '<path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4"/>',
  sliders:
    '<path d="M3 7h7m5 0h6M3 17h2m5 0h11"/><circle cx="12.5" cy="7" r="2.5"/><circle cx="7.5" cy="17" r="2.5"/>',
  pencil: '<path d="m4 16 12-12 4 4L8 20l-5 1zm9-9 4 4"/>',
  "chevron-down": '<path d="m6 9 6 6 6-6"/>',
  pointer: '<path d="m5 3 12 10-6 .6L8 19z"/>',
  play: '<path d="m7 4 12 8-12 8z" fill="currentColor" stroke="none"/>',
  route:
    '<circle cx="5" cy="6" r="2"/><circle cx="19" cy="18" r="2"/><path d="M8 6h6a3 3 0 1 1 0 6h-4a3 3 0 1 0 0 6h6"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  record:
    '<rect x="4" y="4" width="16" height="16" rx="4"/><circle cx="12" cy="12" r="2"/>',
};
export function icon(name) {
  return (
    '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">' +
    (icons[name] || icons.network) +
    "</svg>"
  );
}
export function escapeText(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
}
const palette = {
  work: "#a6c3fc",
  author: "#ffae98",
  edition: "#c4b6f3",
  copy: "#a9d7ec",
  branch: "#f5ce87",
  genre: "#e3b5db",
};
export function color(id) {
  return Object.hasOwn(palette, id) ? palette[id] : "#cbd5e9";
}
export function classIcon(id) {
  return Object.hasOwn(palette, id) ? id : "record";
}

// Use a readable fixed layout for the seeded schema. New classes are arranged in rows below it.
function schemaPositions(items, narrow) {
  const base = narrow
    ? {
        work: [148, 164],
        author: [62, 61],
        genre: [60, 273],
        edition: [245, 64],
        copy: [310, 227],
        branch: [216, 344],
      }
    : {
        work: [305, 192],
        author: [133, 68],
        genre: [100, 287],
        edition: [472, 80],
        copy: [636, 235],
        branch: [450, 340],
      };
  const columns = narrow ? 3 : 4,
    width = narrow ? 380 : 760,
    height = narrow ? 420 : 420;
  let extra = 0;
  const nodes = items.map((item) => {
    let xy = base[item.id];
    if (!Array.isArray(xy)) {
      xy = [
        ((1 + (extra % columns)) * width) / (columns + 1),
        height + 75 + Math.floor(extra / columns) * 120,
      ];
      extra++;
    }
    return { item, x: xy[0], y: xy[1], type: item.id };
  });
  return { nodes, width, height: height + Math.ceil(extra / columns) * 120 };
}

function instancePositions(focus, graph, narrow) {
  const edges = graph.facts.filter(
    (edge) => edge.source === focus || edge.target === focus,
  );
  const ids = [
    ...new Set(
      edges.flatMap((e) => [e.source, e.target]).filter((id) => id !== focus),
    ),
  ];
  const width = narrow ? 380 : 760,
    columns = narrow ? 2 : 3,
    rows = Math.ceil(ids.length / columns);
  const height = Math.max(400, 195 + rows * 106),
    nodeMap = new Map(graph.entities.map((e) => [e.id, e]));
  const coords = [
    { id: focus, x: width / 2, y: 84 },
    ...ids.map((id, i) => ({
      id,
      x:
        (width * ((i % columns) + 1)) /
        (Math.min(columns, ids.length - Math.floor(i / columns) * columns) + 1),
      y: 225 + Math.floor(i / columns) * 108,
    })),
  ];
  return {
    width,
    height,
    nodes: coords
      .filter((p) => nodeMap.has(p.id))
      .map((p) => ({
        ...p,
        item: nodeMap.get(p.id),
        type: nodeMap.get(p.id).classId,
      })),
    edges,
  };
}
const round = (x) => Number(x.toFixed(2));
function splitLabel(text, limit) {
  const result = [];
  for (const word of String(text).split(/\s+/)) {
    if (result.length && result.at(-1).length + word.length < limit)
      result[result.length - 1] += " " + word;
    else result.push(word);
  }
  if (result.length > 2) {
    result.length = 2;
    result[1] = result[1].slice(0, limit - 1) + "…";
  }
  return result.map((part) =>
    part.length > limit ? part.slice(0, limit - 1) + "…" : part,
  );
}
export class GraphCanvas {
  constructor(svg, onSelect) {
    this.svg = svg;
    this.onSelect = onSelect;
    this.scale = 1;
    this.tx = 0;
    this.ty = 0;
    this.observer = new ResizeObserver(() => this.draw());
    this.observer.observe(svg);
    const activate = (event) => {
      const item = event.target.closest("[data-graph-id]");
      if (!item) return;
      const kind = item.dataset.graphKind,
        id = item.dataset.graphId;
      this.onSelect(kind, id);
      if (event.type === "keydown")
        this.svg
          .querySelector(
            '[data-graph-id="' +
              CSS.escape(id) +
              '"][data-graph-kind="' +
              kind +
              '"]',
          )
          ?.focus();
    };
    svg.addEventListener("click", activate);
    svg.addEventListener("keydown", (e) => {
      if (["Enter", " "].includes(e.key)) {
        e.preventDefault();
        activate(e);
      }
    });
    svg.addEventListener("pointerdown", (e) => {
      if (e.target.closest("[role=button]") || e.button !== 0) return;
      this.drag = { x: e.clientX, y: e.clientY, tx: this.tx, ty: this.ty };
      svg.setPointerCapture(e.pointerId);
    });
    svg.addEventListener("pointermove", (e) => {
      if (!this.drag || !this.extent) return;
      const factor =
        Math.max(
          this.extent.width / svg.clientWidth,
          this.extent.height / svg.clientHeight,
        ) / this.scale;
      this.tx = this.drag.tx - (e.clientX - this.drag.x) * factor;
      this.ty = this.drag.ty - (e.clientY - this.drag.y) * factor;
      this.viewport();
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"])
      svg.addEventListener(type, () => {
        this.drag = null;
      });
  }
  set(data, mode, selected, focus) {
    this.data = data;
    this.mode = mode;
    this.selected = selected;
    this.focus = focus;
    this.draw();
  }
  zoom(factor) {
    this.scale = Math.min(3, Math.max(0.5, this.scale * factor));
    this.viewport();
  }
  fit() {
    this.scale = 1;
    this.tx = 0;
    this.ty = 0;
    this.viewport();
  }
  viewport() {
    if (!this.extent) return;
    const { width, height } = this.extent,
      w = width / this.scale,
      h = height / this.scale;
    this.svg.setAttribute(
      "viewBox",
      [(width - w) / 2 + this.tx, (height - h) / 2 + this.ty, w, h]
        .map(round)
        .join(" "),
    );
    document.getElementById("zoom-level").textContent =
      Math.round(this.scale * 100) + "%";
  }
  draw() {
    if (!this.data || !this.svg.clientWidth) return;
    const data = this.data,
      schema = this.mode === "definitions",
      narrow = this.svg.clientWidth < 480;
    const layout = schema
      ? schemaPositions(data.classes, narrow)
      : instancePositions(this.focus, data, narrow);
    this.extent = layout;
    const edges = schema ? data.properties : layout.edges,
      positions = new Map(layout.nodes.map((n) => [n.item.id, n]));
    const radius = narrow ? 22 : 28,
      nodeKind = schema ? "classes" : "entities",
      edgeKind = schema ? "properties" : "facts";
    const defs =
      '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="m1 1 8 4-8 4" fill="none" stroke="#a4b5d6" stroke-width="1.6"/></marker></defs>';
    const pairs = new Map();
    const strokes = edges
      .map((edge) => {
        const a = positions.get(edge.source),
          b = positions.get(edge.target);
        if (!a || !b) return "";
        const key = JSON.stringify([a.item.id, b.item.id].sort());
        const sibling = pairs.get(key) || 0;
        pairs.set(key, sibling + 1);
        const dx = b.x - a.x,
          dy = b.y - a.y,
          d = Math.hypot(dx, dy) || 1,
          ux = dx / d,
          uy = dy / d;
        // A shallow bend separates paths from nearby captions and gives parallel edges distinct labels.
        const bend =
          (sibling === 0
            ? 0
            : Math.ceil(sibling / 2) * 38 * (sibling % 2 ? 1 : -1)) *
          (a.item.id > b.item.id ? -1 : 1);
        const startGap = uy > 0.5 ? radius + 29 : radius + 6,
          endGap = uy < -0.5 ? radius + 29 : radius + 8;
        const sx = a.x + ux * startGap,
          sy = a.y + uy * startGap,
          ex = b.x - ux * endGap,
          ey = b.y - uy * endGap;
        const cx = (sx + ex) / 2 - uy * bend,
          cy = (sy + ey) / 2 + ux * bend;
        let x = 0.25 * sx + 0.5 * cx + 0.25 * ex,
          y = 0.25 * sy + 0.5 * cy + 0.25 * ey - 7;
        let path =
          "M" +
          round(sx) +
          " " +
          round(sy) +
          " Q" +
          round(cx) +
          " " +
          round(cy) +
          " " +
          round(ex) +
          " " +
          round(ey);
        if (a === b) {
          path =
            "M" +
            (a.x + radius) +
            " " +
            a.y +
            " C" +
            (a.x + radius + 58) +
            " " +
            (a.y - 45) +
            " " +
            (a.x - 15) +
            " " +
            (a.y - 80) +
            " " +
            a.x +
            " " +
            (a.y - radius - 5);
          x = a.x + 30;
          y = a.y - 48;
        }
        const active =
          this.selected.kind === edgeKind && this.selected.id === edge.id;
        const caption = schema
          ? edge.label
          : data.properties.find((p) => p.id === edge.property)?.label ||
            edge.property;
        const short =
          String(caption).length > (narrow ? 16 : 23)
            ? String(caption).slice(0, narrow ? 15 : 22) + "…"
            : caption;
        return (
          '<g class="graph-edge ' +
          (active ? "active" : "") +
          '" role="button" tabindex="0" aria-label="' +
          escapeText(a.item.label + " " + caption + " " + b.item.label) +
          '" data-graph-id="' +
          escapeText(edge.id) +
          '" data-graph-kind="' +
          edgeKind +
          '"><path d="' +
          path +
          '" stroke="transparent" fill="none" stroke-width="17"/><path d="' +
          path +
          '" class="edge-line" marker-end="url(#arrow)"/><text x="' +
          round(x) +
          '" y="' +
          round(y) +
          '" text-anchor="middle" class="edge-label" style="pointer-events:all;' +
          (narrow ? "font-size:10px" : "") +
          '">' +
          escapeText(short) +
          "</text></g>"
        );
      })
      .join("");
    const nodes = layout.nodes
      .map((n) => {
        const selected =
          this.selected.kind === nodeKind && this.selected.id === n.item.id;
        const labels = splitLabel(n.item.label, narrow ? 17 : 25);
        const glyphSize = narrow ? 21 : 27;
        return (
          '<g class="graph-node" role="button" tabindex="0" aria-pressed="' +
          selected +
          '" aria-label="' +
          escapeText(n.item.label) +
          '" data-graph-id="' +
          escapeText(n.item.id) +
          '" data-graph-kind="' +
          nodeKind +
          '" transform="translate(' +
          round(n.x) +
          " " +
          round(n.y) +
          ')"><title>' +
          escapeText(n.item.label) +
          "</title>" +
          (selected
            ? '<circle r="' + (radius + 6) + '" class="selection-ring"/>'
            : "") +
          '<circle r="' +
          radius +
          '" fill="' +
          color(n.type) +
          '" class="node-disc"/><g transform="translate(' +
          -glyphSize / 2 +
          " " +
          -glyphSize / 2 +
          ") scale(" +
          glyphSize / 24 +
          ')" stroke="#202e46" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none">' +
          icons[classIcon(n.type)] +
          '</g><text y="' +
          (radius + 21) +
          '" class="node-name" text-anchor="middle" style="pointer-events:all;' +
          (narrow ? "font-size:14px" : "") +
          '">' +
          labels
            .map(
              (part, i) =>
                '<tspan x="0" dy="' +
                (i ? 16 : 0) +
                '">' +
                escapeText(part) +
                "</tspan>",
            )
            .join("") +
          "</text></g>"
        );
      })
      .join("");
    this.svg.innerHTML = defs + strokes + nodes;
    this.viewport();
  }
}
