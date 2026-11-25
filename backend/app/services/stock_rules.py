"""Reglas compartidas de stock y dinero (base común: las usan Descubrir, Asistir y Comprar)."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

StockStatus = Literal["in_stock", "low_stock", "out_of_stock"]

# Misma regla que el dataset por depósito: 0 = Out of stock, 1-2 = Low stock, 3+ = In stock.
LOW_STOCK_MAX = 2

DATASET_STATUS_LABELS: dict[StockStatus, str] = {
    "in_stock": "In stock",
    "low_stock": "Low stock",
    "out_of_stock": "Out of stock",
}


# Calcula el estado de stock a partir de la cantidad disponible.
def stock_status(available: int) -> StockStatus:
    """Devuelve in_stock, low_stock u out_of_stock según la cantidad disponible."""
    if available < 0:
        raise ValueError(f"La cantidad disponible no puede ser negativa (se recibió {available}).")
    if available == 0:
        return "out_of_stock"
    if available <= LOW_STOCK_MAX:
        return "low_stock"
    return "in_stock"


# Convierte un monto en USD (float o Decimal) a centavos enteros, redondeando al centavo.
def to_cents(amount: float | Decimal) -> int:
    """Pasa dólares a centavos sin errores de punto flotante."""
    return int((Decimal(str(amount)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# Convierte centavos a USD para exponer en la API.
def from_cents(cents: int) -> float:
    """Pasa centavos a dólares con dos decimales."""
    return float(Decimal(cents) / 100)
