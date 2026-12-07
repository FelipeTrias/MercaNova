"""Consultas directas que pueden contestarse con datos del catálogo, sin interpretar prosa del modelo."""

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.guardrails import normalize_text, parse_amount
from app.db.models import Product
from app.schemas.catalog import WarehouseOut
from app.services import catalog
from app.services.stock_rules import from_cents, to_cents

STOCK_QUESTION = re.compile(r"\b(?:hay|quedan?|tienen?|tenes) (?:stock|disponibilidad|unidades?)\b")
LOCATION_REFERENCE = re.compile(r"\ben\s+(?!stock\b)\S")
PICKUP_QUESTION = re.compile(
    r"^(?:(?:puedo|podemos|podria|se puede) (?:pasar a )?retirar(?:lo|la|los|las|se)?"
    r"|(?:hay|hacen|ofrecen|tienen|tenes) retiro)\b"
)
PICKUP_WHERE = re.compile(
    r"^(?:(?P<before>.+?) )?donde (?:(?:lo|la|los|las) )?(?:(?:puedo|podemos|podria|se puede) )?"
    r"(?:pasar a )?retirar(?:lo|la|los|las|se)?(?: (?P<after>.+))?$"
)
ADVICE_QUESTION = re.compile(r"^(?:me )?(?:recomendas|recomiendas|sirve|es bueno)\b")
AIR_TRAVEL = re.compile(r"\b(?:avion|aviones|vuelo[s]?|viaje[s]? aereo[s]?)\b")
AIR_USE = r"para (?:(?:viajar|usar) en )?(?:viajes? (?:aereos?|en avion)|vuelos?|(?:el )?avion)"
AIR_BUDGET = r"(?:(?:por )?(?P<limit>menos de|hasta) (?:us\$\s?|usd\s)?(?P<amount>\d+(?:[.,]\d{1,2})?)(?: (?:usd|dolares))?)"
AIR_RECOMMEND = r"me recom(?:end|iend)(?:as|arias)"
AIR_HEADPHONES = rf"(?:(?:que|cuales?|busco|quiero|recomendame|{AIR_RECOMMEND}) )?auriculares"
AIR_SEARCH = (
    re.compile(rf"{AIR_HEADPHONES}(?: {AIR_BUDGET})?(?: {AIR_RECOMMEND})? {AIR_USE}"),
    re.compile(rf"{AIR_HEADPHONES}(?: {AIR_RECOMMEND})? {AIR_USE}(?: {AIR_BUDGET})?"),
)
MUSIC_USE = r"para (?:escuchar |oir )?musica"
MUSIC_HEADPHONES = r"(?:(?:necesito|busco|quiero|recomendame) )?(?:unos? )?auriculares"
MUSIC_SEARCH = (
    re.compile(rf"{MUSIC_HEADPHONES}(?: {AIR_BUDGET})? {MUSIC_USE}"),
    re.compile(rf"{MUSIC_HEADPHONES} {MUSIC_USE}(?: {AIR_BUDGET})?"),
)
PRICE_REFINEMENT = re.compile(
    r"(?:(?P<higher>(?:(?:no hay|hay) (?:ningun[oa]|algun[oa]) |alguno )?(?:un poco )?mas car[oa]s?)"
    r"(?: pero)?(?: que)? ?)?"
    r"(?:(?:no super(?:e|en) (?:los )?|hasta )(?P<cap>\d+(?:[.,]\d{1,2})?)(?: (?:usd|dolares))?[?,. ]+)?"
    r"(?:alrededor de|cerca de|aproximadamente) (?:los )?(?P<target>\d+(?:[.,]\d{1,2})?)(?: (?:usd|dolares))?"
)
EXPLICIT_PRICE_CAP = re.compile(
    r"(?<!no )\b(?P<limit>menos de|por debajo de|hasta|tope de|no super(?:e|en|ar)|no mas de|no quiero gastar mas de|tengo|presupuesto de) (?:los )?"
    r"(?:(?P<prefix>us\$|u\$s|usd|\$)\s*)?"
    r"(?P<amount>\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![.,]?\d)"
    r"(?:\s*(?P<suffix>usd|us\$|u\$s|dolares|dollars)(?!\w))?"
)
NON_PRICE_UNIT = re.compile(r"\s*(?:gb|tb|hz|khz|mhz|ghz|ms|w|wh|kg|g|mm|cm|pulgadas?|inches|horas?|unidades?|años?|meses|dias?|nucleos?|de ram)(?!\w)|\s*[%\"″]", re.IGNORECASE)
LOWEST_PRICE = re.compile(r"\b(?:mas barat[oa]s?|menor precio|lo mas economico)\b")
PRICE_TARGET = re.compile(
    r"\b(?:alrededor de|cerca de|aproximadamente) (?:los )?(?:(?P<prefix>us\$|usd)\s*)?"
    r"(?P<amount>\d+(?:[.,]\d{1,2})?)(?![.,]?\d)(?:\s*(?P<suffix>usd|dolares)\b)?"
)
OTHER_REQUEST = re.compile(r"\b(?:agreg\w*|compr\w*|compar\w*|precio|cuanto sale|cuanto cuesta)\b")
SPEC_VERB = re.compile(r"\b(?:tienes?|tienen|tene[s]?|traen?|soportan?|admiten?|incluyen?|es compatible)\b")
SPEC_SEARCH = re.compile(r"\b(?:busco|quiero|recomend\w*|mostr\w*|suger\w*)\b")
SPEC_ATTRIBUTES = (
    (re.compile(r"\b(?:multipoint|multipunto)\b"), "Multipoint", "conectividad multipoint"),
    (re.compile(r"\b(?:anc|cancelacion activa(?: de ruido)?)\b"), "Active Noise Cancellation", "cancelación activa de ruido"),
)


@dataclass(frozen=True)
class CatalogQuestion:
    """Producto único y datos para resolver la pregunta de forma determinística."""

    product_id: str
    name: str
    warehouse: WarehouseOut | None = None
    pickup: bool = False
    specs: tuple[tuple[str, str], ...] = ()


# Busca nombres completos o la combinación marca + número final y conserva las ambigüedades.
def _named_products(products: Iterable[Product], text: str) -> list[Product]:
    """Identifica referencias como Vector 560 → Vector Air 560."""
    matches: list[Product] = []
    for product in products:
        name = normalize_text(product.name)
        words = name.split()
        aliases = [name, product.product_id.lower()]
        if len(words) >= 3 and words[-1].isdigit():
            aliases.append(f"{words[0]} {words[-1]}")
        if any(_contains(text, alias) for alias in aliases):
            matches.append(product)
    return matches


# Coincidencia de frase completa, no de subcadena (560 no coincide con 5600).
def _contains(text: str, phrase: str) -> bool:
    """Detecta una referencia literal ya normalizada."""
    return bool(phrase and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text))


# Normaliza signos repetidos al final y el conector habitual de una repregunta.
def _question_text(message: str) -> str:
    """Mantiene los signos internos para distinguir pedidos múltiples."""
    return " ".join(normalize_text(message).lstrip("¿¡").rstrip("?! .").split()).removeprefix("y ")


# Convierte un límite expresado por el usuario en un máximo inclusivo en centavos.
def _price_ceiling(match: re.Match[str]) -> float | None:
    """Conserva la diferencia entre «menos de» y «hasta»."""
    price = parse_amount(match["amount"])
    if price is None or not 0 <= price <= catalog.MAX_PRICE_FILTER:
        return None
    cents = to_cents(price) - (1 if match["limit"] in {"menos de", "por debajo de"} else 0)
    return from_cents(max(0, cents))


# Lee un tope inequívoco para proteger la búsqueda y la respuesta del modelo.
def requested_price_ceiling(message: str) -> float | None:
    """Devuelve el máximo en USD cuando aparece un solo límite explícito."""
    text = _question_text(message)
    matches = [
        match for match in EXPLICIT_PRICE_CAP.finditer(text)
        if match["prefix"] or match["suffix"] or (match["limit"] != "tengo" and not NON_PRICE_UNIT.match(text, match.end()))
    ]
    return _price_ceiling(matches[0]) if len(matches) == 1 else None


# Reconoce pedidos explícitos de ordenar por el menor precio.
def asks_for_lowest_price(message: str) -> bool:
    """Mantiene esta preferencia por encima del objetivo implícito."""
    return bool(LOWEST_PRICE.search(_question_text(message)))


# Detecta un objetivo distinto del máximo para preservar la preferencia indicada.
def requested_price_target(message: str) -> float | None:
    """Devuelve el precio aproximado explícito en USD."""
    text = _question_text(message)
    match = PRICE_TARGET.search(text)
    if not match or (not (match["prefix"] or match["suffix"]) and text[match.end():].strip(" ,?!")):
        return None
    amount = parse_amount(match["amount"])
    return amount if amount is not None and 0 <= amount <= catalog.MAX_PRICE_FILTER else None


# Arma la búsqueda inicial de auriculares para música con el presupuesto solicitado.
def music_budget_search_args(message: str) -> dict[str, str | float | bool] | None:
    """Filtra por música y stock antes de ordenar los candidatos por precio."""
    text = _question_text(message)
    match = MUSIC_SEARCH[0].fullmatch(text) or MUSIC_SEARCH[1].fullmatch(text)
    cap = _price_ceiling(match) if match is not None and match["amount"] else None
    if cap is None:
        return None
    return {
        "query": "headphones for music", "category": "Headphones", "recommended_use": "music",
        "in_stock_only": True, "max_price": cap,
    }


# Detecta búsquedas puntuales que solo especifican auriculares, uso y un presupuesto opcional.
def air_search_args(message: str) -> dict[str, str | float | bool] | None:
    """Envía los filtros explícitos a la búsqueda sin tener que interpretar texto del modelo."""
    text = _question_text(message)
    match = AIR_SEARCH[0].fullmatch(text) or AIR_SEARCH[1].fullmatch(text)
    if match is None:
        return None
    args: dict[str, str | float | bool] = {
        "query": "headphones for air travel", "category": "Headphones", "for_air_travel": True, "in_stock_only": True,
    }
    amount = match["amount"]
    if amount is not None:
        cap = _price_ceiling(match)
        if cap is None:
            return None
        args["max_price"] = cap
    return args


# Conserva el uso y el tope de la búsqueda de música al refinar su precio objetivo.
def music_price_refinement(
    message: str, recent_user_messages: Iterable[str],
) -> tuple[dict[str, str | float | bool], bool] | None:
    """Devuelve los argumentos de una nueva búsqueda y si pide subir el precio anterior."""
    refinement = PRICE_REFINEMENT.fullmatch(_question_text(message))
    if refinement is None:
        return None
    target = parse_amount(refinement["target"])
    cap = parse_amount(refinement["cap"]) if refinement["cap"] else None
    for previous in recent_user_messages:
        text = _question_text(previous)
        earlier = PRICE_REFINEMENT.fullmatch(text)
        if earlier is not None:
            if cap is None and earlier["cap"]:
                cap = parse_amount(earlier["cap"])
            continue
        base = MUSIC_SEARCH[0].fullmatch(text) or MUSIC_SEARCH[1].fullmatch(text)
        if base is None:
            return None
        if cap is None and base["amount"]:
            cap = _price_ceiling(base)
        if target is None or max(target, cap or 0) > catalog.MAX_PRICE_FILTER:
            return None
        args: dict[str, str | float | bool] = {
            "query": "headphones for music", "category": "Headphones", "recommended_use": "music",
            "in_stock_only": True, "target_price": target,
        }
        if cap is not None:
            args["max_price"] = cap
        return args, bool(refinement["higher"])
    return None


# Usa el producto nombrado por el usuario o el que se mostró, si hay un único candidato.
def _pickup_context(
    products: list[Product], recent_user_messages: Iterable[str], shown_product_ids: Collection[str],
) -> list[Product]:
    """Omite repreguntas de retiro sin producto y corta al cambiar de tema."""
    shown = [product for product in products if product.product_id in shown_product_ids]
    if len(shown) > 1:
        return shown
    for message in recent_user_messages:
        text = _question_text(message)
        matches = _named_products(products, text)
        if matches:
            return matches
        pickup = PICKUP_QUESTION.match(text)
        if PICKUP_WHERE.fullmatch(text):
            continue
        if not pickup or (text[pickup.end():] and not text[pickup.end():].startswith(" en ")):
            break
    return shown


# Reconoce consultas puntuales y pide aclaración cuando falta un producto o depósito para el retiro.
def resolve_catalog_question(
    db: Session, message: str, *, recent_user_messages: Iterable[str] = (), shown_product_ids: Collection[str] = (),
) -> CatalogQuestion | str | None:
    """Identifica la consulta, devuelve una pregunta aclaratoria o delega al agente."""
    text = _question_text(message)
    wants_stock = bool(STOCK_QUESTION.match(text))
    stock_with_location = bool(LOCATION_REFERENCE.search(text) and STOCK_QUESTION.search(text))
    pickup = PICKUP_QUESTION.match(text)
    pickup_where = PICKUP_WHERE.fullmatch(text)
    wants_air_advice = bool(ADVICE_QUESTION.match(text) and AIR_TRAVEL.search(text))
    specs = ()
    if not (wants_stock or pickup or pickup_where or wants_air_advice) and SPEC_VERB.search(text) and not SPEC_SEARCH.search(text):
        specs = tuple((key, label) for pattern, key, label in SPEC_ATTRIBUTES if pattern.search(text))
    if not (wants_stock or stock_with_location or pickup or pickup_where or wants_air_advice or specs) or OTHER_REQUEST.search(text) or "?" in text:
        return None
    warehouse = None
    location_names: set[str] = set()
    if wants_stock or stock_with_location or pickup or pickup_where:
        locations = []
        for candidate in catalog.list_warehouses(db):
            names = {normalize_text(value) for value in (candidate.name, candidate.city, candidate.department)}
            if any(_contains(text, name) for name in names):
                locations.append((candidate, names))
        if len(locations) == 1:
            if stock_with_location and not (wants_stock or pickup or pickup_where):
                return None
            warehouse, location_names = locations[0]
        elif locations or not pickup_where:
            if stock_with_location:
                return "¿En qué depósito querés consultar el stock? Indicá uno de los depósitos del catálogo."
            return "¿En qué depósito querés consultar el retiro?" if pickup or pickup_where else None
    products = list(db.scalars(select(Product)))
    matches = _named_products(products, text)
    if pickup_where and not pickup and not matches:
        reference = " ".join(filter(None, (pickup_where["before"], pickup_where["after"])))
        for name in sorted(location_names, key=len, reverse=True):
            if reference == f"en {name}" or reference.endswith(f" en {name}"):
                reference = reference[:-len(f"en {name}")].strip()
                break
        reference = re.sub(r"^(?:el|la|los|las) ", "", reference)
        if reference:
            matches = [
                product for product in products
                if product.product_id in shown_product_ids and normalize_text(product.brand.name) == reference
            ]
        else:
            matches = _pickup_context(products, recent_user_messages, shown_product_ids)
    if pickup and not matches and text[pickup.end():] in {f" en {name}" for name in location_names}:
        matches = _pickup_context(products, recent_user_messages, shown_product_ids)
    if len(matches) != 1:
        return "¿De qué producto querés consultar el retiro?" if pickup or pickup_where else None
    product = matches[0]
    if warehouse is None and not pickup_where and not specs and "air travel" not in {item.casefold() for item in catalog.split_list(product.not_recommended_for)}:
        return None
    return CatalogQuestion(product.product_id, product.name, warehouse, pickup=bool(pickup or pickup_where), specs=specs)
