"""compare_products (Asistir): los datos salen de la base, nunca del modelo."""

from sqlalchemy.orm import Session

from app.assistant.tools import build_registry
from app.assistant.tools.base import ToolContext
from app.assistant.tools.compare_tools import TOOLS
from app.db.models import ProductSpec
from tests.catalog_data import seed_small_catalog


def _ctx(db: Session, role: str = "customer") -> ToolContext:
    return ToolContext(db=db, session_id="sess-compare", run_id="run-test", role=role)


def _seed(db: Session) -> None:
    seed_small_catalog(db)
    db.add_all(
        [
            ProductSpec(product_id="MN-HEA-0001", attribute_group="Audio", attribute_name="Driver", value_text=None, value_number=40, unit="mm"),
            ProductSpec(product_id="MN-HEA-0002", attribute_group="Audio", attribute_name="Driver", value_text=None, value_number=50, unit="mm"),
            ProductSpec(product_id="MN-HEA-0001", attribute_group="Battery", attribute_name="Battery life", value_text="30 h", value_number=None, unit=None),
        ]
    )
    db.commit()


def test_compara_con_precio_stock_y_specs_de_la_base(db_session: Session) -> None:
    _seed(db_session)

    result = build_registry(TOOLS).execute("compare_products", {"product_ids": ["MN-HEA-0001", "MN-HEA-0002"]}, _ctx(db_session))

    assert result.ok, result.error
    first, second = result.data["products"]
    assert (first["product_id"], first["price"]) == ("MN-HEA-0001", "US$ 150,00")
    assert second["price"] == "US$ 90,00"
    assert first["features"] == [{"attribute": "Driver", "value": "40 mm"}]  # "Battery life" solo lo tiene uno
    assert second["features"] == [{"attribute": "Driver", "value": "50 mm"}]


def test_un_solo_producto_valido_es_error_como_tool_result(db_session: Session) -> None:
    _seed(db_session)

    result = build_registry(TOOLS).execute("compare_products", {"product_ids": ["MN-HEA-0001", "MN-XXX-9999"]}, _ctx(db_session))

    assert not result.ok
    assert "al menos 2 productos" in (result.error or "")


def test_argumentos_invalidos_vuelven_como_error(db_session: Session) -> None:
    _seed(db_session)
    registry = build_registry(TOOLS)

    assert not registry.execute("compare_products", {"product_ids": ["MN-HEA-0001"]}, _ctx(db_session)).ok
    assert not registry.execute("compare_products", {"product_ids": ["hola", "chau"]}, _ctx(db_session)).ok


def test_rol_sin_permiso_es_rechazado(db_session: Session) -> None:
    _seed(db_session)

    result = build_registry(TOOLS).execute("compare_products", {"product_ids": ["MN-HEA-0001", "MN-HEA-0002"]}, _ctx(db_session, role="guest"))

    assert not result.ok


def test_get_related_products_quedo_fuera_del_alcance() -> None:
    names = {schema["function"]["name"] for schema in build_registry().schemas_for("customer")}
    assert "compare_products" in names
    assert "get_related_products" not in names
