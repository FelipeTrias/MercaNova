"""Voz a texto (recorrido Asistir, RF-08). El texto transcripto entra al chat como una consulta normal.

faster-whisper ("small", CPU, int8) se carga una sola vez por proceso y se reutiliza (D-30). Las validaciones
(tamaño, formato, duración, audio sin voz) están acá, en código, antes de gastar CPU en transcribir.
"""

import io
import logging
import threading
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import numpy as np

from app.config import get_settings
from app.errors import DomainError, ServiceUnavailableError

logger = logging.getLogger("mercanova.voice")

SAMPLE_RATE = 16000
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_AUDIO_SECONDS = 30.0
MIN_AUDIO_SECONDS = 0.3
SILENCE_RMS = 0.003  # por debajo de esto el audio es silencio (no vale la pena transcribir)
# Lo que graban los navegadores (MediaRecorder: Chrome/Firefox webm u ogg, Safari mp4) y wav para pruebas.
SUPPORTED_TYPES = frozenset({"audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/wave", "audio/mp4", "audio/mpeg", "video/webm"})


class AudioTooLargeError(DomainError):
    status_code = 413
    code = "AUDIO_TOO_LARGE"


class UnsupportedAudioError(DomainError):
    status_code = 415
    code = "UNSUPPORTED_AUDIO_FORMAT"


class AudioTooLongError(DomainError):
    status_code = 422
    code = "AUDIO_TOO_LONG"


class AudioUnintelligibleError(DomainError):
    status_code = 422
    code = "AUDIO_UNINTELLIGIBLE"


@dataclass(frozen=True)
class Transcription:
    text: str
    language: str | None
    duration_seconds: float


class SpeechToText(Protocol):
    """Lo que necesita el service: decodificar a 16 kHz mono y transcribir. Los tests usan un doble."""

    def decode(self, data: bytes) -> np.ndarray: ...

    def transcribe(self, samples: np.ndarray) -> tuple[str, str | None]: ...


class WhisperSpeechToText:
    """faster-whisper con carga diferida y thread-safe: el modelo se descarga/carga en el primer uso y queda en memoria."""

    def __init__(self, model_size: str, cache_dir: str | None, device: str = "cpu", compute_type: str = "int8") -> None:
        self.model_size = model_size
        self.cache_dir = cache_dir
        self.device = device
        self.compute_type = compute_type
        self._model: Any = None
        self._lock = threading.Lock()

    def _get_model(self) -> Any:
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                try:
                    self._model = WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type, download_root=self.cache_dir)
                except Exception as error:  # noqa: BLE001  (descarga o carga del modelo: sin modelo no hay voz)
                    raise ServiceUnavailableError("El reconocimiento de voz no está disponible ahora. Escribí tu consulta en el chat.") from error
                logger.info("Modelo de voz cargado: %s (%s, %s)", self.model_size, self.device, self.compute_type)
            return self._model

    def warm_up(self) -> None:
        """Carga el modelo antes del primer pedido (se llama en segundo plano al arrancar)."""
        self._get_model()

    def decode(self, data: bytes) -> np.ndarray:
        from faster_whisper import decode_audio

        try:
            return decode_audio(io.BytesIO(data), sampling_rate=SAMPLE_RATE)
        except Exception as error:  # noqa: BLE001  (PyAV lanza varios tipos según el contenedor)
            raise UnsupportedAudioError("No pudimos leer el audio. Grabá de nuevo o usá webm, ogg o wav.") from error

    def transcribe(self, samples: np.ndarray) -> tuple[str, str | None]:
        model = self._get_model()
        try:
            segments, info = model.transcribe(samples, beam_size=1, vad_filter=True)
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as error:  # noqa: BLE001  (falla interna de CTranslate2: se informa como servicio caído, no como 500)
            logger.exception("Falló la transcripción de voz")
            raise ServiceUnavailableError("No pudimos transcribir el audio ahora. Probá de nuevo o escribí tu consulta.") from error
        return text, info.language


@lru_cache
def get_speech_to_text() -> WhisperSpeechToText:
    """Una sola instancia por proceso (el modelo se reutiliza entre pedidos)."""
    settings = get_settings()
    return WhisperSpeechToText(settings.whisper_model, settings.whisper_cache_dir or None, settings.whisper_device, settings.whisper_compute_type)


def _base_type(content_type: str | None) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def transcribe_audio(data: bytes, content_type: str | None, stt: SpeechToText) -> Transcription:
    """Valida y transcribe. Errores con mensaje en español para mostrar tal cual en el chat."""
    if len(data) > MAX_AUDIO_BYTES:
        raise AudioTooLargeError("El audio es demasiado grande (máximo 10 MB). Grabá un mensaje más corto.")
    if _base_type(content_type) not in SUPPORTED_TYPES:
        raise UnsupportedAudioError(f"Formato de audio no soportado ({_base_type(content_type) or 'desconocido'}). Usá webm, ogg o wav.")
    if not data:
        raise AudioUnintelligibleError("El audio llegó vacío. Mantené apretado el micrófono mientras hablás.")
    samples = stt.decode(data)
    duration = len(samples) / SAMPLE_RATE
    if duration > MAX_AUDIO_SECONDS:
        raise AudioTooLongError(f"El audio dura {duration:.0f} s y el máximo es {MAX_AUDIO_SECONDS:.0f} s. Grabá una consulta más corta.")
    if duration < MIN_AUDIO_SECONDS or float(np.sqrt(np.mean(np.square(samples)))) < SILENCE_RMS:
        raise AudioUnintelligibleError("No escuchamos nada en el audio. Revisá el micrófono y volvé a intentar.")
    text, language = stt.transcribe(samples)
    if not text:
        raise AudioUnintelligibleError("No entendimos lo que dijiste. Probá de nuevo hablando más cerca del micrófono.")
    return Transcription(text=text, language=language, duration_seconds=round(duration, 2))
