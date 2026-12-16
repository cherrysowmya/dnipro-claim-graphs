"""Validate selections and research annotations against saved articles."""

from event_pipeline.corpus import OUTLETS, event_day, paragraphs, text_hash
from graph_build import by_id, records, require_object, require_string, validate


def read_selection(data, existing):
    selection = require_object(data, "Selection")
    day = event_day(selection.get("date"))
    if day in existing:
        raise ValueError(f"{day} is already indexed")
    require_string(selection, "title", "selection")
    require_string(selection, "significance", "selection")
    choices = by_id(selection.get("articles"), "selection.articles", "article_id")
    if len(choices) != len(OUTLETS):
        raise ValueError(f"{day} requires exactly {len(OUTLETS)} distinct article IDs")
    for choice in choices.values():
        relevance = require_string(choice, "relevance", "selection article")
        if relevance not in {"direct", "related", "excluded"}:
            raise ValueError(f"Unknown relevance: {relevance!r}")
        require_string(choice, "reason", "selection article")
    return selection


def bind_articles(selection, found):
    selected = {}
    day = selection["date"]
    for choice in selection["articles"]:
        article_id = choice["article_id"]
        article = found.get((day, article_id))
        if article is None:
            raise ValueError(f"Article {article_id!r} has no usable corpus row dated {day}")
        source = article["source"]
        if source in selected:
            raise ValueError(f"{day} selects more than one article from {source}")
        selected[source] = (choice, article)
    return selected


def article_identity(article):
    return {
        "id": article["article_id"],
        "title": article["title"],
        "url": article["url"],
        "publication_date": article["publication_date"],
        "text_sha256": text_hash(article["text"]),
    }


def annotation_packet(selection, selected):
    articles = []
    for source in OUTLETS:
        choice, article = selected[source]
        articles.append({
            "source": source,
            "country": article["source_country"],
            "language": article["language"],
            "article": article_identity(article),
            "relevance": choice["relevance"],
            "reason": choice["reason"],
            **{
                field: article[field]
                for field in ("corpus_publication_date", "publisher_publication_date", "publication_date_issue")
                if field in article
            },
            "lines": [
                {"number": number, "text": line}
                for number, line in enumerate(paragraphs(article["text"]), start=1)
            ],
        })
    return {**selection, "articles": articles}


def validate_claim(claim, article, lines, topics):
    label = f"claim {claim['id']}"
    require_string(claim, "text", label)
    kind = require_object(claim.get("kind"), f"{label}.kind")
    require_string(kind, "label", f"{label}.kind")
    people = records(claim.get("claimants"), f"{label}.claimants")
    if not people:
        raise ValueError(f"{label} needs an attributed source")
    for person in people:
        require_string(person, "name", f"{label}.claimants entry")
    topic_ids = claim.get("topics")
    if not isinstance(topic_ids, list) or any(not isinstance(key, str) or key not in topics for key in topic_ids):
        raise ValueError(f"{label} has invalid topic IDs")
    evidence = require_object(claim.get("evidence"), f"{label}.evidence")
    if evidence.get("language") != article["language"]:
        raise ValueError(f"{label} evidence language differs from the article")
    numbers = evidence.get("paragraphs")
    if (not isinstance(numbers, list) or not numbers
            or any(type(number) is not int or not 1 <= number <= len(lines) for number in numbers)):
        raise ValueError(f"{label} has invalid source line numbers")
    # Check continuous excerpts and preserve the original spelling and punctuation.
    quote = require_string(evidence, "quote", f"{label}.evidence")
    cited = []
    for number in sorted(set(numbers)):
        if cited and number != cited[-1][-1] + 1:
            cited.append([])
        if not cited:
            cited.append([])
        cited[-1].append(number)
    passages = [" ".join(" ".join(lines[number - 1] for number in run).split()) for run in cited]
    for excerpt in [quote, evidence.get("supporting_sentence")]:
        if excerpt and (not isinstance(excerpt, str) or not any(" ".join(excerpt.split()) in p for p in passages)):
            raise ValueError(f"{label} evidence does not match the cited lines")


def validate_comparisons(edges, method, framing):
    network = "framing" if framing else "claim"
    topic_key = "framing_dimension_id" if framing else "topic"
    seen = set()
    if not edges:
        require_string(method, f"{network}_edge_note", "method")
    for edge in edges:
        label = f"{network} edge {edge['id']}"
        for field in ("label", "reason", topic_key):
            require_string(edge, field, label)
        if framing:
            for field in ("shared_focus", "source_lens", "target_lens"):
                require_string(edge, field, label)
        directed = edge.get("directed")
        if type(directed) is not bool or edge.get("direction") != ("source_to_target" if directed else "undirected"):
            raise ValueError(f"{label} needs consistent directed and direction fields")
        if edge["relation"] == "neutral" and directed:
            raise ValueError(f"{label} is neutral and must be undirected")
        if edge["relation"] == "supportive" and not directed:
            raise ValueError(f"{label} must point from supporting claim to supported claim")
        pair = (edge["source_claim"], edge["target_claim"])
        if not directed:
            pair = tuple(sorted(pair))
        key = (pair, edge["relation"], edge[topic_key], directed)
        if key in seen:
            raise ValueError(f"{label} repeats the same comparison")
        seen.add(key)


def validate_graph(graph, selection, selected):
    validate(graph)
    event = graph["event"]
    for key, expected in (("date", selection["date"]), ("label", selection["title"])):
        if event.get(key) != expected:
            raise ValueError(f"Graph event {key} differs from its selection")
    for key in ("id", "description"):
        require_string(event, key, "event")
    method = require_object(graph.get("method"), "method")
    require_string(method, "annotation_status", "method")
    framing = require_object(graph.get("framing_network"), "framing_network")
    for topic in graph.get("topics", []):
        require_string(topic, "label", "topic")
    for topic in framing["framing_topics"]:
        require_string(topic, "framing_dimension_label", "framing topic")
    excluded = by_id(graph.get("excluded", []), "excluded", "source")
    nodes = {node["id"]: node for node in graph["nodes"]}
    valid_exclusions = {s for s, (choice, _) in selected.items() if choice["relevance"] == "excluded"}
    if set(excluded) != valid_exclusions or set(nodes) != set(selected) - valid_exclusions:
        raise ValueError("Graph nodes and exclusions must account for all ten selected outlets")
    if not nodes:
        raise ValueError("An event graph needs at least one included article")
    topics = {topic["id"] for topic in graph.get("topics", [])}
    for source, (choice, article) in selected.items():
        if source in excluded:
            if excluded[source].get("article_id") != article["article_id"] or excluded[source].get("reason") != choice["reason"]:
                raise ValueError(f"Exclusion for {source} differs from the selection")
            require_string(excluded[source], "outlet", f"exclusion for {source}")
            continue
        node = nodes[source]
        if node.get("country") != article["source_country"]:
            raise ValueError(f"Outlet country for {source} differs from the corpus")
        if node.get("article") != article_identity(article):
            raise ValueError(f"Article metadata or text hash for {source} differs from the corpus")
        if not node.get("claims"):
            raise ValueError(f"Included outlet {source} needs at least one grounded claim")
        source_lines = paragraphs(article["text"])
        for claim in node["claims"]:
            validate_claim(claim, article, source_lines, topics)
    validate_comparisons(graph["edges"], method, framing=False)
    validate_comparisons(framing["edges"], method, framing=True)
