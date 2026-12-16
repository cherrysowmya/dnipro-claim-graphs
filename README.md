# DNIPRO article claim graphs

Interactive comparisons of news coverage for 123 selected days, including 108 automated drafts.

[Open the website](https://cherrysowmya.github.io/dnipro-claim-graphs/)

The landing page is `index.html`. Each dated folder contains its interactive graph and downloadable claim data. The graphs include attributed claims, supporting passages and proposed relationships for human review.

GitHub Pages serves the root of the `main` branch. The site uses static HTML and JSON with no build step.

## Generate event-day drafts from Parquet

Run the pipeline with a local copy of the combined `rehydrated_articles.parquet` and a Python environment with PyArrow.

```sh
python tools/run_event_pipeline.py --corpus /path/to/rehydrated_articles.parquet \
  draft --out ../dnipro-draft-review
```

Open `../dnipro-draft-review/site/index.html` to review the resulting event pages. The pipeline includes 123 event briefs for the expansion, ranks articles from all ten outlets, and records the evidence and exclusions. The preview includes draft events with at least one connection across the two networks. The corpus and review files stay local. [Pipeline setup and review workflow](tools/event_pipeline/README.md)

## Generate an event-day page

From this repository, run the generator with Python 3 and a DNIPRO claim graph JSON file.

```sh
python3 tools/generate_claim_graph.py path/to/claim_graph.json -o path/to/claim-graph.html
```

Omit `-o` to write an HTML file next to the JSON with the same base name. Open the HTML locally or add it to the appropriate event folder on the site.

For example, generate the May 25, 2022 event into a local file.

```sh
python3 tools/generate_claim_graph.py contradiction_graph_20220525/claim_graph.json \
  -o /tmp/sievierodonetsk-claim-graph.html
```

The output includes the event title, date, counts, claim network, comparison list, claim index, and scope and attribution. When the JSON supplies a framing network, the page also includes the framing view and its topic picker. The details panel shows article links, attributed claims, and evidence. It sits beside the graph in landscape.

The HTML embeds the data and scripts. It uses the approved layouts for 1–10 outlets. An edge badge gives the number of comparisons grouped by outlet pair, relation and direction.

To run the website generator separately, keep `tools/generate_claim_graph.py`, `tools/graph_build.py`, and the three files in `tools/claim-graph/` together.
