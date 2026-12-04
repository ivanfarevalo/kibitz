# Kibitz reports

HTML documents about Kibitz (explainers, status updates, results), written with
[Bunko](../.bunko/doc.json) (`/bunko`). The Markdown in [`../docs/`](../docs/) (vision,
roadmap, ADRs, experiment records) stays the versioned source of truth; these documents
link to it.

## Reports

- [A tour of the Kibitz repo](a-tour-of-the-kibitz-repo.html) (explainer, 2026-12-04): what
  lives where, the layers, the commands, the safety nets, and one real change (PR #5) followed
  from discovery to `main`.
- [How Kibitz works](how-kibitz-works.html) (explainer, 2026-12-04): the title index and
  lookup engine, a real lookup step by step, and the bugs the measurements caught.

## Where things are

- `reports/`: the documents. Open the `.html` files in a browser, or through Bunko.
- `reports/assets/`: their images and data files.
- `reports/build/`: scripts that compute each document's numbers
  (`uv run --project backend python reports/build/worked_example.py`).
- `reports/notes/`: write-ups, plans and working notes.
