"""Detección simple de idioma (español / inglés) para el guardrail de idioma de la respuesta (D-23).

Heurística sin dependencias: cuenta palabras funcionales frecuentes de cada idioma. Alcanza para lo que necesitamos
(¿la respuesta está en el idioma del usuario?) y es determinística y testeable. Ante la duda devuelve "unknown" y el
guardrail no hace nada.
"""

import re
from typing import Literal

Language = Literal["es", "en", "unknown"]

_SPANISH = frozenset(
    "el la los las un una unos unas de del que y o para por con sin en es son está están te tu tus mi me se lo le les "
    "muy más pero como cuál cuáles qué cuánto hay tiene tienen quiero necesito podés puedo recomiendo recomendás este esta "
    "estos estas ese esa precio stock auriculares hola gracias sí no también".split()
)
_ENGLISH = frozenset(
    "the a an of and or for with without in is are this that these those you your my me it its to be can could would "
    "i want need recommend recommended here there which what how much price stock headphones hello thanks yes no also "
    "based on options suitable within budget".split()
)
_WORD = re.compile(r"[a-záéíóúñü]+", re.IGNORECASE)
MIN_SIGNAL_WORDS = 3


# Detecta si un texto está en español o en inglés.
def detect_language(text: str) -> Language:
    """Devuelve 'es', 'en' o 'unknown' si no hay señal suficiente."""
    words = [word.lower() for word in _WORD.findall(text)]
    spanish = sum(1 for word in words if word in _SPANISH) + (2 if re.search(r"[¿¡ñ]", text) else 0)
    english = sum(1 for word in words if word in _ENGLISH)
    if spanish + english < MIN_SIGNAL_WORDS:
        return "unknown"
    if spanish >= english * 1.5:
        return "es"
    if english >= spanish * 1.5:
        return "en"
    return "unknown"


# Indica si la respuesta está en otro idioma que el del usuario.
def language_mismatch(user_text: str, reply_text: str) -> bool:
    """True solo si ambos idiomas se detectan con claridad y son distintos."""
    user, reply = detect_language(user_text), detect_language(reply_text)
    return "unknown" not in (user, reply) and user != reply
