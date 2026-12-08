// Network geometry and SVG rendering shared by the gallery and event pages.
const pentagonPortSpacing = 10;
const rectanglePortSpacing = 9.25;
const sparsePortSpacing = 14;
const sparseCardClearance = 22;
const rectanglePatternWidth = 788;
const rectanglePatternSpacing = 8;
const rectanglePatterns = new Map();
const relationLabels = {
  supportive: "Supportive",
  contradiction: "Contradiction",
  neutral: "Neutral / unresolved"
};

function layoutNodes(count, width, cardWidth, cardHeight, rowGap, { crowded, padPair, bundles }) {
  const needsExtraPadding = (count >= 3 && count <= 6) || (count === 2 && padPair);
  const padding = count > 6 ? (crowded ? 108 : 64) : needsExtraPadding ? 36 : 18;
  const center = width / 2;
  const top = padding + cardHeight / 2;
  let positions;
  if (count === 5) {
    const laneCount = bundles.reduce((total, bundle) => total + bundle.edges.length, 0);
    const widest = Math.max(0, ...bundles.map(bundle => bundle.edges.length));
    const compactSpan = Math.max(350 + 10 * bundles.length, 360 + 30 * Math.max(0, widest - 2));
    const preferredSpan = bundles.length < 7 && laneCount < 12 ? compactSpan : 520;
    const span = Math.min(preferredSpan, width - cardWidth - 24);
    const radius = span / (2 * Math.cos(Math.PI / 10));
    const rows = [0, 1, 2, 2, 1];
    positions = Array.from({ length: count }, (_, index) => {
      const angle = index * 2 * Math.PI / count;
      return {
        x: center + radius * Math.sin(angle),
        y: top + radius * (1 - Math.cos(angle)),
        row: rows[index],
        column: Math.sign(Math.sin(angle))
      };
    });
  } else {
    let span = { 2: Math.min(310, width / 2), 3: 320, 4: 320, 6: width / 2 + 24 }[count] ?? width / 2;
    const polygonSteps = { 3: span * Math.sqrt(3) / 2, 4: span };
    const rectangleGap = rowGap + (count > 6 && crowded ? 148 : count >= 6 ? 60 : 0);
    const step = polygonSteps[count] ?? cardHeight + rectangleGap;
    const centeredEnds = count === 8 || count === 10;
    const pairCount = Math.floor((count - (centeredEnds ? 2 : 0)) / 2);
    const rows = Array.from({ length: pairCount }, () => [-1, 1]);
    if (count === 3 || centeredEnds) rows.unshift([0]);
    if (centeredEnds || (count % 2 && count !== 3)) rows.push([0]);
    positions = rows.flatMap((columns, row) => columns.map(column => ({ column, row })));
    let rowOffsets = rows.map((_, row) => row * step);
    if (count >= 6 && !crowded) {
      const lanesAcross = Array(rows.length).fill(0);
      const lanesBetween = Array(rows.length - 1).fill(0);
      const throughCenter = Array(rows.length - 1).fill(0);
      for (const { first, last, edges } of bundles) {
        const from = positions[first], to = positions[last];
        if (from.row === to.row) lanesAcross[from.row] = edges.length;
        for (let row = from.row; row < to.row; row++) {
          lanesBetween[row] = Math.max(lanesBetween[row], edges.length);
          if (to.row - from.row > 1 && (from.column !== to.column || from.column === 0)) {
            throughCenter[row] += edges.length;
          }
        }
      }
      // Leave room for the widest bundle to pass around a card at the viewport edge.
      const widest = Math.max(1, ...bundles.map(bundle => bundle.edges.length));
      const laneWidth = (widest - 1) * sparsePortSpacing / 2;
      const outerRoom = cardWidth / 2 + 6 + sparseCardClearance + 2 + Math.max(19, laneWidth + 6);
      const centerRoom = Math.max(count > 6 ? cardWidth + 40 : 0,
        108 + 16 * Math.max(...lanesAcross), 48 + 16 * Math.max(...throughCenter));
      span = Math.min(span, cardWidth + centerRoom, width - 2 * outerRoom);
      rowOffsets = [0];
      for (const lanes of lanesBetween) {
        const gap = Math.min(rectangleGap, rowGap + 16 + 10 * lanes);
        rowOffsets.push(rowOffsets.at(-1) + cardHeight + gap);
      }
    }
    positions = positions.map(({ column, row }) => ({
      x: center + column * span / 2, y: top + rowOffsets[row], column, row
    }));
  }
  const height = Math.ceil(Math.max(...positions.map(point => point.y)) + cardHeight / 2 + padding);
  const nodes = positions.map(point => ({
    ...point,
    halfWidth: cardWidth / 2 + 6,
    halfHeight: cardHeight / 2 + 6
  }));
  return { width, height, nodes };
}

function boundary(node, toward) {
  const dx = toward.x - node.x;
  const dy = toward.y - node.y;
  const fraction = Math.min(node.halfWidth / Math.abs(dx), node.halfHeight / Math.abs(dy));
  return { x: node.x + dx * fraction, y: node.y + dy * fraction };
}

function midpoint(from, to) {
  return { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 };
}

function centeredCurve(route, spacing) {
  const { from, to, forward, lane } = route;
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const length = Math.hypot(dx, dy);
  // Use the same lane ordering in both directions between a pair of outlets.
  const offset = lane * spacing * (forward ? 1 : -1);
  const control = midpoint(from, to);
  control.x -= dy / length * offset;
  control.y += dx / length * offset;
  return { start: boundary(from, control), control, end: boundary(to, control) };
}

function curveIsClear({ start, control, end }, { width, height, nodes }) {
  const chordLength = Math.hypot(start.x - control.x, start.y - control.y)
    + Math.hypot(end.x - control.x, end.y - control.y);
  const steps = Math.max(8, Math.ceil(chordLength / 4));
  for (let step = 0; step <= steps; step++) {
    const t = step / steps;
    const k = 1 - t;
    const x = k * k * start.x + 2 * k * t * control.x + t * t * end.x;
    const y = k * k * start.y + 2 * k * t * control.y + t * t * end.y;
    if (x < 3 || x > width - 3 || y < 3 || y > height - 3) return false;
    if (nodes.some(node => Math.abs(node.x - x) < node.halfWidth - 2
      && Math.abs(node.y - y) < node.halfHeight - 2)) return false;
  }
  return true;
}

function port(node, side, offset) {
  if (side === "left") return { x: node.x - node.halfWidth, y: node.y + offset };
  if (side === "right") return { x: node.x + node.halfWidth, y: node.y + offset };
  if (side === "top") return { x: node.x + offset, y: node.y - node.halfHeight };
  return { x: node.x + offset, y: node.y + node.halfHeight };
}

function twoNodeConnections(graph, layout) {
  const [left, right] = layout.nodes;
  const routes = graph.edges.map((edge, index) => {
    const forward = edge.source === graph.nodes[0].id;
    return {
      edge,
      from: forward ? left : right,
      to: forward ? right : left,
      forward,
      lane: index - (graph.edges.length - 1) / 2
    };
  });
  // The May 25 graph fans parallel edges out from the center of the pair.
  for (const spacing of [36, 26, 18, 14, 10, 0]) {
    const curves = routes.map(route => centeredCurve(route, spacing));
    if (curves.every(curve => curveIsClear(curve, layout))) {
      return routes.map(({ edge }, index) => ({ edge, curve: curves[index] }));
    }
  }
  return [];
}

function smallPairPatterns(count) {
  if (count === 6) {
    const band = 2.5 * rectanglePortSpacing;
    return [
      [0, 1, "right", "left", -band, -band],
      [0, 2, "bottom", "top", -band, -band],
      [0, 3, "bottom", "top", band, -band, "across rows"],
      [0, 4, "left", "left", 0, 0, "outer gutter"],
      [0, 5, "right", "left", band, -band, "across center"],
      [1, 2, "bottom", "top", -band, band, "across rows"],
      [1, 3, "bottom", "top", band, band],
      [1, 4, "left", "right", band, -band, "across center"],
      [1, 5, "right", "right", 0, 0, "outer gutter"],
      [2, 3, "right", "left"],
      [2, 4, "bottom", "top", -band, -band],
      [2, 5, "bottom", "top", band, -band, "across rows"],
      [3, 4, "bottom", "top", -band, band, "across rows"],
      [3, 5, "bottom", "top", band, band],
      [4, 5, "right", "left", band, band]
    ];
  }
  if (count === 5) {
    return [
      [0, 1, "right", "top"],
      [0, 2, "bottom", "top", 30],
      [0, 3, "bottom", "top", -30],
      [0, 4, "left", "top"],
      [1, 2, "bottom", "top", 32, 50],
      [1, 3, "bottom", "top", -32, 50],
      [1, 4, "left", "right"],
      [2, 3, "left", "right"],
      [2, 4, "top", "bottom", -50, 32],
      [3, 4, "top", "bottom", -50, -32]
    ];
  }
  if (count === 4) {
    return [
      [0, 1, "right", "left"],
      [0, 2, "bottom", "top", -22, -22],
      [0, 3, "bottom", "top", 44, -44],
      [1, 2, "bottom", "top", -44, 44],
      [1, 3, "bottom", "top", 22, 22],
      [2, 3, "right", "left"]
    ];
  }
  return [
    [0, 1, "bottom", "top", -44],
    [0, 2, "bottom", "top", 44],
    [1, 2, "right", "left"]
  ];
}

function alongY(side) {
  return side === "left" || side === "right";
}

function centerSmallBundles(plans) {
  const faces = new Map();
  for (const { from, to, kind, edges, first, last } of plans) {
    const aligned = kind === "direct" && (from.node.x === to.node.x || from.node.y === to.node.y);
    for (const [index, attachment] of [[first, from], [last, to]]) {
      const key = index + "|" + attachment.side;
      if (!faces.has(key)) faces.set(key, []);
      faces.get(key).push({ attachment, aligned, lanes: edges.length });
    }
  }
  for (const bands of faces.values()) {
    bands.sort((a, b) => a.attachment.offset - b.attachment.offset);
    const { side, node } = bands[0].attachment;
    const limit = alongY(side) ? node.halfHeight - 3 : node.halfWidth - 8;
    const extraGap = 0.4;
    let cursor = 0;
    let anchor;
    for (const band of bands) {
      band.mid = cursor + (band.lanes - 1) / 2;
      if (band.aligned) anchor = band.mid;
      cursor += band.lanes + extraGap;
    }
    const slots = bands.reduce((total, band) => total + band.lanes, 0) - 1 + (bands.length - 1) * extraGap;
    const spacing = slots > 0 ? Math.min(sparsePortSpacing, 2 * limit / slots) : sparsePortSpacing;
    const shift = Math.max(-limit, Math.min(limit - slots * spacing, -(anchor ?? slots / 2) * spacing));
    for (const { attachment, mid } of bands) {
      attachment.offset = shift + mid * spacing;
      attachment.spacing = spacing;
    }
  }
}

function smallConnection({ from, to, kind, edges }, index, width, rectangle) {
  const lane = index - (edges.length - 1) / 2;
  const first = port(from.node, from.side, from.offset);
  const last = port(to.node, to.side, to.offset);
  const laneSign = side => {
    const component = alongY(side) ? last.x - first.x : first.y - last.y;
    return component < 0 ? -1 : 1;
  };
  const fromSign = laneSign(from.side);
  const mirror = kind === "outer gutter" ? -1
    : kind === "direct" ? fromSign * laneSign(to.side) : 1;
  const start = port(from.node, from.side, from.offset + lane * from.spacing);
  const end = port(to.node, to.side, to.offset + lane * mirror * to.spacing);
  const dx = end.x - start.x, dy = end.y - start.y;
  const offset = lane * (from.spacing + to.spacing) / 2;

  if (kind === "outer gutter") {
    const left = from.side === "left";
    const room = left ? start.x : width - start.x;
    const reach = 14 + (edges.length - 1 - index) * (room - 4) * 0.1;
    return { start, outsideX: start.x + (left ? -reach : reach), end };
  }
  if (kind === "across rows") {
    const lead = dy * 0.55;
    const fan = Math.sign(-dx) * offset * 0.9;
    return {
      start, control: { x: start.x, y: start.y + lead + fan },
      control2: { x: end.x, y: end.y - lead + fan }, end
    };
  }
  if (kind === "across center") {
    const lead = Math.sign(dx) * Math.min(1.5 * rectanglePortSpacing, Math.abs(dx) * 0.32);
    const span = dx - 2 * lead;
    const fan = -0.1 * lane;
    return {
      start, control: { x: start.x + lead + span * (0.5 + fan), y: start.y },
      control2: { x: end.x - lead - span * (0.5 - fan), y: end.y }, lead, end
    };
  }

  const length = Math.hypot(dx, dy);
  const bend = offset * (rectangle ? Math.min(1.5, length / 90) : 2) * fromSign / length;
  const control = midpoint(start, end);
  control.x -= dy * bend;
  control.y += dx * bend;
  return { start, control, end };
}

function spacedConnections(graph, { nodes, width }, bundles, crowded) {
  const rectangle = nodes.length === 6;
  const spacing = rectangle ? rectanglePortSpacing : nodes.length === 5 ? pentagonPortSpacing : 12;
  const patterns = new Map(smallPairPatterns(nodes.length).map(
    ([first, last, fromSide, toSide, fromOffset = 0, toOffset = 0, kind = "direct"]) =>
      [first + "|" + last, { fromSide, toSide, fromOffset, toOffset, kind }]
  ));
  const plans = bundles.map(bundle => {
    const { first, last } = bundle;
    const { fromSide, toSide, fromOffset, toOffset, kind } = patterns.get(first + "|" + last);
    return {
      ...bundle, kind,
      from: { node: nodes[first], side: fromSide, offset: fromOffset, spacing },
      to: { node: nodes[last], side: toSide, offset: toOffset, spacing }
    };
  });
  if (rectangle && !crowded) centerSmallBundles(plans);
  return plans.flatMap(plan => plan.edges.map((edge, index) => {
    const curve = smallConnection(plan, index, width, rectangle);
    if (edge.source === graph.nodes[plan.last].id) {
      [curve.start, curve.end] = [curve.end, curve.start];
      if (curve.control2) [curve.control, curve.control2] = [curve.control2, curve.control];
      if (curve.lead) curve.lead *= -1;
    }
    return { edge, curve };
  }));
}

function assignPatternPorts(pairs, nodes) {
  const faces = [
    { side: "top", x: 0, y: -1, capacity: 3 },
    { side: "right", x: 1, y: 0, capacity: 2 },
    { side: "bottom", x: 0, y: 1, capacity: 3 },
    { side: "left", x: -1, y: 0, capacity: 2 }
  ];
  for (const [index, node] of nodes.entries()) {
    const sides = faces.map(face => ({ ...face, bands: [] }));
    const neighbors = pairs.filter(pair => pair.first === index || pair.last === index).map(pair => {
      const first = pair.first === index;
      const other = nodes[first ? pair.last : pair.first];
      const dx = other.x - node.x, dy = other.y - node.y;
      return { pair, first, other, dx, dy, length: Math.hypot(dx, dy) };
    }).sort((a, b) => a.length - b.length);
    for (const [order, band] of neighbors.entries()) {
      const { other, dx, dy, length } = band;
      const rowGap = Math.abs(other.row - node.row);
      const score = side => {
        const outward = node.column !== 0 && node.column === other.column && rowGap > 1 && side.x === node.column;
        const adjacentDiagonal = rowGap === 1 && dx !== 0 && side.y * dy > 0;
        const distantDiagonal = rowGap > 1 && node.column * other.column < 0 && side.x * dx > 0;
        const endBand = node.column === 0 && order < neighbors.length - 7 && side.y === (node.row === 0 ? -1 : 1);
        return (dx * side.x + dy * side.y) / length + (outward ? 1.15 : 0)
          + (adjacentDiagonal || distantDiagonal ? 0.45 : 0) + (endBand ? 3 : 0);
      };
      const side = sides.filter(side => side.bands.length < side.capacity).sort((a, b) => score(b) - score(a))[0];
      side.bands.push(band);
    }
    for (const side of sides) {
      const axis = side.x ? "y" : "x";
      side.bands.sort((a, b) => a.other[axis] - b.other[axis]);
      for (const [i, { pair, first }] of side.bands.entries()) {
        const middleSlot = i * 5 + 2;
        const offset = (i - (side.bands.length - 1) / 2) * 5 * rectanglePatternSpacing;
        pair[first ? "from" : "to"] = {
          point: port(node, side.side, offset), offset, x: side.x, y: side.y, axis, middleSlot, row: node.row
        };
      }
    }
  }
}

function findBundlePath(from, to, clearance, columns, rows, guards, laneWidth) {
  const start = { x: from.point.x + clearance * from.x, y: from.point.y + clearance * from.y };
  const end = { x: to.point.x + clearance * to.x, y: to.point.y + clearance * to.y };
  const clear = (a, b) => {
    const left = Math.min(a.x, b.x), right = Math.max(a.x, b.x);
    const top = Math.min(a.y, b.y), bottom = Math.max(a.y, b.y);
    return !guards.some(box => left < box.right && right > box.left && top < box.bottom && bottom > box.top);
  };
  const startTracks = [start.y, ...rows].filter(y => clear(start, { x: start.x, y }));
  const endTracks = [end.y, ...rows].filter(y => clear(end, { x: end.x, y }));
  let best, bestScore = Infinity;
  for (const x of [...columns, start.x, end.x]) {
    for (const firstY of startTracks) {
      for (const lastY of endTracks) {
        const turns = [{ x: start.x, y: firstY }, { x, y: firstY }, { x, y: lastY }, { x: end.x, y: lastY }];
        const inner = [start, ...turns, end];
        if (!inner.slice(1).every((point, i) => clear(inner[i], point))) continue;
        const points = [];
        let backtracks = false;
        for (const point of [from.point, ...inner, to.point]) {
          const previous = points.at(-1);
          if (previous?.x === point.x && previous.y === point.y) continue;
          const earlier = points.at(-2);
          if (earlier && (earlier.x === previous.x && previous.x === point.x ||
                          earlier.y === previous.y && previous.y === point.y)) {
            if ((previous.x - earlier.x) * (point.x - previous.x) +
                (previous.y - earlier.y) * (point.y - previous.y) < 0) {
              backtracks = true;
              break;
            }
            points.pop();
          }
          points.push(point);
        }
        if (backtracks) continue;
        let distance = 0;
        let tooTight = false;
        for (let i = 1; i < points.length; i++) {
          const a = points[i - 1], b = points[i];
          const length = Math.abs(b.x - a.x) + Math.abs(b.y - a.y);
          if (i > 1 && i < points.length - 1) {
            const earlier = points[i - 2], later = points[i + 1];
            const axis = a.x === b.x ? "x" : "y";
            const uTurn = (a[axis] - earlier[axis]) * (later[axis] - b[axis]) < 0;
            if (length < (uTurn ? laneWidth * 2 + 4 : 4)) tooTight = true;
          }
          distance += length;
        }
        const score = distance + (points.length - 2) * 20;
        if (!tooTight && score < bestScore) {
          best = points;
          bestScore = score;
        }
      }
    }
  }
  return best;
}

function groupBundles(graph) {
  const indices = new Map(graph.nodes.map(({ id }, index) => [id, index]));
  const byPair = new Map();
  for (const edge of graph.edges) {
    const a = indices.get(edge.source), b = indices.get(edge.target);
    const first = Math.min(a, b), last = Math.max(a, b);
    const key = first + "|" + last;
    if (!byPair.has(key)) byPair.set(key, { first, last, edges: [] });
    byPair.get(key).edges.push(edge);
  }
  // Order the five edge types the same way in the gallery and event pages.
  const laneOrder = edge => {
    if (edge.relation === "neutral") return 2;
    const rank = edge.relation === "supportive" ? 0 : 1;
    return indices.get(edge.source) < indices.get(edge.target) ? rank : 4 - rank;
  };
  const bundles = [...byPair.values()].sort((a, b) => a.first - b.first || a.last - b.last);
  for (const { edges } of bundles) edges.sort((a, b) => laneOrder(a) - laneOrder(b));
  return bundles;
}

function getRectanglePattern(count) {
  if (rectanglePatterns.has(count)) return rectanglePatterns.get(count);
  // Plan once at full capacity, so changing the edge set cannot switch a pair's
  // card sides, the sequence of bends, or whether it passes inside the columns.
  const reference = layoutNodes(count, rectanglePatternWidth, 152, 62, 50,
    { crowded: true, padPair: true, bundles: [] });
  const { nodes, width, height } = reference;
  const pairs = [];
  for (let first = 0; first < count; first++) {
    for (let last = first + 1; last < count; last++) pairs.push({ first, last });
  }
  assignPatternPorts(pairs, nodes);
  const clearance = 68;
  const lead = 48;
  const guards = nodes.map(node => ({
    left: node.x - node.halfWidth - clearance, right: node.x + node.halfWidth + clearance,
    top: node.y - node.halfHeight - clearance, bottom: node.y + node.halfHeight + clearance
  }));
  const left = guards[nodes.findIndex(node => node.column === -1)];
  const right = guards[nodes.findIndex(node => node.column === 1)];
  const columnGutters = [[19, left.left - 2], [left.right + 2, right.left - 2], [right.right + 2, width - 19]];
  const byRow = [...new Map(nodes.map((node, index) => [node.row, guards[index]])).values()];
  const rowGutters = byRow.map((box, i) => [i === 0 ? 19 : byRow[i - 1].bottom + 2, box.top - 2]);
  rowGutters.push([byRow.at(-1).bottom + 2, height - 19]);

  const patterns = new Map();
  for (const [index, pair] of pairs.entries()) {
    const { from, to, first, last } = pair;
    const track = ([low, high]) => low + (high - low) * (index + 1) / (pairs.length + 1);
    const across = from.x !== 0 && from.x === -to.x && (to.point.x - from.point.x) * from.x > 2 * lead + 14;
    const down = from.y === 1 && to.y === -1 && to.row - from.row === 1;
    const kind = across ? (from.point.y === to.point.y ? "horizontal" : "across") : down ? "down" : "gutter";
    const points = across || down ? [from.point, to.point]
      : findBundlePath(from, to, clearance + 2, columnGutters.map(track), rowGutters.map(track),
        guards, 2 * rectanglePatternSpacing);
    patterns.set(first + "|" + last, { from, to, kind, points });
  }
  const pattern = { reference, patterns };
  rectanglePatterns.set(count, pattern);
  return pattern;
}

function mapAxis(reference, layout, axis, extent, halfSize) {
  // Resize the gaps while keeping each card and its ports at their original size.
  const anchors = [[0, 0]];
  const centers = new Map(reference.nodes.map((node, index) => [node[axis], layout.nodes[index][axis]]));
  for (const [from, to] of [...centers].sort((a, b) => a[0] - b[0])) {
    anchors.push([from - halfSize, to - halfSize], [from + halfSize, to + halfSize]);
  }
  anchors.push([reference[extent], layout[extent]]);
  return value => {
    const end = anchors.findIndex(([coordinate]) => coordinate >= value);
    if (end <= 0) return value <= 0 ? 0 : layout[extent];
    const [from, start] = anchors[end - 1];
    const [to, finish] = anchors[end];
    return start + (finish - start) * (value - from) / (to - from);
  };
}

function centerTerminal(points, attachment, atStart, room) {
  const i = atStart ? 0 : points.length - 1;
  const j = atStart ? 1 : points.length - 2;
  const { axis, offset } = attachment;
  const shift = Math.max(-room, Math.min(room, -offset));
  points[i][axis] += shift;
  // On a gutter route the segment leaving the card must stay perpendicular.
  if (points.length > 2) points[j][axis] += shift;
}

function sameTurns(original, adjusted) {
  return adjusted.slice(1).every((point, i) => {
    const a = original[i], b = original[i + 1];
    return Math.sign(point.x - adjusted[i].x) === Math.sign(b.x - a.x)
      && Math.sign(point.y - adjusted[i].y) === Math.sign(b.y - a.y);
  });
}

function spreadVerticalRuns(points, laneWidth, occupiedRuns, reference) {
  for (let i = 2; i < points.length - 1; i++) {
    const a = points[i - 1], b = points[i];
    const top = Math.min(a.y, b.y), bottom = Math.max(a.y, b.y);
    if (a.x !== b.x || bottom - top < 100) continue;
    const current = a.x;
    const margin = laneWidth + 12;
    let low = margin, high = reference.width - margin;
    // The track may move within its gutter, keeping the same side of each card
    // and the same direction on the two adjoining horizontal segments.
    for (const neighbor of [points[i - 2], points[i + 1]]) {
      const room = Math.min(2 * laneWidth + 8, Math.abs(neighbor.x - current));
      if (neighbor.x < current) low = Math.max(low, neighbor.x + room);
      else high = Math.min(high, neighbor.x - room);
    }
    for (const node of reference.nodes) {
      if (node.y + node.halfHeight + margin < top || node.y - node.halfHeight - margin > bottom) continue;
      if (node.x < current) low = Math.max(low, Math.min(current, node.x + node.halfWidth + margin));
      else high = Math.min(high, Math.max(current, node.x - node.halfWidth - margin));
    }
    const neighbors = occupiedRuns.filter(run => Math.min(run.bottom, bottom) - Math.max(run.top, top) > 60);
    const score = x => Math.abs(x - current) + neighbors.reduce((cost, run) =>
      cost + 12 * Math.max(0, laneWidth + run.laneWidth + sparsePortSpacing - Math.abs(x - run.x)), 0);
    let best = current, bestScore = score(current);
    for (let x = low; x <= high; x += 4) {
      const cost = score(x);
      if (cost < bestScore) {
        best = x;
        bestScore = cost;
      }
    }
    a.x = b.x = best;
  }
}

function rectangleConnections(graph, layout, bundles, crowded) {
  if (!bundles.length) return [];
  const { reference, patterns } = getRectanglePattern(graph.nodes.length);
  const mapX = mapAxis(reference, layout, "x", "width", reference.nodes[0].halfWidth);
  const mapY = mapAxis(reference, layout, "y", "height", reference.nodes[0].halfHeight);
  const occupiedRuns = [];
  return bundles.flatMap(({ first, last, edges }) => {
    const { from, to, kind, points } = patterns.get(first + "|" + last);
    const spacing = Math.min(crowded ? rectanglePatternSpacing : sparsePortSpacing,
      4 * rectanglePatternSpacing / Math.max(1, edges.length - 1));
    const laneWidth = spacing * (edges.length - 1) / 2;
    const lead = crowded ? 48 : 16;
    let center = points.map(point => ({ ...point }));
    if (!crowded) {
      const room = 2 * rectanglePatternSpacing - laneWidth;
      centerTerminal(center, from, true, room);
      centerTerminal(center, to, false, room);
      if (kind === "gutter") {
        if (!sameTurns(points, center)) center = points.map(point => ({ ...point }));
        spreadVerticalRuns(center, laneWidth, occupiedRuns, reference);
      }
      for (let i = 1; i < center.length; i++) {
        const a = center[i - 1], b = center[i];
        if (a.x === b.x) {
          occupiedRuns.push({ x: a.x, top: Math.min(a.y, b.y), bottom: Math.max(a.y, b.y), laneWidth });
        }
      }
    }
    const normals = kind === "gutter"
      ? center.slice(1).map((point, i) => ({
        x: Math.sign(center[i].y - point.y), y: Math.sign(point.x - center[i].x)
      }))
      : [{ x: -from.y, y: from.x }];
    return edges.map((edge, index) => {
      const lane = index * spacing - laneWidth;
      const forward = edge.source === graph.nodes[first].id;
      const source = forward ? from : to;
      const target = forward ? to : from;
      const path = center.map((point, i) => ({
        x: mapX(point.x + lane * ((normals[i - 1]?.x ?? 0) + (normals[i]?.x ?? 0))),
        y: mapY(point.y + lane * ((normals[i - 1]?.y ?? 0) + (normals[i]?.y ?? 0)))
      }));
      if (!forward) path.reverse();
      const start = path[0], end = path.at(-1);
      const bend = forward ? lane : -lane;
      const curve = kind === "gutter" ? { points: path, bow: bend }
        : curveThroughGap(kind, start, end, source, target, bend, { spacing, lead, crowded });
      let badge;
      if (crowded) {
        const slot = Math.round(source.middleSlot + bend * (source.x ? source.x : -source.y) / spacing);
        // The narrower gallery gutter leaves less room before the first turn.
        const far = source.x ? 35 - (reference.width - layout.width) / 16 : 35;
        const distance = slot % 2 ? far : 15;
        badge = { x: start.x + source.x * distance, y: start.y + source.y * distance };
      }
      return { edge, curve, badge };
    });
  });
}

function layoutGraph(graph, width, cardWidth, cardHeight, rowGap, { padPair = true } = {}) {
  const count = graph.nodes.length;
  const bundles = groupBundles(graph);
  const degree = Array(count).fill(0);
  for (const { first, last, edges } of bundles) {
    degree[first] += edges.length;
    degree[last] += edges.length;
  }
  const crowded = count >= 6 && (graph.edges.length >= count * 4 || Math.max(...degree) > 15);
  const layout = layoutNodes(count, width, cardWidth, cardHeight, rowGap, { crowded, padPair, bundles });
  const routes = count > 6 ? rectangleConnections(graph, layout, bundles, crowded)
    : count >= 3 ? spacedConnections(graph, layout, bundles, crowded)
    : count === 2 ? twoNodeConnections({ nodes: graph.nodes, edges: bundles[0]?.edges ?? [] }, layout) : [];
  return { ...layout, routes, crowded: crowded && count > 6 };
}

function curveThroughGap(kind, start, end, source, target, lane, { spacing, lead, crowded }) {
  const entry = { x: start.x + source.x * lead, y: start.y + source.y * lead };
  const exit = { x: end.x + target.x * lead, y: end.y + target.y * lead };
  const mid = midpoint(entry, exit);
  if (kind === "horizontal") {
    return { start, entry, control: { x: mid.x, y: mid.y + source.x * lane }, exit, end };
  }
  if (kind === "across") {
    const fan = -Math.sign(exit.y - entry.y) * lane / spacing * Math.abs(exit.x - entry.x) * 0.11;
    return {
      start, entry, control: { x: mid.x + fan, y: entry.y },
      control2: { x: mid.x + fan, y: exit.y }, exit, end
    };
  }
  const bow = !crowded && entry.x === exit.x ? -source.y * lane : 0;
  const reach = (exit.y - entry.y) * 0.48;
  const fan = Math.sign(exit.x - entry.x) * lane * 1.05;
  return {
    start, entry, control: { x: entry.x + bow, y: entry.y + reach + fan },
    control2: { x: exit.x + bow, y: exit.y - reach + fan }, exit, end
  };
}

function roundedConnection(points, bow) {
  const start = points[0], end = points.at(-1);
  const xy = point => `${point.x} ${point.y}`;
  const path = [`M ${xy(start)}`];
  if (points.length === 2 && bow) {
    const dx = Math.sign(end.x - start.x), dy = Math.sign(end.y - start.y);
    const lead = 46;
    const control = { x: (start.x + end.x) / 2 - dy * bow, y: (start.y + end.y) / 2 + dx * bow };
    path.push(`L ${start.x + dx * lead} ${start.y + dy * lead}`,
      `Q ${xy(control)} ${end.x - dx * lead} ${end.y - dy * lead}`);
  }
  for (let i = 1; i < points.length - 1; i++) {
    const a = points[i - 1], b = points[i], c = points[i + 1];
    const radius = Math.min(18, Math.hypot(a.x - b.x, a.y - b.y) * 0.45, Math.hypot(c.x - b.x, c.y - b.y) * 0.45);
    const entry = { x: b.x + Math.sign(a.x - b.x) * radius, y: b.y + Math.sign(a.y - b.y) * radius };
    const exit = { x: b.x + Math.sign(c.x - b.x) * radius, y: b.y + Math.sign(c.y - b.y) * radius };
    path.push(`L ${xy(entry)} Q ${xy(b)} ${xy(exit)}`);
  }
  path.push(`L ${xy(end)}`);
  return path.join(" ");
}

function connectionPath({ start, control, control2, lead, outsideX, end, points, bow, entry, exit }) {
  if (points) return roundedConnection(points, bow);
  const move = `M ${start.x} ${start.y}`;
  if (outsideX !== undefined) {
    const reach = Math.abs(start.x - outsideX);
    const radius = Math.min(18, reach / 3);
    const cornerX = outsideX + Math.sign(start.x - outsideX) * radius;
    const turn = Math.sign(end.y - start.y) * radius;
    return [
      move,
      `L ${cornerX} ${start.y}`,
      `Q ${outsideX} ${start.y} ${outsideX} ${start.y + turn}`,
      `L ${outsideX} ${end.y - turn}`,
      `Q ${outsideX} ${end.y} ${cornerX} ${end.y}`,
      `L ${end.x} ${end.y}`
    ].join(" ");
  }
  const bend = control2 ? `C ${control.x} ${control.y} ${control2.x} ${control2.y}` : `Q ${control.x} ${control.y}`;
  if (entry) return `${move} L ${entry.x} ${entry.y} ${bend} ${exit.x} ${exit.y} L ${end.x} ${end.y}`;
  if (lead) return `${move} L ${start.x + lead} ${start.y} ${bend} ${end.x - lead} ${end.y} L ${end.x} ${end.y}`;
  return `${move} ${bend} ${end.x} ${end.y}`;
}

function edgeCrossings(paths) {
  const crossings = [];
  const segments = paths.flatMap(({ line, length }, pathIndex) => {
    const steps = Math.max(1, Math.ceil(length / 5));
    let start = line.getPointAtLength(0);
    return Array.from({ length: steps }, (_, i) => {
      const end = line.getPointAtLength((i + 1) * length / steps);
      const segment = {
        pathIndex, x: start.x, y: start.y,
        dx: end.x - start.x, dy: end.y - start.y,
        left: Math.min(start.x, end.x), right: Math.max(start.x, end.x),
        top: Math.min(start.y, end.y), bottom: Math.max(start.y, end.y)
      };
      start = end;
      return segment;
    });
  });
  segments.sort((a, b) => a.left - b.left);
  for (const [index, a] of segments.entries()) {
    for (let j = index + 1; j < segments.length && segments[j].left <= a.right; j++) {
      const b = segments[j];
      if (a.pathIndex === b.pathIndex || a.bottom < b.top || a.top > b.bottom) continue;
      const determinant = a.dx * b.dy - a.dy * b.dx;
      if (Math.abs(determinant) < 1e-8) continue;
      const x = b.x - a.x, y = b.y - a.y;
      const t = (x * b.dy - y * b.dx) / determinant;
      const u = (x * a.dy - y * a.dx) / determinant;
      if (t >= 0 && t <= 1 && u >= 0 && u <= 1) crossings.push({ x: a.x + t * a.dx, y: a.y + t * a.dy });
    }
  }
  return crossings;
}

function placeBadge(line, length, radius, layout, placed, crossings) {
  const middle = length / 2;
  const limit = Math.max(0, middle - 14);
  let best = line.getPointAtLength(middle);
  let bestClearance = -Infinity;
  // Look along the path in both directions for room away from crossings and other badges.
  for (let offset = 0; offset <= limit; offset += 3) {
    for (const distance of offset ? [middle + offset, middle - offset] : [middle]) {
      const point = line.getPointAtLength(distance);
      const { x, y } = point;
      const margin = radius + 1;
      if (x < margin || x > layout.width - margin || y < margin || y > layout.height - margin) continue;
      if (crossings.some(crossing => Math.hypot(crossing.x - x, crossing.y - y) < radius + 2)) continue;
      if (layout.nodes.some(node =>
        Math.abs(node.x - x) < node.halfWidth - 6 + margin &&
        Math.abs(node.y - y) < node.halfHeight - 6 + margin)) continue;
      const clearance = Math.min(...placed.map(other => Math.hypot(other.x - x, other.y - y)));
      if (clearance >= radius * 2 + 2) return point;
      if (clearance > bestClearance) {
        best = point;
        bestClearance = clearance;
      }
    }
  }
  return best;
}

function svgElement(tag, attributes = {}, content) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (content != null) node.textContent = content;
  return node;
}

function comparisonCount(count) {
  return `${count} ${count === 1 ? "comparison" : "comparisons"}`;
}

function drawConnections(svg, graph, layout, {
  markerPrefix = "arrow",
  interactive = false,
  showAllBadges = false
} = {}) {
  const count = graph.nodes.length;
  const names = new Map(graph.nodes.map(node => [node.id, node.label]));
  const markerSize = count >= 5 ? 8 * pentagonPortSpacing / 12 : 8;
  const markerId = relation => `${markerPrefix}-${relation}`;
  const defs = svgElement("defs");
  for (const relation of ["supportive", "contradiction"]) {
    const marker = svgElement("marker", {
      id: markerId(relation), viewBox: "0 0 10 10", refX: 7, refY: 5,
      markerWidth: markerSize, markerHeight: markerSize, markerUnits: "userSpaceOnUse", orient: "auto-start-reverse"
    });
    marker.append(svgElement("path", {
      d: "M 0 0 L 10 5 L 0 10 Z", fill: relation === "supportive" ? "var(--green)" : "var(--red)"
    }));
    defs.append(marker);
  }
  svg.setAttribute("viewBox", `0 0 ${layout.width} ${layout.height}`);
  svg.replaceChildren(defs);

  const { routes, crowded } = layout;
  const elements = new Map();
  const hits = interactive ? svgElement("g") : null;
  const paths = routes.map(({ edge, curve, badge }) => {
    const d = connectionPath(curve);
    const line = svgElement("path", { class: `edge ${edge.relation}`, d });
    if (edge.directed && edge.relation !== "neutral") line.setAttribute("marker-end", `url(#${markerId(edge.relation)})`);
    const glyph = edge.directed ? "→" : "↔";
    const title = svgElement("title", {},
      `${names.get(edge.source)} ${glyph} ${names.get(edge.target)} · ${relationLabels[edge.relation]} · ${comparisonCount(edge.count)}`);
    if (hits) {
      const hit = svgElement("path", { class: "edge-hit", d, "data-edge-id": edge.id });
      hit.append(title);
      hits.append(hit);
    } else {
      line.append(title);
    }
    svg.append(line);
    elements.set(edge, [line]);
    return { edge, line, badge };
  });
  if (hits) svg.append(hits);

  const counted = paths.filter(({ edge }) => showAllBadges || edge.count > 1);
  // Two-node badges stay aligned at their path midpoints.
  const stagger = count > 2 && !crowded && counted.length > 0;
  if (stagger) {
    for (const path of paths) path.length = path.line.getTotalLength();
    counted.sort((a, b) => a.length - b.length);
  }
  const crossings = stagger ? edgeCrossings(paths) : [];
  const radius = showAllBadges || crowded || (count === 2 && paths.length > 3) ? 7 : 10;
  const placed = [];
  for (const { edge, line, length, badge: fixed } of counted) {
    const point = fixed ?? (stagger
      ? placeBadge(line, length, radius, layout, placed, crossings)
      : line.getPointAtLength(line.getTotalLength() / 2));
    const className = showAllBadges ? "edge-count synthetic" : radius === 7 ? "edge-count compact" : "edge-count";
    const badge = svgElement("g", { class: className, transform: `translate(${point.x} ${point.y})` });
    if (interactive) badge.setAttribute("data-edge-id", edge.id);
    badge.append(svgElement("circle", { r: radius }), svgElement("text", { dy: ".35em" }, edge.count));
    svg.append(badge);
    elements.get(edge).push(badge);
    placed.push(point);
  }
  return elements;
}
