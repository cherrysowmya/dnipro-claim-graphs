"""Summarize recurring headlines across outlets to help identify dated events."""

from collections import Counter, defaultdict
from itertools import combinations
from math import log
import re

from event_pipeline.candidate_dates import iter_verified_articles


STOP = set("""
and after against about says said have over amid will they that the from their were with during more not are into has new
latest what how when who could would its been this these for may year had ukrainian ukraine russian russia war one our
live special president minister operation military two but all which now news following than out don
day both mass state full first report claims head official officials troops forces only again records update moscow kyiv
video such there where exclusive attacks people five editorial china chinese world each another expert experts she them
due does don't say tell tells later just never before since must can cannot because opinion did most take
very million billion around past some here's times photos inside under added put country those his her also while
""".split())


def terms(title):
    return {
        word.removesuffix("'s")
        for word in re.findall(r"[a-z0-9][a-z0-9'\-]*", title.casefold())
        if len(word) > 2 and word not in STOP
    }


def cluster_day(articles):
    titles = [(article, terms(article["title"])) for article in articles]
    frequency = Counter(word for _, words in titles for word in words)
    by_pair = defaultdict(list)
    for article, words in titles:
        distinctive = sorted(words, key=lambda word: (frequency[word], word))[:11]
        for pair in combinations(sorted(distinctive), 2):
            by_pair[pair].append(article)

    groups = []
    for pair, articles in by_pair.items():
        representatives = {}
        for article in articles:
            representatives.setdefault(article["source"], article)
        if len(representatives) < 2:
            continue
        rarity = sum(log(1 + len(titles) / (1 + frequency[word])) for word in pair)
        ids = {article["article_id"] for article in articles}
        groups.append((len(representatives) * rarity, pair, representatives, ids))

    chosen = []
    used_ids = []
    for _, pair, representatives, ids in sorted(groups, key=lambda group: (-group[0], group[1])):
        if any(len(ids & previous) / min(len(ids), len(previous)) >= 0.45 for previous in used_ids):
            continue
        used_ids.append(ids)
        chosen.append({"keywords": list(pair), "outlets": len(representatives),
                       "headlines": list(representatives.values())})
        if len(chosen) == 8:
            break
    return chosen


def summarize(path, days):
    headlines = {day: [] for day in sorted(days)}
    for article in iter_verified_articles(path, days):
        if article["language"] == "en" and article.get("publication_date_issue", {}).get("kind") != "other_mismatch":
            headlines[article["publication_date"]].append({
                key: article[key] for key in ("source", "title", "article_id", "url")
            })
    return {day: cluster_day(articles) for day, articles in headlines.items()}
