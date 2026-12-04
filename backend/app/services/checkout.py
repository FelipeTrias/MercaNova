"""Preview del checkout con token de confirmación (recorrido Comprar, RF-11 y RF-12).

El preview valida el carrito contra el precio y el stock actuales y guarda una foto de las líneas. El token es el ID
de operación: `POST /api/orders` lo usa para confirmar exactamente lo que el usuario vio (ver services/orders.py).
"""

import json
import secrets
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import CartItem, CheckoutPreview, Price, Product
from app.errors import ConflictError, DomainError
from app.schemas.commerce import CheckoutLineOut, CheckoutPreviewOut
from app.services.inventory import available_by_product
from app.services.stock_rules import from_cents

TOKEN_BYTES = 16  # 32 caracteres hex, entra en el String(64) de la tabla


class CheckoutError(DomainError):
    """El checkout no se puede iniciar (carrito vacío)."""

    code = "EMPTY_CART"


class CartNotPurchasableError(ConflictError):
    """Alguna línea del carrito no se puede comprar (sin stock suficiente o producto inactivo)."""

    code = "INSUFFICIENT_STOCK"


@dataclass(frozen=True)
class CheckoutLine:
    """Línea validada con el precio actual en centavos (es lo que se guarda en lines_json)."""

    product_id: str
    name: str
    quantity: int
    unit_price_cents: int

    @property
    def line_total_cents(self) -> int:
        """Precio unitario por cantidad."""
        return self.unit_price_cents * self.quantity


def utcnow() -> datetime:
    """Hora actual en UTC sin tzinfo (así se guarda en SQLite)."""
    return datetime.now(UTC).replace(tzinfo=None)


# Lee el carrito y lo valida contra el estado actual. Lanza si está vacío o si alguna línea no se puede comprar.
def current_lines(db: Session, session_id: str) -> list[CheckoutLine]:
    """Devuelve las líneas con precio actual o lanza CheckoutError / CartNotPurchasableError."""
    if not session_id.strip():
        raise ValueError("session_id no puede estar vacío.")
    rows = db.execute(
        select(CartItem, Product, Price)
        .join(Product, Product.product_id == CartItem.product_id)
        .join(Price, Price.product_id == CartItem.product_id)
        .where(CartItem.session_id == session_id)
        .order_by(CartItem.id)
    ).all()
    if not rows:
        raise CheckoutError("El carrito está vacío. Agregá productos antes de ir al checkout.", status_code=400)
    available = available_by_product(db, [item.product_id for item, _, _ in rows])
    problems = [
        {
            "product_id": product.product_id,
            "name": product.name,
            "requested": item.quantity,
            "available": available[product.product_id],
            "reason": "inactive" if not product.active else "insufficient_stock",
        }
        for item, product, _ in rows
        if not product.active or item.quantity > available[product.product_id]
    ]
    if problems:
        _raise_not_purchasable(problems)
    return [
        CheckoutLine(product_id=product.product_id, name=product.name, quantity=item.quantity, unit_price_cents=price.current_price_cents)
        for item, product, price in rows
    ]


def _raise_not_purchasable(problems: list[dict]) -> None:
    """Lanza 409 con la lista de líneas con problema en data.lines."""
    names = ", ".join(problem["name"] for problem in problems)
    if any(problem["reason"] == "inactive" for problem in problems):
        raise CartNotPurchasableError(
            f"Hay productos que ya no están a la venta en tu carrito: {names}. Sacalos para continuar.",
            code="PRODUCT_INACTIVE",
            data={"lines": problems},
        )
    raise CartNotPurchasableError(
        f"No hay stock suficiente de: {names}. Ajustá las cantidades en el carrito.", data={"lines": problems}
    )


# Convierte la foto guardada de vuelta en líneas (para comparar con el estado actual al confirmar).
def snapshot_lines(preview: CheckoutPreview) -> list[CheckoutLine]:
    """Lee lines_json."""
    return [CheckoutLine(**line) for line in json.loads(preview.lines_json)]


# Arma la respuesta del preview a partir de la fila guardada.
def to_preview_out(preview: CheckoutPreview) -> CheckoutPreviewOut:
    """Convierte CheckoutPreview en CheckoutPreviewOut (montos en USD)."""
    lines = snapshot_lines(preview)
    return CheckoutPreviewOut(
        confirmation_token=preview.token,
        expires_at=preview.expires_at.replace(tzinfo=UTC),
        lines=[
            CheckoutLineOut(
                product_id=line.product_id,
                name=line.name,
                quantity=line.quantity,
                unit_price=from_cents(line.unit_price_cents),
                line_total=from_cents(line.line_total_cents),
            )
            for line in lines
        ],
        total=from_cents(preview.total_cents),
    )


# Valida el carrito y crea un preview nuevo con token de corta vida.
def create_preview(db: Session, session_id: str, *, now: datetime | None = None, ttl_seconds: int | None = None) -> CheckoutPreviewOut:
    """Guarda la foto validada del carrito y devuelve el resumen con confirmation_token."""
    lines = current_lines(db, session_id)
    created_at = now or utcnow()
    ttl = ttl_seconds if ttl_seconds is not None else get_settings().checkout_token_ttl_seconds
    if ttl < 1:
        raise ValueError(f"El TTL del token tiene que ser positivo (se recibió {ttl}).")
    preview = CheckoutPreview(
        token=secrets.token_hex(TOKEN_BYTES),
        session_id=session_id,
        lines_json=json.dumps([asdict(line) for line in lines]),
        total_cents=sum(line.line_total_cents for line in lines),
        created_at=created_at,
        expires_at=created_at + timedelta(seconds=ttl),
        used_at=None,
    )
    db.add(preview)
    db.commit()
    return to_preview_out(preview)
