"""Espera a que Ollama tenga descargados los modelos antes de precargar o indexar (D-41)."""

from collections.abc import Callable

import httpx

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


def _wait(handler: Callable[[httpx.Request], httpx.Response], models: list[str], clock: _Clock, timeout: float = 600) -> bool:
    return wait_for_models(
        BASE_URL, models, timeout_seconds=timeout, poll_seconds=15,
        sleep=clock.sleep, clock=clock.time, transport=httpx.MockTransport(handler),
    )


def test_nombre_sin_tag_coincide_con_latest() -> None:
    assert model_is_listed("bge-m3", {"bge-m3:latest"})
    assert model_is_listed("qwen2.5:7b", {"qwen2.5:7b"})
    assert not model_is_listed("qwen2.5:7b", {"qwen2.5:14b"})


def test_si_los_modelos_ya_estan_no_espera() -> None:
    clock = _Clock()

    assert _wait(lambda _request: _tags("qwen2.5:7b", "bge-m3:latest"), ["qwen2.5:7b", "bge-m3"], clock)
    assert clock.sleeps == []


# Clone limpio: ollama-init tardó ~26 min en bajar los modelos y la precarga y el índice se rendían antes.
def test_espera_hasta_que_ollama_init_termina_la_descarga() -> None:
    clock = _Clock()
    listings = iter([_tags(), _tags("qwen2.5:7b"), _tags("qwen2.5:7b", "bge-m3:latest")])
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return next(listings)

    assert _wait(handler, ["qwen2.5:7b", "bge-m3"], clock)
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

    assert _wait(handler, ["bge-m3"], clock)
    assert len(clock.sleeps) == 2


def test_se_rinde_al_vencer_el_plazo() -> None:
    clock = _Clock()

    assert not _wait(lambda _request: _tags(), ["qwen2.5:7b"], clock, timeout=60)
    assert clock.now >= 60
