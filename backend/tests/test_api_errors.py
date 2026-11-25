"""Tests del formato común de errores de la API {detail, code, data}."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.errors import ConflictError, NotFoundError


def _add_routes(app: FastAPI) -> None:
    class Body(BaseModel):
        quantity: int

    @app.get("/api/_test/not-found")
    def not_found() -> None:
        raise NotFoundError("No existe el producto MN-XXX-9999.")

    @app.get("/api/_test/conflict")
    def conflict() -> None:
        raise ConflictError("Solo hay 2 unidades disponibles.", code="INSUFFICIENT_STOCK", data={"available": 2})

    @app.post("/api/_test/validate")
    def validate(body: Body) -> dict[str, int]:
        return {"quantity": body.quantity}

    @app.get("/api/_test/boom")
    def boom() -> None:
        raise RuntimeError("secreto interno")


def test_domain_error_se_convierte_en_404_con_formato_comun(app: FastAPI, client: TestClient) -> None:
    _add_routes(app)

    response = client.get("/api/_test/not-found")

    assert response.status_code == 404
    assert response.json() == {"detail": "No existe el producto MN-XXX-9999.", "code": "NOT_FOUND", "data": None}


def test_conflict_error_lleva_codigo_y_datos(app: FastAPI, client: TestClient) -> None:
    _add_routes(app)

    response = client.get("/api/_test/conflict")

    assert response.status_code == 409
    assert response.json()["code"] == "INSUFFICIENT_STOCK"
    assert response.json()["data"] == {"available": 2}


def test_error_de_validacion_devuelve_422_legible(app: FastAPI, client: TestClient) -> None:
    _add_routes(app)

    response = client.post("/api/_test/validate", json={"quantity": "muchos"})

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert "quantity" in response.json()["detail"]


def test_error_inesperado_devuelve_500_sin_filtrar_detalles(app: FastAPI, client: TestClient) -> None:
    _add_routes(app)

    response = client.get("/api/_test/boom")

    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert "secreto" not in response.text
