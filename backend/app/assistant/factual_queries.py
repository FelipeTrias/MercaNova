"""Consultas directas que pueden contestarse con datos del catálogo, sin interpretar prosa del modelo."""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.guardrails import normalize_text
from app.db.models import Product
from app.schemas.catalog import WarehouseOut
from app.services import catalog

STOCK_QUESTION = re.compile(r"^(?:hay|queda[n]?|tienen|tenes) (?:stock|disponibilidad|unidades?)\b")
ADVICE_QUESTION = re.compile(r"^(?:me )?(?:recomendas|recomiendas|sirve|es bueno)\b")
AIR_TRAVEL = re.compile(r"\b(?:avion|aviones|vuelo[s]?|viaje[s]? aereo[s]?)\b")
OTHER_REQUEST = re.compile(r"\b(?:agreg\w*|compr\w*|compar\w*|precio|cuanto sale|cuanto cuesta)\b")


@dataclass(frozen=True)
class CatalogQuestion:
    """Producto único y datos para resolver la pregunta de forma determinística."""

    product_id: str
    name: str
    warehouse: WarehouseOut | None = None


# Busca nombres completos o la combinación marca + número final; nunca adivina si coincide más de un producto.
def _named_product(db: Session, text: str) -> Product | None:
    """Identifica una referencia inequívoca como Vector 560 → Vector Air 560."""
    matches = []
    for product in db.scalars(select(Product)):
        name = normalize_text(product.name)
        words = name.split()
        aliases = [name, product.product_id.lower()]
        if len(words) >= 3 and words[-1].isdigit():
            aliases.append(f"{words[0]} {words[-1]}")
        if any(_contains(text, alias) for alias in aliases):
            matches.append(product)
            if len(matches) > 1:
                return None
    return matches[0] if matches else None


# Coincidencia de frase completa, no de subcadena (560 no coincide con 5600).
def _contains(text: str, phrase: str) -> bool:
    """Detecta una referencia literal ya normalizada."""
    return bool(phrase and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text))


# Reconoce solo preguntas individuales; búsquedas y pedidos mixtos siguen usando el agente.
def resolve_catalog_question(db: Session, message: str) -> CatalogQuestion | None:
    """Resuelve un stock por depósito o una advertencia explícita de uso en avión."""
    text = " ".join(normalize_text(message).lstrip("¿¡").split())
    wants_stock = bool(STOCK_QUESTION.match(text))
    wants_air_advice = bool(ADVICE_QUESTION.match(text) and AIR_TRAVEL.search(text))
    if not (wants_stock or wants_air_advice) or OTHER_REQUEST.search(text) or text.count("?") > 1:
        return None
    warehouse = None
    if wants_stock:
        locations = [
            w for w in catalog.list_warehouses(db)
            if any(_contains(text, normalize_text(value)) for value in (w.name, w.city, w.department))
        ]
        if len(locations) != 1:
            return None
        warehouse = locations[0]
    product = _named_product(db, text)
    if product is None:
        return None
    if warehouse is None and "air travel" not in {item.casefold() for item in catalog.split_list(product.not_recommended_for)}:
        return None
    return CatalogQuestion(product.product_id, product.name, warehouse)
