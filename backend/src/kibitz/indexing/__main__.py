"""CLI: python -m kibitz.indexing [--min-votes 500] [--recent-min-votes 100] [--no-download] ..."""

import argparse
import json
import logging
from dataclasses import asdict
from pathlib import Path

from kibitz.config import Settings
from kibitz.indexing.imdb import (
    DEFAULT_MIN_TITLES,
    RECENT_MIN_VOTES,
    BuildConfig,
    BuildError,
    build_index,
)


def main(argv: list[str] | None = None) -> int:
    settings = Settings()
    parser = argparse.ArgumentParser(
        prog="python -m kibitz.indexing",
        description="Build the title index from IMDb's non-commercial datasets.",
    )
    parser.add_argument("--out", type=Path, default=settings.imdb_db_path)
    parser.add_argument("--raw-dir", type=Path, default=settings.data_dir / "raw")
    parser.add_argument("--min-votes", type=int, default=500)
    parser.add_argument(
        "--recent-min-votes",
        type=int,
        default=RECENT_MIN_VOTES,
        help="vote floor for titles that started this year or last",
    )
    parser.add_argument("--min-titles", type=int, default=DEFAULT_MIN_TITLES)
    parser.add_argument("--no-download", action="store_true", help="use files in --raw-dir")
    parser.add_argument("--max-age-hours", type=float, default=20.0)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = BuildConfig(
        raw_dir=args.raw_dir,
        out_path=args.out,
        min_votes=args.min_votes,
        recent_min_votes=args.recent_min_votes,
        min_titles=args.min_titles,
        download=not args.no_download,
        max_age_hours=args.max_age_hours,
    )
    try:
        report = build_index(config)
    except BuildError as exc:
        logging.error("build failed, existing index left in place: %s", exc)
        return 1
    print(json.dumps(asdict(report), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
