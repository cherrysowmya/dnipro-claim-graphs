# DNIPRO event annotation protocol

## Select and record the sources

Use the combined `rehydrated_articles.parquet` as the source for event selection, article selection, and supporting evidence. Use the publication date as the event-day key. The pipeline records both dates when it resolves a day/month transposition in the corpus using the publisher URL. A story published that day may describe an event that occurred earlier. Record that distinction in the event description and claim scope. Use the coverage and candidate reports to check dates and articles against the corpus. Review what the articles actually report before accepting a date and event.

In the event selection JSON, set `date`, `title`, and `significance`. In `articles`, record exactly one `article_id` from each of the ten outlets for that date. Give each record a `relevance` value and an article-specific `reason`.

| Relevance | Decision |
| --- | --- |
| `direct` | The article covers the event or a specific part of it. Explain the match. |
| `related` | The article supplies closely related context. Name the connection and its limits. Include grounded claims only where they help interpret the event. |
| `excluded` | The best available article from the outlet adds insufficiently relevant evidence. Record the article and the reason for exclusion. |

Prefer direct coverage, then the strongest contextual coverage. Compare candidates on the same day within each outlet. Check the body for the event, people, organizations, locations, and time period. A shared entity or a keyword in a headline alone is weak evidence. If an outlet has no suitable coverage, retain its closest available article in the selection with the exclusion reason. If an outlet has no corpus article that day, choose another date with ten-outlet coverage. Articles from an adjacent day or another source change the sampling rule.

## Annotate the claims

Use the packet from the selected ten articles. Read the numbered corpus text for each included article. Annotate distinct, relevant assertions, judgments, forecasts, proposals, or characterizations. Preserve who said what, polarity, qualifying language, quantities, geographic scope, and the time referred to. Separate the outlet’s reporting from statements it attributes to another speaker. An attributed statement establishes how it was reported, and verifying the underlying statement is a separate task.

Keep a separate claim for each proposition that can be compared independently. Use `context_only` for background that helps interpret the event, and use `outlet_view` and `stance` for the positions supported by the text. Where attribution, stance, or institutional association is unclear, mark it as unclear. Use the source country for the outlet and give a basis for any claimant country field. Distinguish reinforcement by independently described evidence from repetition of the same source or wire copy.

Each claim needs an original-language evidence quote and its locator.

- In `evidence.quote`, copy the shortest contiguous excerpt that grounds the claim. Keep the original spelling and punctuation. Use the actual language of the supporting text and check `evidence.language` against the article metadata in the packet.
- In `evidence.paragraphs`, record the 1-based nonblank physical line numbers from the packet. The numbers identify lines in the saved extraction. Consult surrounding lines when checking context.
- Write the claim text and any paraphrase independently of the quotation. Put a checked English translation in `evidence.english_translation` where helpful. Retain the original evidence for checking names, numbers, negation, modality, and agency.
- Keep raw corpus text and annotation packets local. Public HTML embeds the entire graph JSON. Include only the brief excerpts needed for the comparison, along with article links and evidence locators. Review the combined amount of quotation per article. Include `evidence.supporting_sentence` only when a short sentence is necessary to interpret the evidence.

## Build the graph JSON

Use the graph structure already consumed by the site. [May 25 example](../../contradiction_graph_20220525/claim_graph.json)

| Field | Contents |
| --- | --- |
| `schema_version` | Use the current example’s version, `1.2`. |
| `event` | Stable event `id`, selection `date`, `label` matching the selected title, and a description of the event and its scope. |
| `topics` | Claim comparison topics with stable `id`, `label`, and enough scope information to distinguish related propositions. |
| `nodes` | One node per included outlet, with the outlet’s `id`, `label`, `country`, and its single selected `article`. Copy the article `id`, `title`, `url`, and `publication_date` from the packet. Use the SHA-256 of the UTF-8 article text for `article.text_sha256`. The Parquet `content_sha256` serves a different purpose. |
| `nodes[].claims` | Globally unique claim `id` within the page, `text`, topic IDs, `kind.label`, at least one `claimants` entry, and `evidence`. Include scope, stance, and uncertainty where needed. |
| `excluded` | One entry per excluded selection, with its corpus `source`, `article_id`, outlet display label in `outlet`, and the reason. Keep its article ID in the local selection even when it has no graph node. |
| `edges` | Claim comparisons between two different included outlets, attached to the exact claims on those outlets. |
| `framing_network` | A separate `id`, description, `framing_topics`, and `edges`. Each framing topic uses `framing_dimension_id` and `framing_dimension_label`. The edges refer to those dimension IDs and reuse the existing claim IDs. |
| `method` | Event-specific scope and annotation status. Record important coverage gaps and explain an empty network if review finds no defensible comparisons of that kind. |

### Claim connections

For each proposed edge, identify the exact two claims and test whether they make comparable statements. Check whose statement it is, the entity and action, time period, geography, measurement, qualifications, and degree of certainty. Record the reasoning and a caveat when a difference affects interpretation.

Use a distinct edge `id`, outlet endpoints `source` and `target`, claim endpoints `source_claim` and `target_claim`, the claim `topic`, a short `label`, `relation`, `directed`, `direction`, and `reason`. Use `subtype`, `direction_reason`, `support_scope`, `unsupported_parts`, and `caveat` where they clarify the comparison.

| Relation | Use |
| --- | --- |
| `supportive` | The source claim provides a reason, example, or evidence for a specific proposition in the target. State the supported portion. |
| `contradiction` | The assertions conflict under sufficiently matched scope, or the speakers express opposing judgments on an explicit common question. State the conflict and any scope limitations. |
| `neutral` | There is a meaningful comparison without support or a defensible conflict, such as a repeated attribution, compatible details, or unresolved differences in scope. |

For directed edges, set `directed` to `true` and `direction` to `source_to_target`. A supportive arrow goes from supporting claim to supported claim. A red arrow follows the analyst’s comparison order. A claim of explicit rebuttal requires separate textual evidence. For undirected comparisons, set `directed` to `false` and `direction` to `undirected`. Record claim pairs once unless a separate relation or deliberately distinct comparison adds information. Leave unrelated claims without a link.

### Framing and lensing connections

Choose a shared dimension such as actor responsibility, stakes, or proposed response. Ground each lens in the actual words or emphasis of its endpoint claim. A framing edge needs its own `id`, the two outlet and claim endpoints, `framing_dimension_id`, `relation`, `directed`, `direction`, `label`, `shared_focus`, `source_lens`, `target_lens`, and `reason`. Record any limits of scope or emphasis as a `caveat`. Use the same direction conventions as in the claim graph.

Use supportive framing edges when one lens reinforces a specific aspect of the other. Use contradiction when two lenses foreground opposed interpretations under a common dimension. Shared subject matter alone is insufficient. A framing contrast establishes a difference in interpretation. A separate claim contrast must be justified on its own evidence. Reuse the claim ID, attribution, and evidence verbatim across the two views. Keep the framing network in the JSON even when its reviewed edge list is empty.

## Review before staging

An annotator or AI can draft the JSON from the packet. A reviewer should read the supporting lines in context for every included claim and inspect both passages for every proposed comparison. Record disagreements and resolve them in the JSON and selection record before approval. Check the following.

1. The date and event are supported by the selected articles. All ten outlets have one recorded article. Each exclusion is justified by the strongest available coverage and is visible in the graph’s scope notes.
2. Claim wording, evidence locators, attribution, scope, and translations match the retrieved text. Article IDs, URLs, and hashes match the packet. Short excerpts and analysis are suitable for the public files.
3. Both endpoints of each edge resolve, its topic or dimension matches the passages, and its reasoning, direction, and caveats support the proposed comparison. Investigate repeated sources and cases where a date, unit, or translation difference could explain a discrepancy.
4. Run the pipeline validator before staging. It checks structure and provenance. Review of the text still determines whether a claim or comparison is warranted.
5. In the stage manifest, record the reviewed `selection` and `graph` paths and `reviewer` for each approved event. Paths are relative to the manifest. Preview the staged index and both views, including framing filters, comparisons, and evidence. Check that excluded outlets and any empty views are understandable to a reader. Publication follows a separate approved step.
