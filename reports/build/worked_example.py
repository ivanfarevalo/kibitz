"""Numbers for reports/how-kibitz-works.html, computed with the real lookup code.

Run from the repo root (needs a built index, see `just build-index`):

    uv run --project backend python reports/build/worked_example.py [--db backend/data/imdb.db]

Writes reports/assets/how-kibitz-works/worked-example.json.
"""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from kibitz.adapters.sqlite_index import SqliteTitleIndex, trigram_query
from kibitz.domain.matching import DEFAULT_POLICY, choose, rank
from kibitz.domain.normalize import normalize

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "reports" / "assets" / "how-kibitz-works" / "worked-example.json"

EXAMPLES = [
    ("Stranger Thngs", None),  # a typo, as OCR or speech might produce
    ("Fast & Furious", None),  # two films answer to this name
    ("Continue Watching", None),  # streaming UI text: must not match
]


def explain(index: SqliteTitleIndex, text: str, year: int | None) -> dict[str, object]:
    query = normalize(text)
    candidates = index.search(query, limit=50)
    ranked = rank(query, candidates, year)
    best = choose(query, candidates, year)
    expr = trigram_query(query)
    return {
        "text": text,
        "normalized": query,
        "trigrams": expr.replace('"', "").split(" OR ") if expr else [],
        "candidates": len(candidates),
        "distinct_titles": len(ranked),
        "top": [
            {
                "imdb_id": m.title.imdb_id,
                "title": m.title.title,
                "year": m.title.year,
                "votes": m.title.votes,
                "rating": m.title.rating,
                "matched": m.matched_text,
                "primary": next(
                    c.is_primary
                    for c in candidates
                    if c.title.imdb_id == m.title.imdb_id
                    and c.matched_text == m.matched_text
                ),
                "similarity": round(m.similarity, 1),
                "rank_score": round(m.rank_score, 1),
            }
            for m in ranked[:4]
        ],
        "accepted": best.title.imdb_id if best else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--db", type=Path, default=REPO / "backend" / "data" / "imdb.db"
    )
    args = parser.parse_args()

    index = SqliteTitleIndex(args.db)
    info = index.info()
    assert info is not None, f"no index at {args.db}; run `just build-index`"
    with closing(
        sqlite3.connect(f"{args.db.resolve().as_uri()}?mode=ro", uri=True)
    ) as conn:
        at_votes = json.loads(
            conn.execute(
                "SELECT value FROM meta WHERE key = 'titles_at_votes'"
            ).fetchone()[0]
        )

    result = {
        "index": {
            "titles": info.title_count,
            "names": info.name_count,
            "built_at": info.built_at.isoformat(),
            "min_votes": info.min_votes,
            "titles_at_votes": at_votes,
        },
        "policy": {
            "accept_similarity": DEFAULT_POLICY.accept_similarity,
            "min_similarity": DEFAULT_POLICY.min_similarity,
            "min_lead": DEFAULT_POLICY.min_lead,
            "votes_weight": DEFAULT_POLICY.votes_weight,
            "primary_bonus": DEFAULT_POLICY.primary_bonus,
            "year_bonus": DEFAULT_POLICY.year_bonus,
            "year_penalty": DEFAULT_POLICY.year_penalty,
        },
        "examples": [explain(index, text, year) for text, year in EXAMPLES],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
