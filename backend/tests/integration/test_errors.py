"""Every failure must come back as {"error": {"code": ..., "message": ...}}."""

from typing import ClassVar

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from kibitz.api.errors import STATUS_BY_ERROR
from kibitz.domain.errors import KibitzError


class ImageTooLargeError(KibitzError):
    code: ClassVar[str] = "image_too_large"


class HugeImageError(ImageTooLargeError):
    code: ClassVar[str] = "huge_image"


@pytest.fixture
def app(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setitem(STATUS_BY_ERROR, ImageTooLargeError, 413)

    async def generic() -> None:
        raise KibitzError("something expected went wrong")

    async def too_large() -> None:
        raise HugeImageError("image is 9 MB, limit is 2 MB")

    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    async def needs_int(n: int) -> int:
        return n

    app.add_api_route("/test/generic", generic)
    app.add_api_route("/test/too-large", too_large)
    app.add_api_route("/test/boom", boom)
    app.add_api_route("/test/needs-int", needs_int)
    return app


def test_unknown_route_uses_error_shape(client: TestClient) -> None:
    response = client.get("/api/v1/nope")
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Not Found"}}


def test_domain_error_defaults_to_400(client: TestClient) -> None:
    response = client.get("/test/generic")
    assert response.status_code == 400
    assert response.json()["error"] == {
        "code": "kibitz_error",
        "message": "something expected went wrong",
    }


def test_domain_error_subclass_inherits_parent_status(client: TestClient) -> None:
    response = client.get("/test/too-large")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "huge_image"


def test_validation_error_names_the_field(client: TestClient) -> None:
    response = client.get("/test/needs-int", params={"n": "abc"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert error["message"].startswith("query.n:")


def test_unhandled_error_hides_internals(client: TestClient) -> None:
    response = client.get("/test/boom")
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal_error", "message": "Unexpected error."}}
