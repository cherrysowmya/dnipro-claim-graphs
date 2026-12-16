"""Flag conflicts between corpus dates and publication dates in publisher URLs."""

from datetime import date
import re
from urllib.parse import urlsplit

from event_pipeline import corpus


PUBLISHER_PATHS = {
    "chinadaily.com.cn": re.compile(r"^/a/(20[0-9]{2})([0-9]{2})/([0-9]{2})/"),
    "cnn.com": re.compile(r"^/(20[0-9]{2})/([0-9]{2})/([0-9]{2})/"),
    "eurointegration.com.ua": re.compile(r"^/(?:eng/)?(?:news|articles)/(20[0-9]{2})/([0-9]{1,2})/([0-9]{1,2})/"),
    "iz.ru": re.compile(r"^/[0-9]+/(20[0-9]{2})-([0-9]{2})-([0-9]{2})/"),
    "sputniknews.com": re.compile(r"^/(20[0-9]{2})([0-9]{2})([0-9]{2})/"),
}


def candidate_date_issue(article):
    """Distinguish known day/month reversal from other URL date disagreements."""
    try:
        url = urlsplit(article["url"])
        corpus_date = date.fromisoformat(article["publication_date"])
    except ValueError:
        return None
    host = (url.hostname or "").removeprefix("www.")
    pattern = PUBLISHER_PATHS.get(host)
    if not pattern or not (match := pattern.match(url.path)):
        return None
    try:
        url_date = date(*(int(component) for component in match.groups()))
    except ValueError:
        return None
    if url_date == corpus_date:
        return None
    swapped = (url_date.year, url_date.day, url_date.month) == (
        corpus_date.year, corpus_date.month, corpus_date.day,
    )
    return {
        "url_date": url_date.isoformat(),
        "kind": "swapped_day_month" if swapped else "other_mismatch",
    }


def inverse_date_fields(day):
    value = date.fromisoformat(day)
    if value.day > 12 or value.day == value.month:
        return None
    return value.replace(month=value.day, day=value.month).isoformat()


def iter_verified_articles(path, days, article_ids=None):
    """Yield the requested days, resolving confirmed transpositions within the Parquet."""
    requested = set(days)
    inverse_days = {inverse for day in requested if (inverse := inverse_date_fields(day))}
    for article in corpus.iter_articles(path, requested | inverse_days, article_ids):
        issue = candidate_date_issue(article)
        if issue:
            article["corpus_publication_date"] = article["publication_date"]
            article["publisher_publication_date"] = issue["url_date"]
            article["publication_date_issue"] = issue
            if issue["kind"] == "swapped_day_month":
                article["publication_date"] = issue["url_date"]
        if article["publication_date"] in requested:
            yield article


def selected_verified_articles(path, selections):
    days = {selection["date"] for selection in selections}
    article_ids = {choice["article_id"] for selection in selections for choice in selection["articles"]}
    found = {}
    for article in iter_verified_articles(path, days, article_ids):
        key = article["publication_date"], article["article_id"]
        if key in found:
            raise ValueError(f"Article {key[1]} is duplicated in the corpus for {key[0]}")
        found[key] = article
    return found
