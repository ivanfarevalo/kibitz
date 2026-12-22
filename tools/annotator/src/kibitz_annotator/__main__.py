"""CLI: kibitz-annotator [--screens DIR] [--inbox DIR] [--index FILE] [--port 8010]

Imports new photos from the inbox, then serves the labelling UI on http://127.0.0.1:PORT.
"""

import argparse
import webbrowser
from pathlib import Path

import uvicorn
from kibitz.evaluation.lab import LabNotFoundError, inbox_dir, require_lab, screens_dir

from kibitz_annotator.app import Config, create_app
from kibitz_annotator.images import import_inbox

# tools/annotator/src/kibitz_annotator/__main__.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[4]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kibitz-annotator", description=__doc__)
    # Default: <lab>/data/..., the lab folder LAB_DIR points at (else lab/ in this checkout).
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--inbox", type=Path)
    parser.add_argument("--index", type=Path, default=REPO_ROOT / "backend" / "data" / "imdb.db")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if args.screens is None or args.inbox is None:
        try:
            lab = require_lab()
        except LabNotFoundError as exc:
            print(f"error: {exc}")
            return 1
        args.screens = args.screens or screens_dir(lab)
        args.inbox = args.inbox or inbox_dir(lab)

    args.inbox.mkdir(parents=True, exist_ok=True)
    result = import_inbox(args.inbox, args.screens)
    print(f"Inbox: imported {len(result.imported)} photo(s) into {args.screens}")
    for name in result.skipped:
        print(f"  skipped (not an image): {name}")
    if not args.index.is_file():
        print(
            f"Warning: no title index at {args.index}; "
            "search and OCR suggestions need `just build-index`"
        )

    url = f"http://127.0.0.1:{args.port}/"
    print(f"Annotator: {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    app = create_app(Config(screens=args.screens, inbox=args.inbox, index_path=args.index))
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
