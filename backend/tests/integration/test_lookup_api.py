from fastapi.testclient import TestClient


def test_lookup_exact(indexed_client: TestClient) -> None:
    response = indexed_client.get("/api/v1/lookup", params={"title": "Breaking Bad"})
    assert response.status_code == 200
    assert response.json() == {
        "imdb_id": "tt0903747",
        "title": "Breaking Bad",
        "year": 2008,
        "type": "tvSeries",
        "confidence": 1.0,
        "matched_name": "breaking bad",
        "ratings": {"imdb": 9.5, "imdb_votes": 2300000},
    }


def test_lookup_is_case_and_punctuation_insensitive(indexed_client: TestClient) -> None:
    response = indexed_client.get("/api/v1/lookup", params={"title": "FAST  &  FURIOUS!"})
    assert response.json()["imdb_id"] == "tt1013752"


def test_lookup_by_alias(indexed_client: TestClient) -> None:
    body = indexed_client.get("/api/v1/lookup", params={"title": "Money Heist"}).json()
    assert body["imdb_id"] == "tt6468322"
    assert body["title"] == "La casa de papel"
    assert body["matched_name"] == "money heist"


def test_lookup_with_year(indexed_client: TestClient) -> None:
    newest = indexed_client.get("/api/v1/lookup", params={"title": "The Office"}).json()
    oldest = indexed_client.get("/api/v1/lookup", params={"title": "The Office", "year": 2001})
    assert newest["imdb_id"] == "tt0386676"
    assert oldest.json()["imdb_id"] == "tt0290978"


def test_lookup_no_confident_match(indexed_client: TestClient) -> None:
    response = indexed_client.get("/api/v1/lookup", params={"title": "Continue Watching"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "no_confident_match"


def test_lookup_punctuation_only_is_no_match(indexed_client: TestClient) -> None:
    response = indexed_client.get("/api/v1/lookup", params={"title": "!!!"})
    assert response.status_code == 404


def test_lookup_validates_input(indexed_client: TestClient) -> None:
    assert indexed_client.get("/api/v1/lookup").status_code == 422
    assert indexed_client.get("/api/v1/lookup", params={"title": ""}).status_code == 422
    assert indexed_client.get("/api/v1/lookup", params={"title": "x" * 201}).status_code == 422
    too_old = indexed_client.get("/api/v1/lookup", params={"title": "Dune", "year": 1500})
    assert too_old.status_code == 422


def test_lookup_without_index_is_503(client: TestClient) -> None:
    response = client.get("/api/v1/lookup", params={"title": "Breaking Bad"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "index_unavailable"
