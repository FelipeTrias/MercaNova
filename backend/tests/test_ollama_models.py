"""Espera a que Ollama tenga descargados los modelos antes de precargar o indexar (D-41)."""

import logging
from collections.abc import Callable

import httpx
import pytest

from app.ollama_models import model_is_listed, wait_for_models

BASE_URL = "http://ollama-test:11434"


def _tags(*names: str) -> httpx.Response:
    return httpx.Response(200, json={"models": [{"name": name, "model": name} for name in names]})


class _Clock:
    """Reloj falso: cada sleep avanza el tiempo sin esperar de verdad."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _wait(handler: Callable[[httpx.Request], httpx.Response], models: list[str], clock: _Clock, warn_after: float = 600) -> None:
    wait_for_models(
        BASE_URL, models, warn_after_seconds=warn_after, poll_seconds=15,
        sleep=clock.sleep, clock=clock.time, transport=httpx.MockTransport(handler),
    )


def test_nombre_sin_tag_coincide_con_latest() -> None:
    assert model_is_listed("bge-m3", {"bge-m3:latest"})
    assert model_is_listed("qwen2.5:7b", {"qwen2.5:7b"})
    assert not model_is_listed("qwen2.5:7b", {"qwen2.5:14b"})


def test_si_los_modelos_ya_estan_no_espera() -> None:
    clock = _Clock()

    _wait(lambda _request: _tags("qwen2.5:7b", "bge-m3:latest"), ["qwen2.5:7b", "bge-m3"], clock)
    assert clock.sleeps == []


# Clone limpio: ollama-init tardó ~26 min en bajar los modelos y la precarga y el índice se rendían antes.
def test_espera_hasta_que_ollama_init_termina_la_descarga() -> None:
    clock = _Clock()
    listings = iter([_tags(), _tags("qwen2.5:7b"), _tags("qwen2.5:7b", "bge-m3:latest")])
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return next(listings)

    _wait(handler, ["qwen2.5:7b", "bge-m3"], clock)
    assert clock.sleeps == [15, 15]
    assert set(paths) == {"/api/tags"}


def test_ollama_caido_o_con_error_se_sigue_esperando() -> None:
    clock = _Clock()
    responses = iter(["down", "error", "ok"])

    def handler(request: httpx.Request) -> httpx.Response:
        state = next(responses)
        if state == "down":
            raise httpx.ConnectError("connection refused", request=request)
        if state == "error":
            return httpx.Response(500, json={"error": "boom"})
        return _tags("bge-m3:latest")

    _wait(handler, ["bge-m3"], clock)
    assert len(clock.sleeps) == 2


# Segunda prueba de clone limpio: la descarga tardó 92 min, venció el plazo de 60 min y el índice se rindió igual.
# Ahora el plazo solo dispara el aviso (una vez) y se sigue esperando hasta que el modelo aparece.
def test_pasado_el_plazo_avisa_una_vez_y_sigue_esperando(caplog: pytest.LogCaptureFixture) -> None:
    clock = _Clock()
    listings = iter([_tags()] * 10 + [_tags("qwen2.5:7b")])

    with caplog.at_level(logging.WARNING, logger="mercanova.ollama"):
        _wait(lambda _request: next(listings), ["qwen2.5:7b"], clock, warn_after=60)

    assert clock.now == 150
    warnings = [record.getMessage() for record in caplog.records]
    assert len(warnings) == 1
    assert "ollama pull qwen2.5:7b" in warnings[0]
