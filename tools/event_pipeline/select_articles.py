"""Rank saved DNIPRO articles against a dated event brief."""

from collections.abc import Mapping
from dataclasses import dataclass
from heapq import heappush, heapreplace
import re
import unicodedata

from event_pipeline import corpus, review
from event_pipeline.candidate_dates import iter_verified_articles


WORDS = re.compile(r"[^\W_]+", re.UNICODE)
TERM_WORDS = re.compile(r"[^\W_]+\*?", re.UNICODE)
WAR_TERMS = re.compile(
    r"\b(?:ukrain\w*|russia\w*|kyiv|kiev|donbas\w*|украин\w*|росси\w*|киев\w*|донбасс\w*)\b"
)


def folded(value):
    return unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")


def searchable(value):
    return " ".join(WORDS.findall(folded(value)))


@dataclass(frozen=True)
class Term:
    label: str
    expression: object
    words: int


def compile_terms(values):
    if isinstance(values, str):
        raise ValueError("Event aliases must be lists of strings")
    terms = {}
    for value in values:
        if not isinstance(value, str):
            raise ValueError("Each event alias must be a string")
        tokens = TERM_WORDS.findall(folded(value))
        if not tokens:
            continue
        tokens = [token if len(token.rstrip("*")) >= 4 else token.rstrip("*") for token in tokens]
        pieces = [re.escape(token.rstrip("*")) + (r"\w*" if token.endswith("*") else "") for token in tokens]
        expression = r"\b" + " ".join(pieces) + r"\b"
        terms.setdefault(expression, Term(value, re.compile(expression), len(tokens)))
    # Prefer the most specific span when aliases overlap in the same passage.
    return sorted(terms.values(), key=lambda term: (-term.words, -len(term.label), term.label))


def hits(text, terms):
    found = []
    positions = []
    for term in terms:
        for match in term.expression.finditer(text):
            start, stop = match.span()
            if any(a < stop and start < b for a, b in positions):
                continue
            positions.append((start, stop))
            found.append(term)
            break
    return found


def compile_event(definition):
    aliases = compile_terms(definition.get("aliases", []))
    if not aliases:
        raise ValueError(f"{definition['date']} needs at least one event alias")
    context = compile_terms(definition.get("context_aliases", []))
    alias_patterns = {term.expression.pattern for term in aliases}
    return aliases, [term for term in context if term.expression.pattern not in alias_patterns]


def unique_terms(*matches):
    return list(dict.fromkeys(term for found in matches for term in found))


def strength(terms):
    return sum(1 + min(term.words - 1, 3) * 0.3 for term in terms[:4])


def evaluate_article(article, aliases, context):
    title = searchable(article["title"])
    text = searchable(article["text"])
    # Limit opening emphasis by words even when saved HTML flattens paragraphs.
    beginning = " ".join(text.split(maxsplit=220)[:220])
    title_aliases = hits(title, aliases)
    lead_aliases = hits(beginning, aliases)
    body_aliases = hits(text, aliases)
    title_context = hits(title, context)
    lead_context = hits(beginning, context)
    body_context = hits(text, context)
    prominent = unique_terms(title_aliases, lead_aliases)
    prominent_context = unique_terms(title_context, lead_context)
    relevance = "excluded"
    if (title_aliases and body_aliases) or (lead_aliases and (len(prominent) >= 2 or prominent_context)):
        relevance = "direct"
    elif prominent or (body_aliases and body_context) or len(prominent_context) >= 2:
        relevance = "related"
    score = (
        10 * strength(title_aliases) + 6 * strength(lead_aliases) + 2 * strength(body_aliases)
        + 3 * strength(title_context) + 2 * strength(lead_context) + strength(body_context)
    )
    # Broad geographic overlap can break ties for excluded candidates only.
    conflict_overlap = int(bool(WAR_TERMS.search(title))) + int(bool(WAR_TERMS.search(beginning)))
    notes = {
        "article_id": article["article_id"],
        "title": article["title"],
        "url": article["url"],
        "publication_date": article["publication_date"],
        "relevance": relevance,
        "score": round(score, 2),
        "headline_aliases": [term.label for term in title_aliases],
        "opening_aliases": [term.label for term in lead_aliases],
        "article_aliases": [term.label for term in body_aliases],
        "headline_context": [term.label for term in title_context],
        "opening_context": [term.label for term in lead_context],
        "article_context": [term.label for term in body_context],
    }
    for field in ("corpus_publication_date", "publisher_publication_date", "publication_date_issue"):
        if field in article:
            notes[field] = article[field]
    date_conflict = notes.get("publication_date_issue", {}).get("kind") == "other_mismatch"
    if date_conflict:
        notes["relevance"] = "excluded"
    key = (not date_conflict, {"excluded": 0, "related": 1, "direct": 2}[relevance],
           score, conflict_overlap, article["article_id"])
    return key, notes


def as_choice(notes):
    relevance = notes["relevance"]
    alias_matches = [*notes["headline_aliases"], *notes["opening_aliases"], *notes["article_aliases"]]
    context_matches = [*notes["headline_context"], *notes["opening_context"], *notes["article_context"]]
    labels = list(dict.fromkeys([*alias_matches, *context_matches]))[:3]
    terms = ", ".join(f'“{term}”' for term in labels)
    if notes.get("publication_date_issue", {}).get("kind") == "other_mismatch":
        reason = (
            f"The corpus lists {notes['corpus_publication_date']} as the publication date, "
            f"and the publisher URL gives {notes['publisher_publication_date']}. "
            "The date conflict remains unresolved."
        )
    elif relevance == "direct":
        reason = f"The article discusses the event in its headline or opening. Relevant matches include {terms}."
    elif relevance == "related":
        reason = f"The article provides adjacent coverage through {terms}. Its emphasis may differ from the selected event."
    elif terms:
        reason = f"The closest available article overlaps on {terms}, with insufficient evidence to connect it to this event."
    else:
        reason = "The closest available same-day coverage from this outlet did not substantively address the selected event."
    return {"article_id": notes["article_id"], "relevance": relevance, "reason": reason}


class DayRanking:
    def __init__(self, definition, top=3):
        if top < 1:
            raise ValueError("top must be at least one")
        self.definition = definition
        self.day = corpus.event_day(definition["date"])
        self.aliases, self.context = compile_event(definition)
        self.top = top
        self.candidates = {source: [] for source in corpus.OUTLETS}
        self.counts = dict.fromkeys(corpus.OUTLETS, 0)

    def consider(self, article):
        if article["publication_date"] != self.day:
            return
        source = article["source"]
        key, notes = evaluate_article(article, self.aliases, self.context)
        heap = self.candidates[source]
        self.counts[source] += 1
        entry = key, self.counts[source], notes
        if len(heap) < self.top:
            heappush(heap, entry)
        elif entry[0] > heap[0][0]:
            heapreplace(heap, entry)

    def result(self):
        missing = [source for source, found in self.candidates.items() if not found]
        if missing:
            raise ValueError(f"{self.day} has no usable same-day articles for {', '.join(missing)}")
        shortlist = {source: [entry[2] for entry in sorted(heap, reverse=True)] for source, heap in self.candidates.items()}
        selection = {key: self.definition[key] for key in ("date", "title", "significance")}
        selection["articles"] = [as_choice(shortlist[source][0]) for source in corpus.OUTLETS]
        review.read_selection(selection, set())
        diagnostics = {"date": self.day, "candidate_counts": self.counts, "outlets": shortlist}
        return selection, diagnostics


def rank_events(definitions, corpus_path, top=3):
    """Scan the requested dates in one Parquet pass and retain only top choices."""
    if isinstance(definitions, Mapping):
        definitions = [{"date": day, **definition} for day, definition in definitions.items()]
    rankings = {}
    for definition in definitions:
        day = definition["date"]
        if day in rankings:
            raise ValueError(f"Repeated event definition for {day}")
        rankings[day] = DayRanking(definition, top)
    if not rankings:
        return {}
    for article in iter_verified_articles(corpus_path, days=rankings):
        rankings[article["publication_date"]].consider(article)
    return {day: ranking.result() for day, ranking in rankings.items()}
