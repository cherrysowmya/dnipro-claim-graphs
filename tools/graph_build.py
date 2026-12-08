"""Shared DNIPRO data validation and self-contained HTML export."""

import json
from pathlib import Path
import re
from stat import S_IMODE
from tempfile import NamedTemporaryFile


LAYOUT_SCRIPT = Path(__file__).resolve().with_name("claim-graph") / "layout.js"
RELATIONS = {"supportive", "contradiction", "neutral"}


def require_object(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def require_string(data, field, name):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name}.{field} must be a non-empty string")
    return value


def records(value, name):
    if not isinstance(value, list):
        raise ValueError(f"{name} must be an array")
    return [require_object(item, f"{name}[{i}]") for i, item in enumerate(value)]


def by_id(value, name, field="id"):
    items = {}
    for index, item in enumerate(records(value, name)):
        identifier = require_string(item, field, f"{name}[{index}]")
        if identifier in items:
            raise ValueError(f"{name} has duplicate {field} {identifier!r}")
        items[identifier] = item
    return items


def validate_edges(value, name, claim_outlets, topics, topic_field):
    for edge_id, edge in by_id(value, name).items():
        location = f"{name} {edge_id!r}"
        relation = require_string(edge, "relation", location)
        if relation not in RELATIONS:
            raise ValueError(f"{location} has unknown relation {relation!r}")
        if "directed" in edge and not isinstance(edge["directed"], bool):
            raise ValueError(f"{location}.directed must be true or false")
        for side in ("source", "target"):
            outlet = require_string(edge, side, location)
            claim = require_string(edge, f"{side}_claim", location)
            if claim_outlets.get(claim) != outlet:
                raise ValueError(f"{location} references claim {claim!r} outside outlet {outlet!r}")
        if edge["source"] == edge["target"]:
            raise ValueError(f"{location} must connect different outlets")
        topic = edge.get(topic_field)
        if topic_field == "framing_dimension_id" or topic is not None:
            if not isinstance(topic, str) or topic not in topics:
                raise ValueError(f"{location} references unknown {topic_field} {topic!r}")


def validate(data):
    require_object(data, "Graph data")
    event = require_object(data.get("event"), "event")
    require_string(event, "label", "event")
    topics = by_id(data.get("topics", []), "topics")
    nodes = by_id(data.get("nodes"), "nodes")
    if len(nodes) > 10:
        raise ValueError("The graph renderer supports up to 10 outlets")
    claim_outlets = {}
    for node_id, node in nodes.items():
        require_string(node, "label", f"node {node_id!r}")
        for claim_id in by_id(node.get("claims", []), f"claims for {node_id!r}"):
            if claim_id in claim_outlets:
                raise ValueError(f"Duplicate claim ID {claim_id!r}")
            claim_outlets[claim_id] = node_id
    validate_edges(data.get("edges"), "edges", claim_outlets, topics, "topic")
    framing = data.get("framing_network")
    if framing is not None:
        require_object(framing, "framing_network")
        dimensions = by_id(framing.get("framing_topics"), "framing_topics", "framing_dimension_id")
        validate_edges(framing.get("edges"), "framing edges", claim_outlets, dimensions, "framing_dimension_id")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def render_template(template_path, data, **substitutions):
    # Preserve the JSON values while preventing text in a claim from closing the script tag.
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False)
    payload = payload.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    substitutions.update(
        DATA=payload,
        LAYOUT=LAYOUT_SCRIPT.read_text(encoding="utf-8"),
        SCRIPT=template_path.with_suffix(".js").read_text(encoding="utf-8"),
    )
    template = template_path.read_text(encoding="utf-8")
    return re.sub(r"\{\{([A-Z]+)\}\}", lambda match: substitutions[match[1]], template)


def write_html(output, page):
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(page)
        if output.exists():
            temporary.chmod(S_IMODE(output.stat().st_mode))
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
