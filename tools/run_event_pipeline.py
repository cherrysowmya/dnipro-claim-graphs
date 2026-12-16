#!/usr/bin/env python3
"""Select, check, and stage DNIPRO event pages from the local Parquet corpus."""

import argparse
import json
from pathlib import Path

from event_pipeline import corpus, draft, headlines, review, site
from event_pipeline.candidate_dates import iter_verified_articles, selected_verified_articles
from graph_build import read_json, records, require_string, write_html


WEBSITE = Path(__file__).resolve().parents[1]
CORPUS_PATH = (
    WEBSITE.parent / "rehydration/dnipro-codebase/output/consolidated/rehydrated_articles.parquet"
)


def output_json(value, path=None):
    formatted = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if path is None:
        print(formatted, end="")
    else:
        write_html(path, formatted)


def positive_int(value):
    amount = int(value)
    if amount < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return amount


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=CORPUS_PATH, help="Combined rehydrated articles Parquet")
    parser.add_argument("--website", type=Path, default=WEBSITE, help="Website checkout containing index.html")
    commands = parser.add_subparsers(dest="command", required=True)
    coverage = commands.add_parser("coverage", help="List available outlet coverage by unpublished date")
    coverage.add_argument("--out", type=Path)
    candidates = commands.add_parser("candidates", help="Shortlist corpus articles by outlet for one date")
    candidates.add_argument("date")
    candidates.add_argument("--term", action="append", default=[], help="Event alias or search phrase. Repeat as needed.")
    candidates.add_argument("--limit", type=positive_int, default=5)
    candidates.add_argument("--out", type=Path)
    clusters = commands.add_parser("headlines", help="Summarize recurring English headlines across outlets")
    clusters.add_argument("--date", action="append", help="Event date. Repeat for multiple dates. Defaults to eligible unpublished dates.")
    clusters.add_argument("--out", type=Path)
    drafts = commands.add_parser("draft", help="Generate event-day drafts directly from the combined Parquet")
    drafts.add_argument("--briefs", type=Path, action="append", help="Event brief file. Repeat to combine files. Defaults to the bundled briefs.")
    drafts.add_argument("--out", type=Path, required=True, help="New review directory outside the website checkout")
    drafts.add_argument("--include-empty", action="store_true", help="Keep pages with no claim or framing connections in the preview")
    packet = commands.add_parser("packet", help="Write a private evidence packet from a ten-article selection")
    packet.add_argument("selection", type=Path)
    packet.add_argument("--out", type=Path, required=True)
    validate = commands.add_parser("validate", help="Validate a drafted graph against the selection and corpus")
    validate.add_argument("selection", type=Path)
    validate.add_argument("graph", type=Path)
    stage = commands.add_parser("stage", help="Generate a local site preview from reviewed event manifests")
    stage.add_argument("manifest", type=Path)
    stage.add_argument("--out", type=Path, required=True)
    stage.add_argument("--expected-days", type=positive_int)
    return parser


def stage(args, existing):
    manifest = records(read_json(args.manifest), "Review manifest")
    if not manifest:
        raise ValueError("The review manifest is empty")
    if args.expected_days is not None and len(manifest) != args.expected_days:
        raise ValueError(f"Expected {args.expected_days} reviewed events, got {len(manifest)}")
    basedir = args.manifest.resolve().parent
    inputs = []
    for entry in manifest:
        require_string(entry, "reviewer", "review entry")
        selection_path = basedir / require_string(entry, "selection", "review entry")
        graph_path = basedir / require_string(entry, "graph", "review entry")
        inputs.append((review.read_selection(read_json(selection_path), existing), read_json(graph_path)))
    selections = [selection for selection, _ in inputs]
    if len({selection["date"] for selection in selections}) != len(selections):
        raise ValueError("The review manifest contains duplicate event dates")
    found = selected_verified_articles(args.corpus, selections)
    for selection, graph in inputs:
        review.validate_graph(graph, selection, review.bind_articles(selection, found))
    print(site.stage_site(args.website, args.out, (graph for _, graph in inputs)))


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        existing = site.indexed_dates(args.website)
        if args.command == "coverage":
            output_json(corpus.coverage(args.corpus, existing), args.out)
        elif args.command == "candidates":
            day = corpus.event_day(args.date)
            if day in existing:
                raise ValueError(f"{day} is already indexed")
            articles = iter_verified_articles(args.corpus, {day})
            output_json(corpus.candidates(articles, day, args.term, args.limit), args.out)
        elif args.command == "headlines":
            days = {corpus.event_day(day) for day in args.date} if args.date else {
                entry["date"] for entry in corpus.coverage(args.corpus, existing)["days"] if entry["eligible"]
            }
            output_json(headlines.summarize(args.corpus, days), args.out)
        elif args.command == "draft":
            draft.run(args.corpus, args.website, args.out, args.briefs, include_empty=args.include_empty)
        elif args.command == "stage":
            stage(args, existing)
        else:
            selection = review.read_selection(read_json(args.selection), existing)
            found = selected_verified_articles(args.corpus, [selection])
            selected = review.bind_articles(selection, found)
            if args.command == "packet":
                if args.website.resolve() in args.out.resolve().parents:
                    raise ValueError("Write the private evidence packet outside the website checkout")
                output_json(review.annotation_packet(selection, selected), args.out)
            else:
                review.validate_graph(read_json(args.graph), selection, selected)
                print(f"Validated {selection['date']} · {selection['title']}")
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
