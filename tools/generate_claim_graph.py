#!/usr/bin/env python3
"""Generate a complete event-day page from a DNIPRO claim_graph.json file."""

import argparse
import html
from pathlib import Path

from graph_build import read_json, render_template, validate, write_html


EVENT_TEMPLATE = Path(__file__).resolve().with_name("claim-graph") / "page.html"


def generate_page(data):
    validate(data)
    event = data["event"]
    label = event["label"]
    date = str(event.get("date") or "")
    title = f"{date} · {label}" if date else label
    return render_template(
        EVENT_TEMPLATE, data,
        TITLE=html.escape(title),
        EVENTLABEL=html.escape(label),
        EVENTDATE=html.escape(date),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("json", type=Path, help="Path to the DNIPRO JSON file")
    parser.add_argument("-o", "--output", type=Path, help="HTML output path")
    args = parser.parse_args()
    output = args.output or args.json.with_suffix(".html")
    if args.json.resolve() == output.resolve():
        parser.error("Choose an HTML output path different from the input JSON")

    try:
        write_html(output, generate_page(read_json(args.json)))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")

    print(output)


if __name__ == "__main__":
    main()
