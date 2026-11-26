"""Contrato de las tools del asistente: definición, registro, permisos y ejecución segura (base común).

Regla: "el modelo propone, el software controla y ejecuta". `ToolRegistry.execute` nunca lanza excepciones:
tool inexistente, rol sin permiso, argumentos inválidos o errores de negocio vuelven como ToolResult con `error`,
para que el modelo los explique en vez de inventar (ver Skill mercanova-add-agent-tool).
"""

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from app.errors import DomainError

Role = Literal["customer", "admin"]

# Nombres explícitos en snake_case. Los genéricos están prohibidos (consejo de clase: nunca `get_data`).
TOOL_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
FORBIDDEN_TOOL_NAMES = frozenset({"get_data", "query", "run", "execute", "do_action", "tool", "action", "fetch"})
MIN_DESCRIPTION_CHARS = 30


class ToolDefinitionError(Exception):
    """La definición de una tool no cumple el contrato (error de programación, se detecta al registrar)."""


@dataclass(frozen=True)
class ToolContext:
    """Lo que una tool recibe además de sus argumentos. El rol lo fija el backend, nunca el modelo."""

    db: Session
    session_id: str
    run_id: str
    role: Role = "customer"


ToolHandler = Callable[[Any, ToolContext], dict[str, Any]]


@dataclass(frozen=True)
class ToolSpec:
    """Definición de una tool: nombre, descripción para el modelo, argumentos tipados y handler."""

    name: str
    description: str
    args_model: type[BaseModel]
    handler: ToolHandler
    allowed_roles: frozenset[Role] = field(default_factory=lambda: frozenset({"customer"}))
    # Campos del resultado que le sirven al modelo (contexto mínimo, D-22). Se aplica a las claves de los dicts en
    # cualquier nivel, también dentro de listas. None = sin filtro (el loop igual aplica la red de seguridad).
    model_fields: frozenset[str] | None = None
    # True si la tool no modifica estado: solo esas se reintentan ante errores transitorios (nunca add_to_cart).
    read_only: bool = False

    # Schema en formato function-calling (Ollama y OpenAI usan el mismo formato).
    def function_schema(self) -> dict[str, Any]:
        """Devuelve el schema que se le pasa al LLM."""
        parameters = self.args_model.model_json_schema()
        parameters.pop("title", None)
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": parameters}}


class ToolResult(BaseModel):
    """Resultado de ejecutar una tool: `data` si salió bien, `error` (en español) si no."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str
    ok: bool
    data: dict[str, Any] | None = None
    error: str | None = None
    error_code: str | None = None
    duration_ms: float = 0.0

    # Contenido que se le devuelve al modelo como mensaje de tool.
    def to_model_payload(self) -> dict[str, Any]:
        """Devuelve {"result": ...} o {"error": ...} para serializar en el mensaje de tool."""
        return {"result": self.data} if self.ok else {"error": self.error, "code": self.error_code}


class ToolRegistry:
    """Registro de tools disponibles y su ejecución validada."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    # Registra una tool validando su contrato.
    def register(self, spec: ToolSpec) -> None:
        """Agrega la tool; lanza ToolDefinitionError si el nombre o la descripción no cumplen las reglas."""
        if not TOOL_NAME_PATTERN.match(spec.name):
            raise ToolDefinitionError(f"Nombre de tool inválido '{spec.name}': usá snake_case explícito (ej. get_price_and_stock).")
        if spec.name in FORBIDDEN_TOOL_NAMES:
            raise ToolDefinitionError(f"El nombre '{spec.name}' es demasiado genérico: decí qué hace la tool.")
        if spec.name in self._tools:
            raise ToolDefinitionError(f"Ya hay una tool registrada con el nombre '{spec.name}'.")
        if len(spec.description.strip()) < MIN_DESCRIPTION_CHARS:
            raise ToolDefinitionError(f"La descripción de '{spec.name}' tiene que decir cuándo usarla (mínimo {MIN_DESCRIPTION_CHARS} caracteres).")
        if not spec.allowed_roles:
            raise ToolDefinitionError(f"La tool '{spec.name}' no tiene roles permitidos.")
        if spec.args_model.model_config.get("extra") != "forbid":
            raise ToolDefinitionError(f"El modelo de argumentos de '{spec.name}' tiene que usar extra='forbid'.")
        self._tools[spec.name] = spec

    @property
    def names(self) -> list[str]:
        """Nombres registrados, en orden de registro."""
        return list(self._tools)

    # Devuelve la definición de una tool, o None si no existe.
    def get(self, name: str) -> ToolSpec | None:
        """Busca una tool por nombre."""
        return self._tools.get(name)

    # Schemas de las tools que el rol tiene permitidas (lo único que ve el modelo).
    def schemas_for(self, role: Role) -> list[dict[str, Any]]:
        """Devuelve los schemas function-calling permitidos para el rol."""
        return [spec.function_schema() for spec in self._tools.values() if role in spec.allowed_roles]

    # Valida y ejecuta una tool pedida por el modelo. Nunca lanza: todo error vuelve en el ToolResult.
    def execute(self, name: str, arguments: dict[str, Any] | str | None, ctx: ToolContext) -> ToolResult:
        """Ejecuta la tool si existe, el rol la tiene permitida y los argumentos validan."""
        started = time.perf_counter()

        def fail(message: str, code: str) -> ToolResult:
            return ToolResult(tool_name=name, ok=False, error=message, error_code=code, duration_ms=_elapsed_ms(started))

        spec = self._tools.get(name)
        if spec is None:
            available = ", ".join(self.names) or "ninguna"
            return fail(f"La tool '{name}' no existe. Tools disponibles: {available}.", "UNKNOWN_TOOL")
        if ctx.role not in spec.allowed_roles:
            return fail(f"La tool '{name}' no está permitida para el rol '{ctx.role}'.", "FORBIDDEN_TOOL")
        try:
            raw = _normalize_arguments(arguments)
            args = spec.args_model.model_validate(raw)
        except ValueError as error:
            message = _describe_validation(error) if isinstance(error, ValidationError) else str(error)
            return fail(f"Argumentos inválidos para '{name}': {message}", "INVALID_ARGUMENTS")
        try:
            data = spec.handler(args, ctx)
        except DomainError as error:
            return fail(error.message, error.code)
        except Exception:  # noqa: BLE001  (cualquier falla interna vuelve al modelo como error genérico)
            return fail(f"Error interno al ejecutar '{name}'. No inventes el dato: avisale al usuario que no se pudo consultar.", "TOOL_INTERNAL_ERROR")
        return ToolResult(tool_name=name, ok=True, data=data, duration_ms=_elapsed_ms(started))


# Convierte los argumentos que mandó el modelo (dict, string JSON o nada) en un dict.
def _normalize_arguments(arguments: dict[str, Any] | str | None) -> dict[str, Any]:
    """Devuelve un dict o lanza ValueError si no es un objeto JSON."""
    if arguments is None:
        return {}
    if isinstance(arguments, dict):
        return arguments
    if not arguments.strip():
        return {}
    try:
        parsed = json.loads(arguments)
    except json.JSONDecodeError as error:
        raise ValueError("no son JSON válido") from error
    if not isinstance(parsed, dict):
        raise ValueError("tienen que ser un objeto JSON")
    return parsed


def _describe_validation(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in item['loc']) or 'args'}: {item['msg']}" for item in error.errors())


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)
