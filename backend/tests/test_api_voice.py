"""POST /api/voice/transcribe (RF-08, CL-23). El audio se decodifica de verdad (PyAV/ffmpeg) y solo la
transcripción es un doble: en CI no se descarga el modelo de Whisper."""

import io
import math
import struct
import wave

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services.voice import SAMPLE_RATE, WhisperSpeechToText, get_speech_to_text

URL = "/api/voice/transcribe"


def make_wav(seconds: float, amplitude: float = 0.3, frequency: float = 440.0) -> bytes:
    """WAV mono 16 kHz de prueba: un tono (simula voz) o silencio con amplitude=0."""
    frames = int(seconds * SAMPLE_RATE)
    samples = (int(amplitude * 32767 * math.sin(2 * math.pi * frequency * i / SAMPLE_RATE)) for i in range(frames))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(b"".join(struct.pack("<h", s) for s in samples))
    return buffer.getvalue()


class FakeSpeechToText(WhisperSpeechToText):
    """Decodifica con faster-whisper (real) y devuelve un texto fijo en vez de correr el modelo."""

    def __init__(self, text: str = "Busco auriculares inalámbricos") -> None:
        super().__init__("small", None)
        self.text = text
        self.calls = 0

    def transcribe(self, samples: np.ndarray) -> tuple[str, str | None]:
        self.calls += 1
        return self.text, "es"


@pytest.fixture
def stt(app: FastAPI) -> FakeSpeechToText:
    fake = FakeSpeechToText()
    app.dependency_overrides[get_speech_to_text] = lambda: fake
    return fake


def post_audio(client: TestClient, data: bytes, content_type: str = "audio/wav", name: str = "consulta.wav"):
    return client.post(URL, files={"audio": (name, data, content_type)})


def test_transcribe_un_audio_corto(client: TestClient, stt: FakeSpeechToText) -> None:
    response = post_audio(client, make_wav(1.5))

    assert response.status_code == 200
    body = response.json()
    assert body == {"text": "Busco auriculares inalámbricos", "language": "es", "duration_seconds": pytest.approx(1.5, abs=0.05)}
    assert stt.calls == 1


def test_acepta_content_type_con_codecs(client: TestClient, stt: FakeSpeechToText) -> None:
    response = post_audio(client, make_wav(1.0), content_type="audio/wav; codecs=1")
    assert response.status_code == 200


def test_audio_de_mas_de_30_segundos(client: TestClient, stt: FakeSpeechToText) -> None:
    response = post_audio(client, make_wav(31))

    assert response.status_code == 422
    assert response.json()["code"] == "AUDIO_TOO_LONG"
    assert "30 s" in response.json()["detail"]
    assert stt.calls == 0  # no se gasta CPU transcribiendo


def test_silencio_es_audio_sin_voz(client: TestClient, stt: FakeSpeechToText) -> None:
    response = post_audio(client, make_wav(2, amplitude=0))

    assert response.status_code == 422
    assert response.json()["code"] == "AUDIO_UNINTELLIGIBLE"
    assert stt.calls == 0


def test_audio_vacio(client: TestClient, stt: FakeSpeechToText) -> None:
    response = post_audio(client, b"")

    assert response.status_code == 422
    assert response.json()["code"] == "AUDIO_UNINTELLIGIBLE"


def test_whisper_no_entiende_nada(client: TestClient, stt: FakeSpeechToText) -> None:
    stt.text = ""
    response = post_audio(client, make_wav(1.0))

    assert response.status_code == 422
    assert response.json()["code"] == "AUDIO_UNINTELLIGIBLE"


def test_formato_no_soportado_por_content_type(client: TestClient, stt: FakeSpeechToText) -> None:
    response = post_audio(client, b"%PDF-1.4", content_type="application/pdf", name="nota.pdf")

    assert response.status_code == 415
    assert response.json()["code"] == "UNSUPPORTED_AUDIO_FORMAT"


def test_bytes_que_no_son_audio(client: TestClient, stt: FakeSpeechToText) -> None:
    response = post_audio(client, b"esto no es un audio" * 50, content_type="audio/webm", name="consulta.webm")

    assert response.status_code == 415
    assert response.json()["code"] == "UNSUPPORTED_AUDIO_FORMAT"


def test_audio_demasiado_grande(client: TestClient, stt: FakeSpeechToText, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.api.voice.MAX_AUDIO_BYTES", 1000)
    response = post_audio(client, make_wav(1.0))

    assert response.status_code == 413
    assert response.json()["code"] == "AUDIO_TOO_LARGE"


def test_falta_el_archivo(client: TestClient, stt: FakeSpeechToText) -> None:
    assert client.post(URL).status_code == 422


def test_modelo_que_no_carga_responde_503(client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_model(*_args: object, **_kwargs: object) -> None:
        raise OSError("sin red para descargar el modelo")

    monkeypatch.setattr("faster_whisper.WhisperModel", broken_model)
    real = WhisperSpeechToText("small", None)
    app.dependency_overrides[get_speech_to_text] = lambda: real

    response = post_audio(client, make_wav(1.0))

    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"


def test_el_modelo_se_carga_una_sola_vez(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[dict[str, object]] = []

    class CountingModel:
        def __init__(self, *args: object, **kwargs: object) -> None:
            created.append(kwargs)

    monkeypatch.setattr("faster_whisper.WhisperModel", CountingModel)
    stt = WhisperSpeechToText("small", "/tmp/whisper")

    stt.warm_up()
    stt.warm_up()

    assert len(created) == 1
    assert created[0] == {"device": "cpu", "compute_type": "int8", "download_root": "/tmp/whisper"}


def test_get_speech_to_text_reutiliza_la_instancia() -> None:
    get_speech_to_text.cache_clear()
    try:
        first = get_speech_to_text()
        assert first is get_speech_to_text()
        assert (first.model_size, first.device, first.compute_type) == ("small", "cpu", "int8")
    finally:
        get_speech_to_text.cache_clear()



def test_falla_al_transcribir_responde_503(client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenModel:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def transcribe(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("ctranslate2 falló")

    monkeypatch.setattr("faster_whisper.WhisperModel", BrokenModel)
    real = WhisperSpeechToText("small", None)
    app.dependency_overrides[get_speech_to_text] = lambda: real

    response = post_audio(client, make_wav(1.0))

    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"
