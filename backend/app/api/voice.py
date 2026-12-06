"""POST /api/voice/transcribe (recorrido Asistir, RF-08). Solo valida la entrada y llama al service."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from app.schemas.chat import TranscriptionOut
from app.schemas.common import ErrorResponse
from app.services.voice import MAX_AUDIO_BYTES, AudioTooLargeError, SpeechToText, get_speech_to_text, transcribe_audio

router = APIRouter(tags=["asistir"])
ERRORS = {code: {"model": ErrorResponse} for code in (413, 415, 422, 503)}


@router.post("/voice/transcribe", response_model=TranscriptionOut, responses=ERRORS)
def transcribe(audio: Annotated[UploadFile, File(description="Audio grabado (webm, ogg o wav), máximo 30 s y 10 MB.")], stt: Annotated[SpeechToText, Depends(get_speech_to_text)]) -> TranscriptionOut:
    """Devuelve el texto; el frontend lo manda después a /api/chat como una consulta normal."""
    data = audio.file.read(MAX_AUDIO_BYTES + 1)  # no se lee más de lo permitido
    if len(data) > MAX_AUDIO_BYTES:
        raise AudioTooLargeError("El audio es demasiado grande (máximo 10 MB). Grabá un mensaje más corto.")
    result = transcribe_audio(data, audio.content_type, stt)
    return TranscriptionOut(text=result.text, language=result.language, duration_seconds=result.duration_seconds)
