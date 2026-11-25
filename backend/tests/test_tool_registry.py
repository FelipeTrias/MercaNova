"""Tests del contrato de tools: registro, permisos por rol y ejecución segura (sin LLM ni loop real)."""

from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.assistant.tools import build_registry
from app.assistant.tools.base import ToolContext, ToolDefinitionError, ToolRegistry, ToolSpec
from app.errors import ConflictError
from tests.fakes import FakeLLM


class EchoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1, le=20)


def _echo(args: EchoArgs, ctx: ToolContext) -> dict[str, Any]:
    if args.quantity == 13:
        raise ConflictError("Solo hay 2 unidades disponibles.", code="INSUFFICIENT_STOCK")
    if args.quantity == 20:
        raise RuntimeError("explotó la base")
    return {"product_id": args.product_id, "quantity": args.quantity, "session_id": ctx.session_id}


ECHO = ToolSpec(
    name="echo_product",
    description="Devuelve el producto y la cantidad recibidos. Solo para tests del registro de tools.",
    args_model=EchoArgs,
    handler=_echo,
)
ADMIN_ONLY = ToolSpec(
    name="update_price_admin",
    description="Cambia el precio de un producto. Tool de administración que el asistente nunca debe ver.",
    args_model=EchoArgs,
    handler=_echo,
    allowed_roles=frozenset({"admin"}),
)


@pytest.fixture
def ctx(db_session: Session) -> ToolContext:
    return ToolContext(db=db_session, session_id="session-0001", run_id="run-test")


@pytest.fixture
def registry() -> ToolRegistry:
    return build_registry([ECHO, ADMIN_ONLY])


def test_execute_valida_y_ejecuta_la_tool(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = registry.execute("echo_product", {"product_id": " MN-TST-0001 ", "quantity": 2}, ctx)

    assert result.ok
    assert result.data == {"product_id": "MN-TST-0001", "quantity": 2, "session_id": "session-0001"}
    assert result.duration_ms >= 0


def test_execute_acepta_argumentos_como_string_json(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = registry.execute("echo_product", '{"product_id": "MN-TST-0001"}', ctx)

    assert result.ok


def test_tool_inexistente_vuelve_como_error(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = registry.execute("create_order", {}, ctx)

    assert not result.ok
    assert result.error_code == "UNKNOWN_TOOL"
    assert "echo_product" in (result.error or "")


def test_tool_de_admin_no_se_ejecuta_para_el_cliente(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = registry.execute("update_price_admin", {"product_id": "MN-TST-0001"}, ctx)

    assert not result.ok
    assert result.error_code == "FORBIDDEN_TOOL"


def test_el_cliente_no_ve_el_schema_de_tools_de_admin(registry: ToolRegistry) -> None:
    names = [schema["function"]["name"] for schema in registry.schemas_for("customer")]

    assert names == ["echo_product"]


@pytest.mark.parametrize(
    "arguments",
    [{"quantity": 1}, {"product_id": "MN-TST-0001", "quantity": 0}, {"product_id": "MN-TST-0001", "extra": True}, "{no es json", "[1, 2]"],
)
def test_argumentos_invalidos_vuelven_como_error(registry: ToolRegistry, ctx: ToolContext, arguments: Any) -> None:
    result = registry.execute("echo_product", arguments, ctx)

    assert not result.ok
    assert result.error_code == "INVALID_ARGUMENTS"


def test_error_de_negocio_vuelve_con_su_mensaje(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = registry.execute("echo_product", {"product_id": "MN-TST-0001", "quantity": 13}, ctx)

    assert not result.ok
    assert result.error_code == "INSUFFICIENT_STOCK"
    assert result.to_model_payload() == {"error": "Solo hay 2 unidades disponibles.", "code": "INSUFFICIENT_STOCK"}


def test_error_inesperado_no_rompe_y_no_filtra_detalles(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = registry.execute("echo_product", {"product_id": "MN-TST-0001", "quantity": 20}, ctx)

    assert not result.ok
    assert result.error_code == "TOOL_INTERNAL_ERROR"
    assert "explotó" not in (result.error or "")


def test_function_schema_sale_del_modelo_pydantic() -> None:
    schema = ECHO.function_schema()

    assert schema["type"] == "function"
    assert schema["function"]["name"] == "echo_product"
    assert schema["function"]["parameters"]["required"] == ["product_id"]
    assert schema["function"]["parameters"]["additionalProperties"] is False


@pytest.mark.parametrize("name", ["get_data", "GetPrice", "x", "query"])
def test_registro_rechaza_nombres_genericos_o_mal_formados(name: str) -> None:
    with pytest.raises(ToolDefinitionError):
        ToolRegistry().register(ToolSpec(name=name, description=ECHO.description, args_model=EchoArgs, handler=_echo))


def test_registro_rechaza_descripcion_vaga_y_duplicados() -> None:
    registry = ToolRegistry()
    with pytest.raises(ToolDefinitionError, match="descripción"):
        registry.register(ToolSpec(name="echo_product", description="Hace algo.", args_model=EchoArgs, handler=_echo))
    registry.register(ECHO)
    with pytest.raises(ToolDefinitionError, match="Ya hay"):
        registry.register(ECHO)


def test_registro_exige_argumentos_estrictos() -> None:
    class LooseArgs(BaseModel):
        product_id: str

    with pytest.raises(ToolDefinitionError, match="extra='forbid'"):
        ToolRegistry().register(ToolSpec(name="loose_tool", description=ECHO.description, args_model=LooseArgs, handler=_echo))


def test_tool_call_del_fake_llm_se_ejecuta_con_el_registro(registry: ToolRegistry, ctx: ToolContext) -> None:
    llm = FakeLLM([FakeLLM.tool_call("echo_product", '{"product_id": "MN-TST-0001", "quantity": 3}')])

    response = llm.chat([], tools=registry.schemas_for("customer"))
    call = response.tool_calls[0]
    result = registry.execute(call.name, call.parsed_arguments(), ctx)

    assert result.ok
    assert result.data is not None and result.data["quantity"] == 3
    assert llm.calls[0]["tools"][0]["function"]["name"] == "echo_product"
