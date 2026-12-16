const get = id => document.getElementById(id);
const data = JSON.parse(get("dnipro-claim-data").textContent);
const framing = data.framing_network;
const method = data.method ?? {};
const outlets = new Map(data.nodes.map(node => [node.id, node]));
const claims = new Map(data.nodes.flatMap(node => (node.claims ?? []).map(claim => [claim.id, claim])));
const topics = new Map((data.topics ?? []).map(topic => [topic.id, topic]));
const dimensions = new Map((framing?.framing_topics ?? []).map(topic => [
  topic.framing_dimension_id, topic.framing_dimension_label ?? topic.framing_dimension_id
]));
const relationOrder = ["supportive", "neutral", "contradiction"];
const cards = new Map();
const comparisonButtons = new Map();
const stage = get("network");
const viewport = get("network-viewport");
const svg = get("graph-lines");
const detail = get("detail");
const detailPane = get("detail-pane");
const topicSelect = get("topic-select");
const desktop = matchMedia("(min-width: 900px), (min-width: 560px) and (orientation: landscape)");

let view = "claim";
let topic = "";
let graph;
let edgeElements = new Map();
let selection;
let renderedSize;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content != null) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function arrow(edge) {
  return edge.directed ? " → " : " ↔ ";
}

function pairName(edge, short = false) {
  const name = id => (short && outlets.get(id).short_label) || outlets.get(id).label;
  return name(edge.source) + arrow(edge) + name(edge.target);
}

function line(parent, label, value) {
  if (value == null || value === "") return;
  const paragraph = element("p", null, "detail-line");
  paragraph.append(element("strong", label + ": "), document.createTextNode(value));
  parent.append(paragraph);
}

function articleTitle(node) {
  const article = node.article;
  if (!article?.title && !article?.url) return element("span");
  const paragraph = element("p", article.title || "Read article", "detail-link");
  let url;
  try {
    url = new URL(article.url);
  } catch {
    return paragraph;
  }
  if (url.protocol === "http:" || url.protocol === "https:") {
    const anchor = element("a", paragraph.textContent);
    anchor.href = url.href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    paragraph.replaceChildren(anchor);
  }
  return paragraph;
}

function claimSection(claim, node) {
  const section = element("details", null, "claim-section");
  section.dataset.claimId = claim.id;
  const background = claim.context_only ? "Background · " : "";
  section.append(element("summary", claim.id + " · " + background + (claim.text ?? "Claim")));
  const fields = element("dl", null, "claim-fields");
  function field(label, value) {
    if (!value) return;
    const entry = element("dd");
    entry.append(value);
    fields.append(element("dt", label), entry);
  }
  const kind = claim.kind ?? {};
  field("Fact or opinion?", [kind.label, kind.status].filter(Boolean).join(" · "));
  if (claim.claimants?.length) {
    const people = element("ul");
    for (const person of claim.claimants) {
      const item = element("li", [person.name, person.role, person.country].filter(Boolean).join(" · "));
      if (person.country_basis) item.append(element("div", person.country_basis, "text-small"));
      people.append(item);
    }
    field("Who makes the claim?", people);
  }
  const stance = claim.stance ?? {};
  if (stance.label || stance.target || stance.note) {
    const description = element("div", [stance.label, stance.target].filter(Boolean).join(" · "));
    if (stance.note) description.append(element("p", stance.note, "detail-line"));
    field("Supports or criticizes?", description);
  }
  field("What gets attention?", claim.attention || node.attention);
  field("Outlet’s own view", claim.outlet_view);
  if (fields.childElementCount) section.append(fields);
  line(section, "Aspect of event", (claim.topics ?? []).map(id => topics.get(id)?.label ?? id).join(" · "));
  line(section, "Time / place", claim.where_when);
  line(section, "Limits of this claim", claim.uncertainty);
  const evidence = claim.evidence ?? {};
  if (evidence.quote) {
    const location = evidence.paragraphs?.length
      ? `${evidence.paragraphs.length === 1 ? "paragraph" : "paragraphs"} ${evidence.paragraphs.join(", ")}` : "";
    section.append(
      element("p", ["Evidence", location, evidence.language].filter(Boolean).join(" · "), "detail-label"),
      element("blockquote", evidence.quote, "quote")
    );
  }
  if (evidence.supporting_sentence) {
    const full = element("details", null, "method-details");
    full.append(element("summary", "Full supporting sentence"), element("blockquote", evidence.supporting_sentence, "quote"));
    section.append(full);
  }
  line(section, "English translation", evidence.english_translation);
  if (evidence.paraphrase !== evidence.quote) line(section, "Plain meaning", evidence.paraphrase);
  line(section, "Evidence locator", evidence.locator_note);
  return section;
}

function buildGraph() {
  const framingView = view === "framing";
  const edges = (framingView ? framing.edges : data.edges)
    .filter(edge => !framingView || !topic || edge.framing_dimension_id === topic)
    .map(edge => ({
      ...edge,
      directed: edge.directed ?? (edge.direction
        ? edge.direction === "source_to_target"
        : edge.relation !== "neutral")
    }));
  const activeOutlets = new Set(edges.flatMap(edge => [edge.source, edge.target]));
  const connectedClaims = new Set(edges.flatMap(edge => [edge.source_claim, edge.target_claim]));
  const nodes = framingView ? data.nodes.filter(node => activeOutlets.has(node.id)) : data.nodes;
  const indices = new Map(nodes.map((node, index) => [node.id, index]));
  const groups = new Map();
  const groupByEdge = new Map();
  for (const edge of edges) {
    const [source, target] = edge.directed || indices.get(edge.source) < indices.get(edge.target)
      ? [edge.source, edge.target] : [edge.target, edge.source];
    const key = JSON.stringify([edge.relation, edge.directed, source, target]);
    if (!groups.has(key)) groups.set(key, { ...edge, source, target, members: [] });
    const group = groups.get(key);
    group.members.push(edge);
    groupByEdge.set(edge.id, group);
  }
  const groupedEdges = [...groups.values()];
  for (const edge of groupedEdges) edge.count = edge.members.length;
  return { nodes, edges, groupedEdges, groupByEdge, connectedClaims };
}

function comparisonDetails(edge) {
  const comparison = element("details", null, "event-disclosure");
  const claimPair = edge.source_claim + arrow(edge) + edge.target_claim;
  const edgeTopic = topics.get(edge.topic);
  const dimension = dimensions.get(edge.framing_dimension_id);
  const label = dimension || edgeTopic?.label || edge.label;
  comparison.append(element("summary", [edge.id, claimPair, label].filter(Boolean).join(" · ")));
  line(comparison, relationLabels[edge.relation], edge.label);
  line(comparison, "Claims compared", claimPair);
  line(comparison, "Aspect of event", edgeTopic?.label);
  line(comparison, "Comparison scope", edgeTopic?.scope_note);
  line(comparison, "Framing dimension", dimension);
  line(comparison, "Shared focus", edge.shared_focus);
  line(comparison, "Source lens", edge.source_lens);
  line(comparison, "Target lens", edge.target_lens);
  line(comparison, "Type of difference", edge.subtype?.replaceAll("_", " "));
  line(comparison, "Reason", edge.reason);
  line(comparison, "Direction basis", edge.direction_reason);
  line(comparison, "Supports only", edge.support_scope);
  line(comparison, "Does not establish", edge.unsupported_parts);
  line(comparison, "Limit", edge.caveat);
  for (const side of ["source", "target"]) {
    const node = outlets.get(edge[side]);
    comparison.append(element("hr"), element("h4", outletName(node), "comparison-outlet"), articleTitle(node));
    if (edge.directed && edge.relation === "supportive") {
      comparison.append(element("p", side === "source" ? "Supporting claim" : "Claim receiving support", "detail-label"));
    } else if (edge.directed && edge.relation === "contradiction") {
      comparison.append(element("p", side === "source" ? "Contradicting claim" : "Claim being contradicted", "detail-label"));
    }
    comparison.append(claimSection(claims.get(edge[side + "_claim"]), node));
  }
  return comparison;
}

function outletName(node) {
  return [node.label, node.country].filter(Boolean).join(" · ");
}

function visibleClaims(node) {
  return (node.claims ?? []).filter(claim => view === "claim" || graph.connectedClaims.has(claim.id));
}

function placeDetail() {
  const parent = desktop.matches ? detailPane : get("inline-detail");
  if (detail.parentElement !== parent) parent.prepend(detail);
}

function showSelection() {
  const picked = selection?.kind === "edge" ? graph.groupByEdge.get(selection.id) : null;
  for (const [id, button] of cards) {
    button.setAttribute("aria-pressed", selection?.kind === "node" && selection.id === id);
  }
  for (const [id, button] of comparisonButtons) {
    button.setAttribute("aria-pressed", Boolean(picked && graph.groupByEdge.get(id) === picked));
  }
  for (const [edge, elements] of edgeElements) {
    for (const target of elements) target.classList.toggle("selected", picked === edge);
  }
  const content = document.createDocumentFragment();
  if (topic) content.append(element("p", dimensions.get(topic), "selection-topic"));
  let status = "";
  if (picked) {
    status = pairName(picked);
    content.append(element("h3", status), element("p", relationLabels[picked.relation] + " · " + comparisonCount(picked.members.length)));
    for (const edge of picked.members) content.append(comparisonDetails(edge));
  } else if (selection?.kind === "node") {
    const node = outlets.get(selection.id);
    status = outletName(node);
    content.append(element("h3", status), articleTitle(node));
    if (view === "framing") {
      const lenses = new Set();
      for (const edge of graph.edges) {
        if (node.id === edge.source && edge.source_lens) lenses.add(edge.source_lens);
        if (node.id === edge.target && edge.target_lens) lenses.add(edge.target_lens);
      }
      line(content, topic ? "Lenses in this topic" : "Lenses in this network", [...lenses].join(" · "));
    } else {
      line(content, "Most space in this article", node.attention);
    }
    for (const claim of visibleClaims(node)) content.append(claimSection(claim, node));
  } else {
    content.append(element("p", view === "framing" ? "No framing connections for this selection." : "No outlets in this network."));
  }
  detail.replaceChildren(content);
  detailPane.scrollTop = 0;
  get("selection-status").textContent = status ? "Selected " + status : "";
}

function select(kind, id) {
  selection = { kind, id };
  showSelection();
}

function renderScope() {
  const scope = get("scope");
  const title = element("h3", "Scope and attribution");
  title.id = "scope-title";
  scope.replaceChildren(title);
  if (method.draft) {
    line(scope, "Review status", method.annotation_status);
    line(scope, "Selected network", view === "framing" ? "Framing / lensing network" : "Claim network");
    if (data.event.description) scope.append(element("p", data.event.description, "detail-line"));
    line(scope, "Scope of the comparisons", method.scope_note);
    line(scope, "Direction", method.edge_note);
    line(scope, "Comparison coverage", view === "framing" ? method.framing_edge_note : method.claim_edge_note);
  } else if (view === "framing") {
    line(scope, "Selected network", "Framing / lensing network");
    line(scope, "What is compared", "The labels, values, agency and consequences that speakers or narrators foreground in the selected event. Green links reinforce a selected frame and red links mark contradictions.");
    line(scope, "Selected claims", "The graph and its panels show the claims used in the selected framing comparisons.");
    line(scope, "Direction", "A green arrow points from a claim that supplies a reason, example or partial support for the target’s framing. A solid red arrow follows the analyst’s proposed contradiction from source to target.");
    line(scope, "Attribution", "Each passage identifies its speaker or narrator. Lens labels describe the selected passages.");
    line(scope, "Scope", "Each comparison retains differences in place, population, criteria and certainty for review.");
  } else {
    if (data.event.description) scope.append(element("p", data.event.description, "detail-line"));
    line(scope, "Direction", method.edge_note ?? "Green arrows point from a supporting claim to the claim receiving support. Red arrows follow the analyst’s proposed contradiction. Dashed comparisons have no assigned direction.");
    line(scope, "Attribution", method.endorsement_note);
    line(scope, "Countries", method.country_note);
    line(scope, "Scope of the comparisons", method.scope_note);
  }
  if (view === "framing") return;
  if (data.excluded?.length) {
    const list = element("ul");
    for (const entry of data.excluded) list.append(element("li", [entry.outlet, entry.reason].filter(Boolean).join(" · ")));
    scope.append(element("h4", "Outside this event"), list);
  }
  if (data.within_article_relations?.length) {
    const list = element("ul");
    for (const entry of data.within_article_relations) {
      list.append(element("li", [outlets.get(entry.outlet)?.label ?? entry.outlet, entry.note].filter(Boolean).join(" · ")));
    }
    scope.append(element("h4", "Different claims within one article"), list);
  }
}

function renderCounts() {
  const framingView = view === "framing";
  const counts = [
    ["News outlets", graph.nodes.length],
    ["Claims", framingView ? graph.connectedClaims.size : claims.size],
    [framingView ? "Framing connections" : "Connections", graph.edges.length]
  ];
  if (!framingView) counts.push(["Claims with a connection", graph.connectedClaims.size]);
  const supportive = graph.edges.filter(edge => edge.relation === "supportive");
  counts.push(["Supportive connections", supportive.length]);
  if (!framingView || graph.edges.some(edge => edge.relation === "neutral")) {
    counts.push(["Neutral or unresolved connections", graph.edges.filter(edge => edge.relation === "neutral").length]);
  }
  counts.push(["Contradiction connections", graph.edges.filter(edge => edge.relation === "contradiction").length]);
  get("event-counts").replaceChildren(...counts.map(([label, count]) => {
    const item = element("div", null, "stat-item");
    item.append(element("dt", label), element("dd", count));
    return item;
  }));
  get("count-note").hidden = framingView;
}

function renderComparisonChoices() {
  const buttons = get("comparisons");
  comparisonButtons.clear();
  buttons.replaceChildren();
  for (const edge of graph.edges) {
    const button = element("button", null, "comparison-choice");
    button.type = "button";
    button.dataset.comparisonId = edge.id;
    button.append(
      element("span", edge.id + " · " + pairName(edge, true)),
      element("span", relationLabels[edge.relation] + " · " + edge.source_claim + arrow(edge) + edge.target_claim)
    );
    button.addEventListener("click", () => select("edge", edge.id));
    comparisonButtons.set(edge.id, button);
    buttons.append(button);
  }
  get("connections-summary").textContent = (topic ? "" : "All ") + graph.edges.length
    + (view === "framing" ? " framing" : " claim") + (graph.edges.length === 1 ? " connection" : " connections");
  get("connections-list").hidden = !graph.edges.length;
  get("connections-list").open = false;
}

function claimRelationshipIndex(claimId, links) {
  const breakdown = element("dl", null, "claim-index-relations");
  for (const relation of relationOrder) {
    const connectedOutlets = new Set();
    const relatedClaims = [];
    for (const edge of links) {
      if (edge.relation !== relation) continue;
      const isSource = edge.source_claim === claimId;
      const otherSide = isSource ? "target" : "source";
      const otherOutlet = outlets.get(edge[otherSide]);
      connectedOutlets.add(otherOutlet.id);
      let description = otherOutlet.label + " · " + edge[otherSide + "_claim"];
      if (edge.directed && relation === "supportive") {
        description += isSource ? " (receives support)" : " (supports this claim)";
      } else if (edge.directed && relation === "contradiction") {
        description += isSource ? " (is contradicted by this claim)" : " (contradicts this claim)";
      }
      relatedClaims.push(description);
    }
    const count = connectedOutlets.size;
    if (view === "framing" && relation === "neutral" && count === 0) continue;
    const label = relationLabels[relation] + ` · ${count} ${count === 1 ? "outlet" : "outlets"}`;
    breakdown.append(element("dt", label), element("dd", relatedClaims.join(" / ") || "None"));
  }
  return breakdown;
}

function renderClaimIndex() {
  const linksByClaim = new Map();
  for (const edge of graph.edges) {
    for (const id of [edge.source_claim, edge.target_claim]) {
      if (!linksByClaim.has(id)) linksByClaim.set(id, []);
      linksByClaim.get(id).push(edge);
    }
  }
  const connected = element("ul", null, "claim-index-list");
  const unconnected = element("ul", null, "claim-index-list");
  for (const node of graph.nodes) {
    for (const claim of visibleClaims(node)) {
      const item = element("li");
      item.dataset.indexClaimId = claim.id;
      item.append(element("strong", claim.id + " · " + node.label), element("p", claim.text));
      const links = linksByClaim.get(claim.id) ?? [];
      if (links.length) item.append(claimRelationshipIndex(claim.id, links));
      (links.length ? connected : unconnected).append(item);
    }
  }
  const index = get("claim-index");
  index.replaceChildren();
  for (const [list, label] of [[connected, "Claims with a connection"], [unconnected, "Claims without a connection"]]) {
    if (!list.childElementCount) continue;
    const group = element("details", null, "event-disclosure");
    group.append(element("summary", `${label} (${list.childElementCount})`), list);
    index.append(group);
  }
}

function renderOutlets() {
  cards.clear();
  for (const node of graph.nodes) {
    const button = element("button", null, "outlet");
    button.type = "button";
    button.title = outletName(node);
    button.append(element("span", node.label, "outlet-name"));
    if (node.country) button.append(element("span", node.country, "outlet-country"));
    button.addEventListener("click", () => select("node", node.id));
    cards.set(node.id, button);
  }
  get("graph-nodes").replaceChildren(...cards.values());
}

function drawGraph() {
  const width = stage.clientWidth;
  const count = graph.nodes.length;
  if (!width || !count) return;
  const rowGap = Math.min(50, Math.max(38, innerWidth / 20));
  const size = `${width}:${rowGap}`;
  if (size === renderedSize) return;
  renderedSize = size;
  const displayGraph = { nodes: graph.nodes, edges: graph.groupedEdges };
  const layout = layoutGraph(displayGraph, width, 152, 62, rowGap);
  stage.style.height = `${layout.height}px`;
  viewport.tabIndex = width > viewport.clientWidth ? 0 : -1;
  graph.nodes.forEach((node, index) => {
    const card = cards.get(node.id);
    card.style.left = `${layout.nodes[index].x}px`;
    card.style.top = `${layout.nodes[index].y}px`;
  });

  edgeElements = drawConnections(svg, displayGraph, layout, { interactive: true });
  const picked = selection?.kind === "edge" ? graph.groupByEdge.get(selection.id) : null;
  for (const target of edgeElements.get(picked) ?? []) target.classList.add("selected");
}

function showGraph() {
  graph = buildGraph();
  document.body.dataset.networkView = view;
  const framingView = view === "framing";
  const name = framingView ? "Framing / lensing network" : "Claim network";
  get("event-caption").textContent = framingView
    ? "Shared and contrasting lenses within the same event."
    : "How news outlets describe the same event.";
  get("network-name").textContent = framingView ? name : "Whole-event claim graph";
  get("network-heading").textContent = "The " + name.toLowerCase();
  get("neutral-legend").hidden = framingView && !graph.edges.some(edge => edge.relation === "neutral");
  topicSelect.parentElement.hidden = topicSelect.hidden = !framingView || !dimensions.size;
  topicSelect.value = topic;
  const count = graph.nodes.length;
  const minWidth = [0, 0, 420, 640, 640, 740, 520][count] ?? 740;
  stage.style.setProperty("--min-network-width", `${minWidth}px`);
  viewport.hidden = !count;
  viewport.scrollLeft = 0;
  const available = new Set(graph.nodes.map(node => node.id));
  if (!selection || (selection.kind === "node" && !available.has(selection.id))
      || (selection.kind === "edge" && !graph.groupByEdge.has(selection.id))) {
    const preferred = data.event.default_node;
    const id = available.has(preferred) ? preferred : graph.nodes[0]?.id;
    selection = id == null ? null : { kind: "node", id };
  }
  renderCounts();
  renderOutlets();
  renderComparisonChoices();
  renderClaimIndex();
  renderScope();
  svg.replaceChildren();
  edgeElements.clear();
  renderedSize = undefined;
  drawGraph();
  showSelection();
}

if (method.draft) {
  const eventMeta = get("network-name").parentNode;
  eventMeta.append(element("strong", "Draft for review"));
}
get("network-switch").hidden = !framing;
topicSelect.append(new Option("All topics", ""));
for (const [id, label] of dimensions) topicSelect.append(new Option(label, id));
get("network-switch").addEventListener("change", event => {
  view = event.target.value;
  topic = "";
  selection = null;
  showGraph();
});
topicSelect.addEventListener("change", () => {
  topic = topicSelect.value;
  showGraph();
});
svg.addEventListener("click", event => {
  const hit = event.target.closest("[data-edge-id]");
  if (hit) select("edge", hit.dataset.edgeId);
});
desktop.addEventListener("change", placeDetail);
placeDetail();
showGraph();
new ResizeObserver(drawGraph).observe(viewport);
window.addEventListener("resize", drawGraph);
