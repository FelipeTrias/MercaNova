"""Catálogo chico para los tests de Descubrir (sobre make_product de la base común)."""

from sqlalchemy.orm import Session

from app.db.models import Category, Product, ProductRelation, ProductSpec
from tests.factories import make_brand, make_product


# Carga 5 productos variados, categorías, una marca extra, specs y una relación.
def seed_small_catalog(db: Session) -> None:
    """Deja la base con productos de Headphones, Monitors y uno inactivo."""
    make_brand(db, "BR-AET", "Aether")
    db.add_all(
        [
            Category(subcategory_id="SC-HEA-1", category_id="CAT-HEA", category_name="Headphones", subcategory_name="Wireless", department="Audio", sort_order=1),
            Category(subcategory_id="SC-HEA-2", category_id="CAT-HEA", category_name="Headphones", subcategory_name="Gaming", department="Audio", sort_order=2),
            Category(subcategory_id="SC-MON-1", category_id="CAT-MON", category_name="Monitors", subcategory_name="Office", department="Computing", sort_order=3),
        ]
    )
    make_product(db, "MN-HEA-0001", name="Calm Office Headphones", price=150, stock={"WH-1": 5, "WH-2": 2}, brand_id="BR-AET")
    make_product(db, "MN-HEA-0002", name="Blaster Gaming Headphones", price=90, stock={"WH-1": 1})
    make_product(db, "MN-HEA-0003", name="Budget Headphones", price=30, stock={"WH-1": 0})
    make_product(db, "MN-MON-0001", name="Flux Vision 24 Monitor", category="Monitors", price=250, stock={"WH-1": 10})
    make_product(db, "MN-HEA-0009", name="Retired Headphones", price=50, stock={"WH-1": 4}, active=False)
    _describe(db, "MN-HEA-0001", "Headphones for office calls and travel with noise cancelling.", "office work; video calls", "gaming")
    _describe(db, "MN-HEA-0002", "Gaming headphones with loud bass.", "gaming", "office calls")
    _describe(db, "MN-MON-0001", "Monitor for office work.", "office work", None)
    db.add_all(
        [
            ProductSpec(product_id="MN-MON-0001", attribute_group="Display", attribute_name="Screen size", value_text=None, value_number=24.0, unit="in"),
            ProductSpec(product_id="MN-MON-0001", attribute_group="Display", attribute_name="Resolution", value_text="2560x1440", value_number=None, unit=None),
            ProductRelation(product_id="MN-HEA-0001", related_product_id="MN-HEA-0002", relation_type="alternative_to", strength=0.8),
            ProductRelation(product_id="MN-HEA-0001", related_product_id="MN-HEA-0009", relation_type="alternative_to", strength=0.9),
        ]
    )
    db.commit()


def _describe(db: Session, product_id: str, description: str, recommended: str, not_recommended: str | None) -> None:
    product = db.get(Product, product_id)
    assert product is not None
    product.short_description = description
    product.description = description
    product.recommended_for = recommended
    product.not_recommended_for = not_recommended
    db.flush()

