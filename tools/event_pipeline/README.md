# DNIPRO event-day pipeline

The pipeline reads the combined `rehydrated_articles.parquet` locally and generates event pages with a claim network and a framing / lensing network. The corpus covers February 1, 2022 through August 31, 2024. The bundled briefs cover the 123 additional dates selected for the expansion.

## Setup

Run commands from the graph repository. Use the DNIPRO rehydration Python environment if it already has PyArrow. The commands below set up a separate environment with Python 3.12.

```sh
python3 -m venv ../dnipro-graph-env
source ../dnipro-graph-env/bin/activate
python -m pip install -r tools/event_pipeline/requirements.txt
```

Pass `--corpus` before the subcommand when the Parquet is outside the standard workspace path. The default is `../rehydration/dnipro-codebase/output/consolidated/rehydrated_articles.parquet`. The file needs `article_id`, `publication_date` (ISO date as text), `source`, `source_country`, `title`, `url`, `language`, `text`, and `outcome`. The pipeline uses rows marked `ok_live` or `ok_archive`.

## Generate a draft preview

```sh
python tools/run_event_pipeline.py --corpus /path/to/rehydrated_articles.parquet \
  draft --out ../dnipro-draft-review
```

Use a new output directory outside the website checkout. Open `site/index.html` inside it. The preview includes existing pages and generated draft pages with at least one claim or framing connection. Use `--include-empty` to include drafts where both networks are empty. The run report and CSV files account for all processed dates and all ten outlet choices per date, including excluded articles. The selection JSONs under `selections/` work with the review commands below.

The automated pass uses original-language excerpts with source line locators and proposes neutral comparisons. Review the claims, attribution, and framing judgments before publication. Keep the Parquet, annotation packets, and local review outputs outside the website repository.

### Choose events

With no `--briefs` option, `draft` uses the bundled [event briefs](briefs) and skips dates already indexed. To reproduce the expansion, pass `--website` before `draft` and point it at the site snapshot with the original 15 index entries. To choose other events, use `coverage` to find dates with articles from all ten outlets, `headlines` to find stories that multiple outlets covered, and `candidates` to narrow the search for one date. `coverage` counts the original Parquet dates. Article selection uses publisher URL dates to resolve known day/month transpositions and records the original dates in the audit.

```sh
python tools/run_event_pipeline.py coverage --out ../dnipro-coverage.json
python tools/run_event_pipeline.py headlines --date 2022-03-09 --out ../dnipro-headlines.json
python tools/run_event_pipeline.py candidates 2022-03-09 \
  --term 'maternity hospital' --term 'роддом' --out ../dnipro-candidates.json
```

For custom events or a subset of the bundled run, pass `draft --briefs path/to/briefs.json --out ../dnipro-custom-review`. The JSON maps dates to event briefs. The sample below describes the Mariupol hospital strike.

```json
{
  "2022-03-09": {
    "title": "Strike on Mariupol maternity hospital",
    "significance": "Accounts focus on harm to patients, medical workers and other civilians.",
    "aliases": ["maternity hospital", "children's hospital", "роддом*", "Мариупол*"],
    "context_aliases": ["civilian evacuation", "siege", "гуманитарн*"]
  }
}
```

Aliases identify the event and context aliases identify related coverage. A trailing `*` after a prefix of four or more characters matches word endings such as inflections. Use `--briefs` more than once to combine files with distinct dates.

## Review and stage edited graphs

```sh
python tools/run_event_pipeline.py packet ../dnipro-draft-review/selections/2022-03-09.json \
  --out ../dnipro-2022-03-09-packet.private.json
python tools/run_event_pipeline.py validate ../dnipro-draft-review/selections/2022-03-09.json \
  ../dnipro-reviewed/claim_graph.json
python tools/run_event_pipeline.py stage ../dnipro-reviewed/manifest.json \
  --out ../dnipro-reviewed-site
```

The packet contains the saved text of the selected articles. Use the [annotation protocol](ANNOTATION.md) to review the event scope, quotations, and proposed edges. Give the final graph a reviewed `method.annotation_status` and clear `method.draft` when its editorial review is complete.

Each selection JSON has `date`, `title`, `significance`, and an `articles` array of ten entries. Each entry gives an `article_id`, a `relevance` value of `direct`, `related`, or `excluded`, and a `reason`.

The review manifest is an array of objects with `selection`, `graph`, and `reviewer`. Paths are relative to the manifest. The validator checks article IDs, dates, outlet accounting, text hashes, excerpts, evidence locators, and edge endpoints. Staging builds a separate site preview with the existing and newly reviewed dates.
