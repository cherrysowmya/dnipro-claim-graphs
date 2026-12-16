"""Run the corpus-only DNIPRO event drafts and build a separate site preview."""

from collections import Counter
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from event_pipeline import corpus, review, site
from event_pipeline.annotate import build_graph, choose_passage, event_coordinates
from event_pipeline.candidate_dates import selected_verified_articles
from event_pipeline.select_articles import as_choice, rank_events
from graph_build import read_json, require_object, require_string, write_html


BRIEFS = Path(__file__).with_name("briefs")
BUNDLED_BRIEFS = ("events-2022.tsv", "events-2022-late.tsv", "events-2023-2024.json")


def definitions(briefs):
    events = {}
    paths = briefs or [BRIEFS / name for name in BUNDLED_BRIEFS]
    for path in paths:
        if path.suffix == ".json":
            entries = require_object(read_json(path), str(path)).items()
        elif path.suffix == ".tsv":
            with path.open(encoding="utf-8", newline="") as stream:
                entries = [
                    (day, {
                        "title": title, "significance": significance,
                        "aliases": aliases.split(";"), "context_aliases": context.split(";"),
                    })
                    for day, title, significance, aliases, context in csv.reader(stream, delimiter="|")
                ]
        else:
            raise ValueError(f"Expected a JSON or TSV event brief: {path}")
        for day, entry in entries:
            corpus.event_day(day)
            if day in events:
                raise ValueError(f"Duplicate event brief for {day}")
            require_object(entry, f"Event brief for {day}")
            require_string(entry, "title", f"Event brief for {day}")
            require_string(entry, "significance", f"Event brief for {day}")
            if "date" in entry and entry["date"] != day:
                raise ValueError(f"Event date in brief differs from its key: {day}")
            for field in ("aliases", "context_aliases"):
                values = entry.get(field, [])
                if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                    raise ValueError(f"{day}: {field} must be a list of strings")
            events[day] = entry
    if not events:
        raise ValueError("Supply at least one event brief")
    return dict(sorted(events.items()))


def write_json(path, data):
    write_html(path, json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def verify_index(preview, original, drafts):
    _, _, rows = site._read_index(preview)
    if set(rows) != original | set(drafts):
        raise ValueError("Preview index dates differ from the event set")
    for day, row in rows.items():
        if any(not (preview / link).is_file() for link in (row.page, row.data)):
            raise ValueError(f"Staged link is missing for {day}")
        if day in drafts and json.loads((preview / row.data).read_text(encoding="utf-8")) != drafts[day]:
            raise ValueError(f"Staged JSON differs from the validated graph for {day}")


def choose_evidence(selection, diagnostics, found, terms, context):
    day = selection["date"]
    coordinates = event_coordinates(selection, terms, context)

    def choice_for(candidates):
        for candidate in candidates:
            choice = as_choice(candidate)
            if choice["relevance"] == "excluded":
                break
            if choose_passage(found[day, choice["article_id"]], choice, coordinates) is not None:
                return choice
        fallback = as_choice(candidates[0])
        if fallback["relevance"] != "excluded":
            fallback["relevance"] = "excluded"
            fallback["reason"] += " The draft extractor found no usable event passage in the shortlisted articles."
        return fallback

    choices = [choice_for(diagnostics["outlets"][source]) for source in corpus.OUTLETS]
    return {**selection, "articles": choices}


def run(corpus_path, website, output, briefs=None, *, include_empty=False):
    website = website.resolve()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new output directory. Already exists: {output}")
    output = output.resolve()
    if output == website or website in output.parents:
        raise ValueError("Write the draft preview and review files outside the website checkout")
    events = definitions(briefs)
    original = site.indexed_dates(website)
    existing = set(events) & original
    if existing:
        if briefs:
            raise ValueError("Custom event briefs include dates already indexed: " + ", ".join(sorted(existing)))
        events = {day: entry for day, entry in events.items() if day not in original}
    if not events:
        raise ValueError("All bundled event dates are already indexed")

    print(f"Ranking same-day articles for {len(events)} events", flush=True)
    ranked = rank_events(events, corpus_path, top=5)
    shortlists = [{
        "date": day,
        "articles": [entry for outlet in diagnostics["outlets"].values() for entry in outlet],
    } for day, (_, diagnostics) in ranked.items()]
    found = selected_verified_articles(corpus_path, shortlists)
    print(f"Preparing evidence and graphs from {len(found)} shortlisted articles", flush=True)
    graphs, reviews, selections = {}, {}, {}
    totals = Counter()
    for day, (selection, diagnostics) in ranked.items():
        terms = events[day]["aliases"]
        context = events[day].get("context_aliases", [])
        selection = choose_evidence(selection, diagnostics, found, terms, context)
        review.read_selection(selection, original)
        selected = review.bind_articles(selection, found)
        try:
            graph = build_graph(selection, selected, terms=terms, context_terms=context)
            graph["method"]["draft"] = True
            review.validate_graph(graph, selection, selected)
        except ValueError as error:
            raise ValueError(f"{day}: {error}") from error
        directness = Counter(choice["relevance"] for choice, _ in selected.values())
        summaries = {
            "date": day, "event": selection["title"], "outlets": len(selected),
            **{key: directness[key] for key in ("direct", "related", "excluded")},
            "claims": sum(len(node["claims"]) for node in graph["nodes"]),
            "claim_connections": len(graph["edges"]),
            "framing_connections": len(graph["framing_network"]["edges"]),
        }
        if include_empty or (graph["edges"] and graph["framing_network"]["edges"]):
            graphs[day] = graph
        selections[day] = selection
        reviews[day] = {
            "summary": summaries,
            "selection": [
                {
                    "outlet": source, **choice, "title": article["title"], "url": article["url"],
                    "publication_date": article["publication_date"],
                    "corpus_publication_date": article.get("corpus_publication_date", article["publication_date"]),
                    "publisher_publication_date": article.get("publisher_publication_date"),
                    "publication_date_issue": article.get("publication_date_issue", {}).get("kind"),
                }
                for source, (choice, article) in selected.items()
            ],
            "ranked_candidates": diagnostics,
        }
        totals.update({key: value for key, value in summaries.items() if type(value) is int})

    preview_summary = {
        "index_days": len(original) + len(graphs),
        "draft_days": len(graphs),
        "omitted_dates": sorted(set(events) - set(graphs)),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".event-drafts-", dir=output.parent) as scratch:
        staging = Path(scratch) / "result"
        preview = staging / "site"
        site.stage_site(website, preview, graphs.values(), draft=True)
        verify_index(preview, original, graphs)
        summary_rows = [entry["summary"] for entry in reviews.values()]
        report = {
            "status": "Drafts generated and structurally validated. Editorial review pending.",
            "new_days": len(events), "existing_days": len(original), "local_preview": preview_summary,
            "days_by_year": dict(sorted(Counter(day[:4] for day in events).items())),
            **totals,
            "selected_article_date_issues": dict(sorted(Counter(
                article["publication_date_issue"]
                for entry in reviews.values()
                for article in entry["selection"]
                if article["publication_date_issue"]
            ).items())),
            "days_with_both_networks_connected": sum(
                bool(row["claim_connections"] and row["framing_connections"]) for row in summary_rows
            ),
            "days_without_claim_connections": [row["date"] for row in summary_rows if not row["claim_connections"]],
            "days_without_framing_connections": [row["date"] for row in summary_rows if not row["framing_connections"]],
            "days": summary_rows,
        }
        write_json(staging / "run-report.json", report)
        write_json(staging / "article-selections.json", reviews)
        for day, selection in selections.items():
            write_json(staging / "selections" / f"{day}.json", selection)
        with (staging / "review-queue.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=summary_rows[0].keys())
            writer.writeheader()
            writer.writerows(summary_rows)
        with (staging / "selected-articles.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[
                "date", "event", "outlet", "article_id", "relevance", "title", "url", "reason",
                "publication_date", "corpus_publication_date", "publisher_publication_date", "publication_date_issue",
            ])
            writer.writeheader()
            for day, entry in reviews.items():
                for choice in entry["selection"]:
                    writer.writerow({"date": day, "event": entry["summary"]["event"], **choice})
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Output location already exists: {output}")
        staging.rename(output)
    overview = {
        key: len(value) if isinstance(value, list) else value
        for key, value in report.items()
        if key != "days"
    }
    overview["local_preview"] = {**preview_summary, "omitted_dates": len(preview_summary["omitted_dates"])}
    print(json.dumps(overview, ensure_ascii=False, indent=2))
    print(output / "site" / "index.html")
