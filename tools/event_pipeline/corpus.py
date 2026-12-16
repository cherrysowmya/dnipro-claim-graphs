"""Read candidate articles from the local consolidated DNIPRO corpus."""

from datetime import date
from hashlib import sha256
import re
import unicodedata


FIRST_DAY = "2022-02-01"
LAST_DAY = "2024-08-31"
OUTLETS = (
    "censor", "china_daily", "cnn", "europeanpravda", "ft", "global_times",
    "izvestia", "kyivpost", "sputnik", "tass",
)
ARTICLE_COLUMNS = [
    "article_id", "publication_date", "source", "source_country", "title", "url", "language", "text",
]


def event_day(value):
    try:
        parsed = date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise ValueError("Event date must be in YYYY-MM-DD format") from None
    if parsed != value or not FIRST_DAY <= parsed <= LAST_DAY:
        raise ValueError(f"Event date must be between {FIRST_DAY} and {LAST_DAY} in YYYY-MM-DD format")
    return parsed


def iter_articles(path, days=None, article_ids=None):
    # Import only when a command needs Parquet. The website generator has no Arrow dependency.
    import pyarrow.dataset as ds

    dataset = ds.dataset(str(path), format="parquet")
    requested_columns = set(ARTICLE_COLUMNS) | {"outcome"}
    if missing := requested_columns - set(dataset.schema.names):
        raise ValueError("Consolidated Parquet is missing: " + ", ".join(sorted(missing)))
    eligible = (
        ds.field("publication_date") >= FIRST_DAY
    ) & (ds.field("publication_date") <= LAST_DAY)
    eligible &= ds.field("outcome").isin(["ok_live", "ok_archive"])
    eligible &= ds.field("source").isin(OUTLETS)
    if days is not None:
        eligible &= ds.field("publication_date").isin(sorted(days))
    if article_ids is not None:
        eligible &= ds.field("article_id").isin(sorted(article_ids))
    for batch in dataset.to_batches(columns=ARTICLE_COLUMNS, filter=eligible, batch_size=2048):
        for row in batch.to_pylist():
            if all((row[field] or "").strip() for field in ("article_id", "text", "title", "url", "language")):
                yield row


def coverage(path, existing):
    dates = {}
    for article in iter_articles(path):
        day = article["publication_date"]
        if day not in existing:
            counts = dates.setdefault(day, dict.fromkeys(OUTLETS, 0))
            counts[article["source"]] += 1
    days = [
        {
            "date": day,
            "eligible": all(counts.values()),
            "article_counts": counts,
            "missing_outlets": [source for source, count in counts.items() if count == 0],
        }
        for day, counts in sorted(dates.items())
    ]
    return {"eligible_days": sum(day["eligible"] for day in days), "days": days}


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def candidates(articles, day, terms, limit):
    aliases = list(dict.fromkeys(normalized(term) for term in terms if normalized(term)))
    expressions = {term: re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)") for term in aliases}
    by_outlet = {source: [] for source in OUTLETS}
    for article in articles:
        title = normalized(article["title"])
        body = normalized(article["text"])
        headline_hits = [term for term, pattern in expressions.items() if pattern.search(title)]
        hits = [term for term, pattern in expressions.items() if pattern.search(body)]
        score = 4 * len(headline_hits) + len(hits)
        candidate = {key: article[key] for key in ARTICLE_COLUMNS if key != "text"}
        candidate.update(score=score, headline_matches=headline_hits, text_matches=hits)
        for key in ("corpus_publication_date", "publisher_publication_date", "publication_date_issue"):
            if key in article:
                candidate[key] = article[key]
        by_outlet[article["source"]].append(candidate)
    return {
        "date": day,
        "terms": aliases,
        "candidate_counts": {source: len(found) for source, found in by_outlet.items()},
        "candidates": {
            source: sorted(found, key=lambda row: (-row["score"], row["title"].casefold(), row["article_id"]))[:limit]
            for source, found in by_outlet.items()
        },
    }


def paragraphs(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def text_hash(text):
    return sha256(text.encode("utf-8")).hexdigest()
