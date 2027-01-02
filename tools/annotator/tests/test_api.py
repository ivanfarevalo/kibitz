from pathlib import Path

from fastapi.testclient import TestClient
from scene import make_scene

GOOD_LABEL = {
    "service": "netflix",
    "notes": "test",
    "screen": {"corners": [[0.05, 0.05], [0.95, 0.05], [0.95, 0.95], [0.05, 0.95]]},
    "titles": [
        {
            "imdb_id": "tt0903747",
            "title": "Breaking Bad",
            "box": {"x": 0.04, "y": 0.12, "w": 0.45, "h": 0.2},
        }
    ],
    "unidentified": [{"box": {"x": 0.55, "y": 0.55, "w": 0.3, "h": 0.2}}],
}


def test_status_reports_index_and_services(client: TestClient) -> None:
    body = client.get("/api/status").json()
    assert body["index_titles"] == 4
    assert "netflix" in body["services"]


def test_ui_is_served(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "Kibitz annotator" in page.text
    assert client.get("/app.js").status_code == 200


def test_list_images_and_save_a_label(client: TestClient) -> None:
    images = client.get("/api/images").json()
    assert [i["name"] for i in images] == ["2026-12-12-001.jpg", "2026-12-12-002.jpg"]
    assert not images[0]["labelled"]

    saved = client.put("/api/images/2026-12-12-001.jpg/label", json=GOOD_LABEL)
    assert saved.status_code == 200
    assert saved.json()["updated_at"]
    assert (
        client.get("/api/images/2026-12-12-001.jpg/label").json()["titles"][0]["imdb_id"]
        == "tt0903747"
    )

    first = client.get("/api/images").json()[0]
    assert first == {
        "name": "2026-12-12-001.jpg",
        "folder": "",
        "labelled": True,
        "titles": 1,
        "unidentified": 1,
        "screen": True,
    }


def test_bad_labels_are_rejected(client: TestClient) -> None:
    bad = {
        **GOOD_LABEL,
        "titles": [
            {"imdb_id": "tt0903747", "title": "x", "box": {"x": 0.9, "y": 0, "w": 0.5, "h": 0.1}}
        ],
    }
    assert client.put("/api/images/2026-12-12-001.jpg/label", json=bad).status_code == 422


def test_only_listed_photos_are_served(client: TestClient) -> None:
    assert client.get("/api/images/2026-12-12-001.jpg/file").status_code == 200
    assert client.get("/api/images/nope.jpg/file").status_code == 404
    assert client.get("/api/images/..%2F..%2Fetc%2Fpasswd/file").status_code == 404


def test_search_ranks_titles_with_imdb_details(client: TestClient) -> None:
    results = client.get("/api/search", params={"q": "stranger thngs"}).json()
    assert results[0]["imdb_id"] == "tt4574334"
    assert results[0]["confident"] is True
    assert results[0]["imdb_url"] == "https://www.imdb.com/title/tt4574334/"
    assert {r["imdb_id"] for r in results} >= {"tt4574334", "tt0482606"}  # alternatives too


def test_title_details(client: TestClient) -> None:
    title = client.get("/api/titles/tt5071412").json()
    assert title["title"] == "Ozark"
    assert title["genres"] == ["Crime", "Drama"]
    assert client.get("/api/titles/tt0000000").status_code == 404


def test_ocr_on_a_box_suggests_the_title(client: TestClient) -> None:
    box = {"x": 0.04, "y": 0.12, "w": 0.5, "h": 0.2}  # around "BREAKING BAD"
    body = client.post("/api/images/2026-12-12-001.jpg/ocr", json={"box": box}).json()
    assert any("BREAKING" in line.upper() for line in body["lines"])
    top = body["suggestions"][0]
    assert top["imdb_id"] == "tt0903747"
    assert top["confident"] is True


def test_ocr_photo_finds_titles_with_boxes(client: TestClient) -> None:
    body = client.post("/api/images/2026-12-12-001.jpg/ocr-photo").json()
    found = {s["imdb_id"]: s for s in body["suggestions"]}
    assert set(found) == {"tt0903747", "tt5071412"}
    assert found["tt5071412"]["box"]["x"] > 0.5  # Ozark is on the right


def test_ocr_photo_ignores_ui_text(client: TestClient) -> None:
    assert client.post("/api/images/2026-12-12-002.jpg/ocr-photo").json()["suggestions"] == []


def test_import_endpoint(client: TestClient) -> None:
    assert client.post("/api/import").json() == {"imported": [], "skipped": []}


# ----------------------------------------------------------------- detection


def test_detect_screen_and_tiles_endpoints(client: TestClient, screens: Path) -> None:
    scene = make_scene()
    (screens / "2026-12-12-003.jpg").write_bytes(scene.jpeg)

    screen = client.post("/api/images/2026-12-12-003.jpg/detect-screen", json={"prior": None})
    assert len(screen.json()["corners"]) == 4

    body = {"screen": {"corners": scene.screen}}
    tiles = client.post("/api/images/2026-12-12-003.jpg/detect-tiles", json=body).json()["tiles"]
    assert len(tiles) == len(scene.tiles)
    assert set(tiles[0]["box"]) == {"x", "y", "w", "h"}


def test_detect_screen_without_an_outline(client: TestClient) -> None:
    body = client.post("/api/images/2026-12-12-002.jpg/detect-screen", json={"prior": None}).json()
    assert body == {"corners": None, "score": 0.0, "method": None}


def test_prior_screen_comes_from_the_nearest_photo_with_one(client: TestClient) -> None:
    none = {"from": None, "corners": None}
    assert client.get("/api/images/2026-12-12-002.jpg/prior-screen").json() == none
    client.put("/api/images/2026-12-12-001.jpg/label", json=GOOD_LABEL)
    prior = client.get("/api/images/2026-12-12-002.jpg/prior-screen").json()
    assert prior == {"from": "2026-12-12-001.jpg", "corners": GOOD_LABEL["screen"]["corners"]}
    # A photo never uses its own screen; 001 has no other photo with one.
    assert client.get("/api/images/2026-12-12-001.jpg/prior-screen").json() == none
    assert client.get("/api/images/nope.jpg/prior-screen").status_code == 404


# ----------------------------------------------------------------- folders


def test_photos_in_folders(client: TestClient, screens: Path) -> None:
    (screens / "netflix").mkdir()
    (screens / "netflix" / "2026-12-12-001.jpg").write_bytes(
        (screens / "2026-12-12-001.jpg").read_bytes()
    )
    listing = {im["name"]: im["folder"] for im in client.get("/api/images").json()}
    assert listing["netflix/2026-12-12-001.jpg"] == "netflix"
    assert listing["2026-12-12-001.jpg"] == ""

    name = "netflix/2026-12-12-001.jpg"
    assert client.get(f"/api/images/{name}/file").status_code == 200
    # Percent-encoded slashes (what the UI sends) reach the same photo.
    assert client.get("/api/images/netflix%2F2026-12-12-001.jpg/file").status_code == 200
    # An unlabelled photo in a service's folder starts with that service.
    assert client.get(f"/api/images/{name}/label").json()["service"] == "netflix"
    assert client.get("/api/images/2026-12-12-002.jpg/label").json()["service"] == "other"
    # Once saved, the label's own service wins.
    client.put(f"/api/images/{name}/label", json={**GOOD_LABEL, "service": "prime"})
    assert client.get(f"/api/images/{name}/label").json()["service"] == "prime"
    assert (screens / "netflix" / "2026-12-12-001.json").is_file()


def test_folder_names_cannot_escape_screens(client: TestClient) -> None:
    assert client.get("/api/images/../secret.jpg/file").status_code == 404
    assert client.get("/api/images/..%2F..%2Fetc%2Fpasswd/file").status_code == 404


def test_prior_screen_prefers_the_same_folder(client: TestClient, screens: Path) -> None:
    photo = (screens / "2026-12-12-001.jpg").read_bytes()
    for folder in ("netflix", "prime"):
        (screens / folder).mkdir()
        for n in ("001", "002"):
            (screens / folder / f"2026-12-12-{n}.jpg").write_bytes(photo)
    prime = {**GOOD_LABEL, "screen": {"corners": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]}}
    client.put("/api/images/2026-12-12-001.jpg/label", json=GOOD_LABEL)  # top level, nearer
    client.put("/api/images/prime/2026-12-12-001.jpg/label", json=prime)
    prior = client.get("/api/images/prime/2026-12-12-002.jpg/prior-screen").json()
    assert prior["from"] == "prime/2026-12-12-001.jpg"
    # No photo in netflix/ has a screen: fall back to the nearest one elsewhere.
    other = client.get("/api/images/netflix/2026-12-12-002.jpg/prior-screen").json()
    assert other["from"] is not None


def test_detect_screen_tracks_from_the_prior_photo(client: TestClient, screens: Path) -> None:
    from test_detect import ROOM_SCREEN, fractions, room_photo

    (screens / "room").mkdir()
    (screens / "room" / "a.jpg").write_bytes(room_photo(seed=1, screen_seed=10))
    (screens / "room" / "b.jpg").write_bytes(room_photo(seed=1, screen_seed=11, moved=True))
    body = {"prior": {"corners": fractions(ROOM_SCREEN)}, "prior_image": "room/a.jpg"}
    guess = client.post("/api/images/room/b.jpg/detect-screen", json=body).json()
    assert guess["method"] == "tracked"
    assert len(guess["corners"]) == 4
    # A prior image that isn't one of the photos is refused, like any unknown name.
    body["prior_image"] = "../secret.jpg"
    assert client.post("/api/images/room/b.jpg/detect-screen", json=body).status_code == 404


def test_ui_files_are_never_served_stale(client: TestClient) -> None:
    # The UI changes while you label: the browser must re-check app.js on every load.
    for path in ("/", "/app.js", "/styles.css"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/api/images").headers


# ----------------------------------------------------------------- screen view

WHOLE_PHOTO = [[0, 0], [1, 0], [1, 1], [0, 1]]


def test_screen_view_is_the_flattened_screen(client: TestClient, screens: Path) -> None:
    scene = make_scene()
    (screens / "2026-12-12-003.jpg").write_bytes(scene.jpeg)
    corners = ",".join(str(v) for point in scene.screen for v in point)
    res = client.get(f"/api/images/2026-12-12-003.jpg/screen-view?corners={corners}")
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/jpeg"
    assert res.content[:2] == b"\xff\xd8"


def test_screen_view_needs_eight_numbers(client: TestClient) -> None:
    for bad in ["0,0,1,0,1,1,0", "a,b,c,d,e,f,g,h", "0,0,1,0,1,1,0,2"]:
        res = client.get(f"/api/images/2026-12-12-001.jpg/screen-view?corners={bad}")
        assert res.status_code == 422, bad


def test_ocr_reads_a_tile_from_the_flattened_screen(client: TestClient) -> None:
    box = {"x": 0.04, "y": 0.12, "w": 0.5, "h": 0.2}  # around "BREAKING BAD"
    body = {"box": box, "screen": {"corners": WHOLE_PHOTO}, "screen_box": box}
    found = client.post("/api/images/2026-12-12-001.jpg/ocr", json=body).json()
    assert found["suggestions"][0]["imdb_id"] == "tt0903747"


def test_detect_tiles_returns_screen_boxes(client: TestClient, screens: Path) -> None:
    scene = make_scene()
    (screens / "2026-12-12-003.jpg").write_bytes(scene.jpeg)
    body = {"screen": {"corners": scene.screen}}
    tiles = client.post("/api/images/2026-12-12-003.jpg/detect-tiles", json=body).json()["tiles"]
    assert all(0 <= t["screen_box"]["x"] <= 1 and t["screen_box"]["w"] > 0 for t in tiles)
    # The landscape row is one row on the flat screen: the same top, give or take a pixel.
    tops = sorted(t["screen_box"]["y"] for t in tiles)[:5]
    assert tops[-1] - tops[0] < 0.01


def test_screen_boxes_are_saved_with_the_label(client: TestClient) -> None:
    sbox = {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.25}
    photo_box = {"x": 0.55, "y": 0.55, "w": 0.3, "h": 0.2}
    label = {**GOOD_LABEL, "unidentified": [{"box": photo_box, "screen_box": sbox}]}
    assert client.put("/api/images/2026-12-12-001.jpg/label", json=label).status_code == 200
    saved = client.get("/api/images/2026-12-12-001.jpg/label").json()
    assert saved["unidentified"][0]["screen_box"] == sbox
    assert saved["titles"][0]["screen_box"] is None  # older labels have none; the UI derives it


def test_propose_tiles_carries_titles_from_the_same_capture_only(
    client: TestClient, screens: Path
) -> None:
    from test_propose import CAMERA_A, CAMERA_B, FULL, photo, screen

    content, truth = screen(FULL)
    for folder in ("netflix/2026-12-22_a", "netflix/2026-12-22_b"):
        (screens / folder).mkdir(parents=True)
    labelled, corners_a = photo(content, CAMERA_A)
    target, corners_b = photo(content, CAMERA_B)
    (screens / "netflix/2026-12-22_a/001.jpg").write_bytes(labelled)
    (screens / "netflix/2026-12-22_a/002.jpg").write_bytes(target)
    (screens / "netflix/2026-12-22_b/001.jpg").write_bytes(labelled)  # same screen, other capture
    titles = [
        {
            "imdb_id": f"tt{1000000 + poster}",
            "title": f"Title {poster}",
            "box": {"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1},  # the photo box isn't used here
            "screen_box": {"x": box.x, "y": box.y, "w": box.w, "h": box.h},
        }
        for box, poster in truth
    ]
    label = {"service": "netflix", "screen": {"corners": corners_a}, "titles": titles}
    assert (
        client.put("/api/images/netflix/2026-12-22_a/001.jpg/label", json=label).status_code == 200
    )

    body = {"screen": {"corners": corners_b}}
    res = client.post("/api/images/netflix/2026-12-22_a/002.jpg/propose-tiles", json=body).json()
    assert res["matched_against"] == 1
    carried = [t for t in res["tiles"] if t["imdb_id"]]
    assert len(carried) >= 9
    assert {t["carried_from"] for t in carried} == {"netflix/2026-12-22_a/001.jpg"}

    other = client.post("/api/images/netflix/2026-12-22_b/001.jpg/propose-tiles", json=body).json()
    assert other["matched_against"] == 0
    assert not any(t["imdb_id"] for t in other["tiles"])
