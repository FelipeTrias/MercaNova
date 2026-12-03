"""Arma el documento de texto que se indexa por producto, leído de SQLite (D-17).

Solo contenido estático: nombre, marca, categoría, descripciones, usos recomendados, features, tags y specs.
Nunca precio ni stock (D-06). `not_recommended_for` tampoco entra al texto embebido: si entrara, una consulta
"para gaming" se acercaría a productos que dicen "no recomendado para gaming" (D-25). Ese campo lo recibe el
modelo en el resultado de la tool para advertir al usuario.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Product
from app.services.catalog import format_spec_value, split_list


@dataclass(frozen=True)
class ProductDocument:
    """Documento del índice: id, texto a embeber y metadata filtrable (sin precio ni stock)."""

    product_id: str
    text: str
    metadata: dict[str, str | bool]


# Convierte un producto (con marca y specs cargadas) en su documento.
def build_product_document(product: Product) -> ProductDocument:
    """Devuelve el texto en inglés (idioma del catálogo) con las secciones del producto."""
    lines = [
        f"Product: {product.name}",
        f"Brand: {product.brand.name}",
        f"Category: {product.category} / {product.subcategory}",
        f"Summary: {product.short_description}",
        f"Description: {product.description}",
    ]
    if recommended := split_list(product.recommended_for):
        lines.append(f"Recommended for: {', '.join(recommended)}")
    if features := split_list(product.key_features):
        lines.append(f"Key features: {', '.join(features)}")
    if tags := split_list(product.tags):
        lines.append(f"Tags: {', '.join(tags)}")
    specs = [f"{spec.attribute_name}: {format_spec_value(spec.value_text, spec.value_number, spec.unit)}" for spec in product.specs]
    if specs:
        lines.append(f"Specs: {'; '.join(specs)}")
    metadata: dict[str, str | bool] = {
        "product_id": product.product_id,
        "category": product.category,
        "brand": product.brand.name,
        "active": product.active,
    }
    return ProductDocument(product_id=product.product_id, text="\n".join(lines), metadata=metadata)


# Documentos de todos los productos de la base (activos e inactivos: el filtro de activos se aplica en SQL).
def build_catalog_documents(db: Session) -> list[ProductDocument]:
    """Lee products + brands + product_specs y devuelve un documento por producto."""
    products = db.scalars(
        select(Product).options(selectinload(Product.brand), selectinload(Product.specs)).order_by(Product.product_id)
    ).all()
    return [build_product_document(product) for product in products]
