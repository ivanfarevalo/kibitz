from fastapi.testclient import TestClient

from kibitz import __version__
from kibitz.config import Environment, Settings
from kibitz.main import create_app


def test_health_without_index_is_degraded(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "degraded",
        "version": __version__,
        "git_sha": "test-sha",
        "env": "test",
        "imdb_titles": 0,
        "imdb_built_at": None,
    }


def test_health_with_index_is_ok(indexed_client: TestClient) -> None:
    body = indexed_client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["imdb_titles"] == 11
    assert body["imdb_built_at"] is not None


def test_docs_are_served_outside_prod(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_docs_are_hidden_in_prod(settings: Settings) -> None:
    prod = TestClient(create_app(settings.model_copy(update={"env": Environment.PROD})))
    assert prod.get("/docs").status_code == 404
    assert prod.get("/openapi.json").status_code == 404
    assert prod.get("/api/v1/health").status_code == 200
