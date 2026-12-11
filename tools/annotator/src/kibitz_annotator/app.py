"""The annotator's HTTP API and static UI. Local only: binds to 127.0.0.1."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.domain.errors import InvalidImageError
from kibitz.domain.recognition import Box
from pydantic import BaseModel

from kibitz_annotator.images import import_inbox, list_images
from kibitz_annotator.labels import SERVICES, BoxLabel, Label, load_label, save_label
from kibitz_annotator.suggest import Suggester, describe

STATIC = Path(__file__).parent / "static"


@dataclass(frozen=True, slots=True)
class Config:
    screens: Path  # labelled photos + sidecars (lab/data/screens)
    inbox: Path  # raw phone photos to import (lab/data/inbox)
    index_path: Path  # the title index (backend/data/imdb.db)


class OcrRequest(BaseModel):
    box: BoxLabel


def _to_box(b: BoxLabel) -> Box:
    return Box(b.x, b.y, b.w, b.h)


def _suggestion(s: Any) -> dict[str, Any]:
    data = asdict(s)
    return data


def create_app(config: Config) -> FastAPI:
    config.screens.mkdir(parents=True, exist_ok=True)
    index = SqliteTitleIndex(config.index_path)
    suggester = Suggester(index)
    app = FastAPI(title="Kibitz annotator", docs_url="/api/docs")

    def image_path(name: str) -> Path:
        # Only names from the listing are served: no path traversal.
        for path in list_images(config.screens):
            if path.name == name:
                return path
        raise HTTPException(404, f"no photo named {name!r}")

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        info = index.info()
        return {
            "screens": str(config.screens),
            "inbox": str(config.inbox),
            "index_titles": info.title_count if info else 0,
            "services": list(SERVICES),
        }

    @app.post("/api/import")
    def run_import() -> dict[str, list[str]]:
        result = import_inbox(config.inbox, config.screens)
        return {"imported": result.imported, "skipped": result.skipped}

    @app.get("/api/images")
    def images() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for path in list_images(config.screens):
            label = load_label(path)
            out.append(
                {
                    "name": path.name,
                    "labelled": path.with_suffix(".json").is_file(),
                    "titles": len(label.titles),
                    "unidentified": len(label.unidentified),
                    "screen": label.screen is not None,
                }
            )
        return out

    @app.get("/api/images/{name}/file")
    def image_file(name: str) -> FileResponse:
        return FileResponse(image_path(name))

    @app.get("/api/images/{name}/label")
    def get_label(name: str) -> Label:
        return load_label(image_path(name))

    @app.put("/api/images/{name}/label")
    def put_label(name: str, label: Label) -> Label:
        return save_label(image_path(name), label)

    @app.post("/api/images/{name}/ocr")
    def ocr_box(name: str, request: OcrRequest) -> dict[str, Any]:
        image = image_path(name).read_bytes()
        try:
            lines, suggestions = suggester.ocr_box(image, _to_box(request.box))
        except InvalidImageError as exc:
            raise HTTPException(422, exc.message) from exc
        return {"lines": lines, "suggestions": [_suggestion(s) for s in suggestions]}

    @app.post("/api/images/{name}/ocr-photo")
    def ocr_photo(name: str) -> dict[str, Any]:
        image = image_path(name).read_bytes()
        return {"suggestions": [_suggestion(s) for s in suggester.ocr_photo(image)]}

    @app.get("/api/search")
    def search(q: Annotated[str, Query(min_length=1, max_length=200)]) -> list[dict[str, Any]]:
        return [_suggestion(s) for s in suggester.search(q)]

    @app.get("/api/titles/{imdb_id}")
    def title(imdb_id: str) -> dict[str, object]:
        found = index.get(imdb_id)
        if found is None:
            raise HTTPException(404, f"{imdb_id} is not in the title index")
        return describe(found)

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")
    return app
