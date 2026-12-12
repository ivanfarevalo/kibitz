"""The annotator's HTTP API and static UI. Local only: binds to 127.0.0.1."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.domain.errors import InvalidImageError
from kibitz.domain.recognition import Box
from pydantic import BaseModel

from kibitz_annotator.detect import detect_screen, detect_tiles, track_screen
from kibitz_annotator.images import folder_of, image_name, import_inbox, list_images
from kibitz_annotator.labels import SERVICES, BoxLabel, Label, ScreenLabel, load_label, save_label
from kibitz_annotator.suggest import Suggester, describe

STATIC = Path(__file__).parent / "static"


@dataclass(frozen=True, slots=True)
class Config:
    screens: Path  # labelled photos + sidecars (lab/data/screens)
    inbox: Path  # raw phone photos to import (lab/data/inbox)
    index_path: Path  # the title index (backend/data/imdb.db)


class OcrRequest(BaseModel):
    box: BoxLabel


class ScreenRequest(BaseModel):
    prior: ScreenLabel | None = None  # corners of the screen in an earlier photo, to search near
    prior_image: str | None = None  # the photo those corners belong to: track from it if given


class TilesRequest(BaseModel):
    screen: ScreenLabel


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

    def names() -> list[str]:
        return [image_name(config.screens, p) for p in list_images(config.screens)]

    def image_path(name: str) -> Path:
        # Only names from the listing are served: no path traversal.
        if name not in names():
            raise HTTPException(404, f"no photo named {name!r}")
        return config.screens / name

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
                    "name": image_name(config.screens, path),
                    "folder": folder_of(image_name(config.screens, path)),
                    "labelled": path.with_suffix(".json").is_file(),
                    "titles": len(label.titles),
                    "unidentified": len(label.unidentified),
                    "screen": label.screen is not None,
                }
            )
        return out

    @app.get("/api/images/{name:path}/file")
    def image_file(name: str) -> FileResponse:
        return FileResponse(image_path(name))

    @app.get("/api/images/{name:path}/label")
    def get_label(name: str) -> Label:
        path = image_path(name)
        label = load_label(path)
        if label.updated_at is None and folder_of(name) in SERVICES:
            # Not labelled yet: a photo in screens/netflix/ is most likely Netflix.
            label = label.model_copy(update={"service": folder_of(name)})
        return label

    @app.put("/api/images/{name:path}/label")
    def put_label(name: str, label: Label) -> Label:
        return save_label(image_path(name), label)

    @app.post("/api/images/{name:path}/ocr")
    def ocr_box(name: str, request: OcrRequest) -> dict[str, Any]:
        image = image_path(name).read_bytes()
        try:
            lines, suggestions = suggester.ocr_box(image, _to_box(request.box))
        except InvalidImageError as exc:
            raise HTTPException(422, exc.message) from exc
        return {"lines": lines, "suggestions": [_suggestion(s) for s in suggestions]}

    @app.post("/api/images/{name:path}/ocr-photo")
    def ocr_photo(name: str) -> dict[str, Any]:
        image = image_path(name).read_bytes()
        return {"suggestions": [_suggestion(s) for s in suggester.ocr_photo(image)]}

    @app.get("/api/images/{name:path}/prior-screen")
    def prior_screen(name: str) -> dict[str, Any]:
        """Screen corners from the nearest earlier photo that has them (else the nearest later one):
        photos taken from the same spot share the TV's position. Photos in the same folder are
        tried first."""
        image_path(name)  # 404 for unknown names
        all_names = names()
        i = all_names.index(name)
        nearest = [*reversed(all_names[:i]), *all_names[i + 1 :]]
        same = [n for n in nearest if folder_of(n) == folder_of(name)]
        for other in [*same, *(n for n in nearest if n not in same)]:
            label = load_label(config.screens / other)
            if label.screen is not None:
                return {"from": other, "corners": label.screen.corners}
        return {"from": None, "corners": None}

    @app.post("/api/images/{name:path}/detect-screen")
    def find_screen(name: str, request: ScreenRequest) -> dict[str, Any]:
        image = image_path(name).read_bytes()
        prior = request.prior.corners if request.prior else None
        if prior is not None and request.prior_image:
            tracked = track_screen(image_path(request.prior_image).read_bytes(), prior, image)
            if tracked is not None:
                return {"corners": tracked.corners, "score": tracked.score, "method": "tracked"}
        guess = detect_screen(image, prior)
        if guess is None:
            return {"corners": None, "score": 0.0, "method": None}
        return {"corners": guess.corners, "score": guess.score, "method": "outline"}

    @app.post("/api/images/{name:path}/detect-tiles")
    def find_tiles(name: str, request: TilesRequest) -> dict[str, Any]:
        tiles = detect_tiles(image_path(name).read_bytes(), request.screen.corners)
        return {
            "tiles": [{"box": asdict(t.box), "score": t.score, "partial": t.partial} for t in tiles]
        }

    @app.get("/api/search")
    def search(q: Annotated[str, Query(min_length=1, max_length=200)]) -> list[dict[str, Any]]:
        return [_suggestion(s) for s in suggester.search(q)]

    @app.get("/api/titles/{imdb_id}")
    def title(imdb_id: str) -> dict[str, object]:
        found = index.get(imdb_id)
        if found is None:
            raise HTTPException(404, f"{imdb_id} is not in the title index")
        return describe(found)

    @app.middleware("http")
    async def no_stale_ui(request: Request, call_next: Any) -> Any:
        # The UI changes while you label (it's a dev tool): make the browser check for a newer
        # app.js on every load instead of reusing a cached one (unchanged files still come back
        # as a quick 304).
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")
    return app
