# Kibitz reports

HTML documents about Kibitz (explainers, status updates, results), written with
[Bunko](../.bunko/doc.json) (`/bunko`). The Markdown in [`../docs/`](../docs/) (vision,
roadmap, ADRs, experiment records) stays the versioned source of truth; these documents
link to it.

## Reports

- [How Kibitz works](how-kibitz-works.html) (explainer, 2026-12-04): the title index and
  lookup engine, a real lookup step by step, and the bugs the measurements caught.

## Where things are

- `reports/`: the documents. Open the `.html` files in a browser, or through Bunko.
- `reports/assets/`: their images and data files.
- `reports/build/`: scripts that compute each document's numbers
  (`uv run --project backend python reports/build/worked_example.py`).
- `reports/notes/`: write-ups, plans and working notes.
