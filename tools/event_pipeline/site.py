"""Stage approved event graphs beside copies of the existing website pages."""

import html
import json
import re
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable

from generate_claim_graph import generate_page
from graph_build import require_object, require_string, write_html


DAY_TABLE = re.compile(r'(<tbody\b[^>]*\bid="graph-days"[^>]*>)(.*?)(</tbody>)', re.DOTALL)
DAY_ROW = re.compile(r"<tr\b[^>]*>.*?</tr>", re.DOTALL)
ROW_START = re.compile(r"<tr\b[^>]*>\s*<td\b[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*</td>")
DRAFT_NOTICE = (
    '  <p class="scope-note" id="draft-notice">Entries marked Draft contain '
    'automated comparisons and await editorial review.</p>\n'
)


@dataclass(frozen=True)
class IndexRow:
    page: str
    data: str
    markup: str


def _read_index(website: Path) -> tuple[str, re.Match[str], dict[str, IndexRow]]:
    document = (website / "index.html").read_text(encoding="utf-8")
    tables = list(DAY_TABLE.finditer(document))
    if len(tables) != 1:
        raise ValueError('Expected one <tbody id="graph-days"> in the website index')
    table = tables[0]
    content = table[2]
    if DAY_ROW.sub("", content).strip():
        raise ValueError("The graph-days table must contain event rows")
    rows = {}
    for match in DAY_ROW.finditer(content):
        markup = match[0]
        day_cell = ROW_START.match(markup)
        if not day_cell:
            raise ValueError("An existing graph index row has no ISO publication date")
        day = day_cell[1]
        date.fromisoformat(day)
        folder = f"contradiction_graph_{day.replace('-', '')}"
        links = [html.unescape(link) for link in re.findall(r'\bhref="([^"]*)"', markup)]
        expected_data = f"{folder}/claim_graph.json"
        if (len(links) != 2 or links[1] != expected_data
                or not re.fullmatch(rf"{folder}/[\w-]+\.html", links[0])):
            raise ValueError(f"Unexpected graph and JSON links for {day} in the website index")
        if day in rows:
            raise ValueError(f"Duplicate date in the website index: {day}")
        rows[day] = IndexRow(links[0], links[1], markup)
    return document, table, rows


def indexed_dates(website: Path) -> set[str]:
    """Return dates already listed on the website."""
    return set(_read_index(Path(website))[2])


def _row_for_graph(day: str, graph: dict, *, draft: bool = False) -> IndexRow:
    folder = f"contradiction_graph_{day.replace('-', '')}"
    page = f"{folder}/claim-graph.html"
    data = f"{folder}/claim_graph.json"
    event = html.escape(graph["event"]["label"])
    counts = (
        (len(graph["nodes"]), "outlet"),
        (sum(len(node.get("claims", [])) for node in graph["nodes"]), "claim"),
    )
    if draft:
        counts += (
            (len(graph["edges"]), "claim connection"),
            (len(graph["framing_network"]["edges"]), "framing connection"),
        )
    else:
        counts += ((len(graph["edges"]), "comparison"),)
    summary = " · ".join(f"{count} {name}{'s' if count != 1 else ''}" for count, name in counts)
    if draft:
        summary = "Draft · " + summary
    markup = (
        f'<tr><td>{day}</td><td><a href="{page}">{event}</a><span class="counts">{summary}</span>'
        f'</td><td><a class="data" href="{data}">JSON</a></td></tr>'
    )
    return IndexRow(page, data, markup)


def _updated_index(document: str, table: re.Match[str], rows: dict[str, IndexRow], original_count: int) -> str:
    entries = "\n".join(rows[day].markup for day in sorted(rows))
    result = document[:table.start(2)] + f"\n{entries}\n    " + document[table.end(2):]
    for tag in ("title", "h1"):
        original = f"<{tag}>{original_count} days of article claim graphs</{tag}>"
        updated = f"<{tag}>{len(rows)} days of article claim graphs</{tag}>"
        if result.count(original) != 1:
            raise ValueError(f"The website {tag} does not match the existing event count")
        result = result.replace(original, updated, 1)
    return result


def stage_site(website: Path, destination: Path, graphs: Iterable[dict], *, draft: bool = False) -> Path:
    """Generate a standalone preview alongside the pages in the website checkout."""
    website = Path(website).resolve()
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Staging location already exists: {destination}")
    destination = destination.resolve()
    if destination == website or website in destination.parents:
        raise ValueError("Choose a staging directory outside the website checkout")

    document, table, rows = _read_index(website)
    existing = list(rows.values())
    pending = []
    for graph in graphs:
        graph = require_object(graph, "Graph")
        event = require_object(graph.get("event"), "Graph event")
        day = require_string(event, "date", "Graph event")
        parsed = date.fromisoformat(day)
        if day != parsed.isoformat() or not date(2022, 2, 1) <= parsed <= date(2024, 8, 31):
            raise ValueError(f"Expected an ISO date within DNIPRO coverage: {day}")
        if day in rows:
            raise ValueError(f"Duplicate or already indexed event date: {day}")
        folder = website / f"contradiction_graph_{day.replace('-', '')}"
        if folder.exists() or folder.is_symlink():
            raise FileExistsError(f"An event folder already exists in the website checkout: {folder}")
        require_object(graph.get("framing_network"), f"{day}: framing_network")
        page = generate_page(graph)
        row = _row_for_graph(day, graph, draft=draft)
        rows[day] = row
        pending.append((row, graph, page))
    if not pending and not draft:
        raise ValueError("Supply at least one approved event graph")
    index = _updated_index(document, table, rows, len(existing))
    if draft and pending and DRAFT_NOTICE not in index:
        section = '  <section aria-labelledby="days-heading">'
        if index.count(section) != 1:
            raise ValueError("Could not locate the event table")
        index = index.replace(section, DRAFT_NOTICE + section, 1)

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".dnipro-stage-", dir=destination.parent) as scratch:
        staging = Path(scratch) / "site"
        for row in existing:
            for link in (row.page, row.data):
                output = staging / link
                output.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(website / link, output)
        for row, graph, page in pending:
            write_html(staging / row.page, page)
            # Serialize the same validated snapshot used to render this page.
            write_html(staging / row.data, json.dumps(graph, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
        write_html(staging / "index.html", index)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"Staging location already exists: {destination}")
        staging.rename(destination)
    return destination / "index.html"
