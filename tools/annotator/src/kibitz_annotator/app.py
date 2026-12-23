"""The annotator's HTTP API and static UI. Local only: binds to 127.0.0.1."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.domain.errors import InvalidImageError
from kibitz.domain.recognition import Box
from pydantic import BaseModel, ValidationError

from kibitz_annotator.detect import detect_screen, detect_tiles, rectify, track_screen
from kibitz_annotator.images import folder_of, image_name, import_inbox, list_images
from kibitz_annotator.labels import SERVICES, BoxLabel, Label, ScreenLabel, load_label, save_label
from kibitz_annotator.propose import (
    FeatureCache,
    Labelled,
    SBox,
    SourceTile,
    photo_box_to_screen,
    propose,
)
from kibitz_annotator.suggest import Suggester, describe

STATIC = Path(__file__).parent / "static"


@dataclass(frozen=True, slots=True)
class Config:
    screens: Path  # labelled photos + sidecars (<lab>/data/screens)
    inbox: Path  # raw phone photos to import (<lab>/data/inbox)
    index_path: Path  # the title index (backend/data/imdb.db)


class OcrRequest(BaseModel):
    box: BoxLabel
    # When both are given, OCR reads the tile from the flattened screen instead of the photo.
    screen: ScreenLabel | None = None
    screen_box: BoxLabel | None = None


class ScreenRequest(BaseModel):
    prior: ScreenLabel | None = None  # corners of the screen in an earlier photo, to search near
    prior_image: str | None = None  # the photo those corners belong to: track from it if given


class TilesRequest(BaseModel):
    screen: ScreenLabel


MAX_SOURCES = 40  # labelled photos of the capture to match against, nearest first


def source_tiles(label: Label) -> list[SourceTile]:
    """A labelled photo's tiles on its flattened screen, with their titles."""
    if label.screen is None:
        return []
    corners = label.screen.corners

    def sbox(screen_box: BoxLabel | None, box: BoxLabel | None) -> SBox | None:
        if screen_box is not None:
            return SBox(screen_box.x, screen_box.y, screen_box.w, screen_box.h)
        if box is not None:
            return photo_box_to_screen((box.x, box.y, box.w, box.h), corners)
        return None

    tiles: list[SourceTile] = []
    for t in label.titles:
        if (b := sbox(t.screen_box, t.box)) is not None:
            tiles.append(SourceTile(b, t.imdb_id, t.title, t.partial))
    for u in label.unidentified:
        if (b := sbox(u.screen_box, u.box)) is not None:
            tiles.append(SourceTile(b, None, None, u.partial))
    return tiles


def _to_box(b: BoxLabel) -> Box:
    return Box(b.x, b.y, b.w, b.h)


def _suggestion(s: Any) -> dict[str, Any]:
    data = asdict(s)
    return data


def create_app(config: Config) -> FastAPI:
    config.screens.mkdir(parents=True, exist_ok=True)
    index = SqliteTitleIndex(config.index_path)
    suggester = Suggester(index)
    features = FeatureCache()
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

    screen_views: dict[tuple[str, tuple[float, ...]], bytes] = {}

    def screen_view_bytes(name: str, corners: list[tuple[float, float]]) -> bytes:
        key = (name, tuple(round(v, 4) for point in corners for v in point))
        if key not in screen_views:
            if len(screen_views) >= 8:
                screen_views.pop(next(iter(screen_views)))  # oldest first
            screen_views[key] = rectify(image_path(name).read_bytes(), corners)
        return screen_views[key]

    @app.get("/api/images/{name:path}/screen-view")
    def screen_view(name: str, corners: str) -> Response:
        """The screen flattened to a 16:9 image, for drawing tiles on. `corners`: 8
        comma-separated fractions, TL TR BR BL as x,y pairs."""
        try:
            values = [float(v) for v in corners.split(",")]
            if len(values) != 8:
                raise ValueError
            quad = ScreenLabel(corners=[(values[i], values[i + 1]) for i in range(0, 8, 2)])
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, "corners: 8 comma-separated fractions") from exc
        return Response(screen_view_bytes(name, quad.corners), media_type="image/jpeg")

    @app.post("/api/images/{name:path}/ocr")
    def ocr_box(name: str, request: OcrRequest) -> dict[str, Any]:
        if request.screen is not None and request.screen_box is not None:
            image = screen_view_bytes(name, request.screen.corners)
            box = _to_box(request.screen_box)
        else:
            image = image_path(name).read_bytes()
            box = _to_box(request.box)
        try:
            lines, suggestions = suggester.ocr_box(image, box)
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
            "tiles": [
                {
                    "box": asdict(t.box),
                    "screen_box": asdict(t.screen_box) if t.screen_box else None,
                    "score": t.score,
                    "partial": t.partial,
                }
                for t in tiles
            ]
        }

    @app.post("/api/images/{name:path}/propose-tiles")
    def propose_tiles(name: str, request: TilesRequest) -> dict[str, Any]:
        """Tiles carried (with titles) from labelled photos of the same screen in this photo's
        folder, then detected ones, then the rows' grid filled in; on the flattened screen."""
        path = image_path(name)
        all_names = names()
        here = all_names.index(name)
        folder = Path(name).parent
        nearest = sorted(
            (n for n in all_names if n != name and Path(n).parent == folder),
            key=lambda n: abs(all_names.index(n) - here),
        )
        sources: list[Labelled] = []
        template: list[SBox] | None = None
        for other in nearest:
            label = load_label(config.screens / other)
            tiles = source_tiles(label)
            if not tiles or label.screen is None:
                continue
            template = template or [t.sbox for t in tiles]
            other_path = config.screens / other
            found = features.get(other, label.screen.corners, other_path.read_bytes)
            sources.append(Labelled(other, found, tiles))
            if len(sources) >= MAX_SOURCES:
                break
        image = path.read_bytes()
        corners = request.screen.corners
        target = features.get(name, corners, lambda: image)
        proposals = propose(image, corners, target, sources, template)
        return {
            "tiles": [
                {
                    "screen_box": {"x": p.sbox.x, "y": p.sbox.y, "w": p.sbox.w, "h": p.sbox.h},
                    "partial": p.partial,
                    "source": p.source,
                    "imdb_id": p.imdb_id,
                    "title": p.title,
                    "carried_from": p.carried_from,
                }
                for p in proposals
            ],
            "matched_against": len(sources),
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
