"""Interpreta pedidos directos de carrito a partir del mensaje del usuario."""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.guardrails import normalize_text
from app.db.models import Product

ADD_VERB = r"(?:(?:agreg|anad|sum|pon|met|ech|inclu)(?:a|e|i|as|es|ir|ar|er)?|agregues?|pongas?|incluyas?)"
ADD_REQUEST = re.compile(
    rf"^(?:(?:quiero|necesito|quisiera) (?:que )?|(?:me )?(?:podes|podrias|puedes) |por favor,? )?"
    rf"(?:me )?(?P<verb>{ADD_VERB})(?:me)?(?P<pronoun>los?|las?)?\b"
)
PURCHASE_WITH_ADD = re.compile(rf"^quiero comprar (?P<target>.+), {ADD_VERB}(?:los?|las?)$")
CART_PHRASE = re.compile(r"(?<!\S)(?:al|a (?:mi|el)|en (?:mi|el)) (?P<word>[a-z]+),?(?= |$)")
CARDINALS = {
    word: number for number, word in enumerate(
        "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
        "dieciseis diecisiete dieciocho diecinueve veinte".split()
    )
}
CARDINALS.update(un=1, una=1, treinta=30, cuarenta=40, cincuenta=50, cien=100)
NUMBER = rf"(?:[+-]?[0-9]+(?:[.,][0-9]+)?|{'|'.join(CARDINALS)})"
QUANTITY = re.compile(rf"^(?P<number>{NUMBER})(?= |$)(?: unidad(?:es)?(?= |$))?(?: mas(?= |$))?(?: (?:de|del)(?= |$))? *")
ORDINALS = {word: number for number, word in enumerate(("primer", "segund", "tercer", "cuart", "quint"), 1)}
POSITION = re.compile(r"^(?:opcion )?(?P<ordinal>primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]|ultimo|ultima)$")
REFERENCE = re.compile(r"^(?:el|la|los|las|un|unos|unas|del?|auricular(?:es)?|headphones?) +")
SKU_SUFFIX = re.compile(r"^(.+) \((mn-[a-z]{3}-[0-9]{4})\)$")
POLITE_END = re.compile(r"(?:,? por favor|,? porfa)$")


@dataclass(frozen=True)
class CartRequest:
    """Producto resuelto y unidades, o campos vacíos cuando se necesita aclarar."""

    product_id: str | None
    quantity: int | None
    suggestion: tuple[str, str] | None = None
    already_added: bool = False


@dataclass(frozen=True)
class CartContinuation:
    """Datos del último turno para resolver una respuesta breve sobre ese agregado."""

    quantity: int
    shown_ids: list[str]
    suggestion_id: str | None = None
    added_product_id: str | None = None


# Busca un nombre, SKU o alias corto completo. Conserva las coincidencias ambiguas.
def _matching_products(db: Session, reference: str, shown_ids: list[str]) -> tuple[list[str], tuple[str, str] | None]:
    """Resuelve, por ejemplo, Nimbus 805 y Nimbus Sound 805 (MN-HDP-0025)."""
    annotated = SKU_SUFFIX.fullmatch(reference)
    sku = annotated[2] if annotated else reference
    if re.fullmatch(r"mn-[a-z]{3}-[0-9]{4}", sku):
        product = db.get(Product, sku.upper())
        if product is None:
            return [], None
        matches = [product.product_id] if annotated is None or normalize_text(product.name) == annotated[1] else []
        return matches, None
    matches: list[str] = []
    shown_prefixes: list[str] = []
    nearby: list[tuple[str, str]] = []
    for product_id, name in db.execute(select(Product.product_id, Product.name)):
        normalized = normalize_text(name)
        words = normalized.split()
        if reference == normalized or (len(words) >= 3 and words[-1].isdigit() and reference == f"{words[0]} {words[-1]}"):
            matches.append(product_id)
        if product_id in shown_ids and normalized.startswith(f"{reference} "):
            shown_prefixes.append(product_id)
        if (not shown_ids or product_id in shown_ids) and len(reference) >= 8 and _one_edit_apart(reference, normalized):
            nearby.append((product_id, name))
    return matches or shown_prefixes, nearby[0] if len(nearby) == 1 else None


# Solo sugiere nombres a una inserción, omisión, sustitución o transposición adyacente.
def _one_edit_apart(first: str, second: str) -> bool:
    """Compara el texto completo, incluido cualquier número del modelo."""
    if abs(len(first) - len(second)) > 1 or first == second:
        return False
    if len(first) > len(second):
        first, second = second, first
    index = next((i for i, pair in enumerate(zip(first, second)) if pair[0] != pair[1]), len(first))
    if len(first) != len(second):
        return first[index:] == second[index + 1:]
    return first[index + 1:] == second[index + 1:] or (
        first[index:index + 2] == second[index:index + 2][::-1] and first[index + 2:] == second[index + 2:]
    )


# Ubica la frase de destino aunque esté en medio del pedido o tenga una errata.
def _cart_phrase(target: str) -> re.Match[str] | None:
    """Busca la palabra carrito después de una preposición de destino."""
    return next(
        (match for match in CART_PHRASE.finditer(target) if match["word"] == "carrito" or _one_edit_apart(match["word"], "carrito")),
        None,
    )


# Resuelve una referencia completa y conserva sugerencias solo para la aclaración.
def _resolve_target(db: Session, target: str, shown_ids: list[str], fallback_id: str | None, quantity: int) -> CartRequest:
    """Interpreta una posición o un nombre sin completar referencias parciales ambiguas."""
    while (prefix := REFERENCE.match(target)) is not None:
        target = target[prefix.end():]
    if target in {"ese", "esa", "esos", "esas", "este", "esta", "mismo", "misma"}:
        return CartRequest(fallback_id, quantity)
    position = POSITION.fullmatch(target)
    if position:
        ordinal = position["ordinal"]
        index = -1 if ordinal.startswith("ultim") else ORDINALS[ordinal.rstrip("oa")] - 1
        return CartRequest(shown_ids[index] if shown_ids and index < len(shown_ids) else None, quantity)
    matches, suggestion = _matching_products(db, target, shown_ids)
    if len(matches) == 1:
        return CartRequest(matches[0], quantity)
    return CartRequest(None, quantity, suggestion if not matches else None)


# Interpreta la respuesta a una aclaración o el nombre repetido tras un agregado.
def _continue_cart_request(db: Session, text: str, context: CartContinuation) -> CartRequest | None:
    """Solo reanuda la escritura con una referencia exacta o una confirmación explícita."""
    if text in {"si", "si por favor"} and context.suggestion_id is not None:
        return CartRequest(context.suggestion_id, context.quantity)
    request = _resolve_target(db, text, context.shown_ids, None, context.quantity)
    if context.added_product_id is not None:
        return CartRequest(request.product_id, context.quantity, already_added=True) if request.product_id == context.added_product_id else None
    return request if request.product_id or request.suggestion else None


# Resuelve el pedido solo si apunta a un producto inequívoco.
def resolve_cart_request(
    db: Session, message: str, shown_ids: list[str], previous_cart_product: str | None,
    continuation: CartContinuation | None = None,
) -> CartRequest | None:
    """Reconoce un pedido de agregado y nunca elige entre varios candidatos."""
    text = " ".join(normalize_text(message).strip(" ¿?¡!.").split()).removeprefix("y ")
    text = POLITE_END.sub("", text)
    command = ADD_REQUEST.match(text)
    purchase = PURCHASE_WITH_ADD.fullmatch(text)
    if purchase is not None:
        target = purchase["target"]
    elif command is not None:
        target = text[command.end():].strip()
    else:
        return _continue_cart_request(db, text, continuation) if continuation is not None else None
    cart_phrase = _cart_phrase(target)
    if cart_phrase:
        target = " ".join(f"{target[:cart_phrase.start()]} {target[cart_phrase.end():]}".split())
    elif command and not command["verb"].startswith(("agreg", "anad")):
        return None
    if command and command["pronoun"]:
        target = target.removeprefix("con ")
    amount = QUANTITY.match(target)
    quantity = 1
    if amount:
        number = amount["number"]
        if number in CARDINALS:
            quantity = CARDINALS[number]
        elif re.fullmatch(r"[+-]?[0-9]+", number) and len(number) <= 9:
            quantity = int(number)
        else:
            return CartRequest(None, None)
        target = target[amount.end():]
    fallback_id = previous_cart_product or (shown_ids[0] if len(shown_ids) == 1 and continuation is None else None)
    if not target:
        return CartRequest(fallback_id if command and (command["pronoun"] or amount) else None, quantity)
    return _resolve_target(db, target, shown_ids, fallback_id, quantity)
