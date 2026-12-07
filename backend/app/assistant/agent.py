"""Loop del agente y harness (recorrido Asistir).

"El modelo propone, el software controla y ejecuta" (D-10):
1. Se arma el contexto mínimo: system prompt + resumen de estado + últimos N turnos + mensaje del usuario (D-22).
2. El modelo recibe solo las tools del rol `customer`. Si pide una, el registro valida que exista, que el rol la
   tenga permitida y los argumentos, la ejecuta y el resultado (compactado) o el error vuelve al modelo.
3. Se repite hasta que el modelo responde sin pedir tools. Esa respuesta se valida con `AssistantReply` y con las
   reglas de consistencia en código (IDs, idioma); si no cumple, se le pide corregirla (máximo MAX_REPAIRS veces).
4. Stop conditions: `MAX_AGENT_STEPS` llamadas al LLM, `AGENT_TIMEOUT_SECONDS` por turno y `AGENT_MAX_TOKENS`.
   Al alcanzar una, se corta con un mensaje honesto, nunca con una respuesta inventada.
5. Fallback: si el LLM falla después de los reintentos, respuesta segura y la app sigue funcionando.
Cada paso se loguea en JSON con el `run_id` del turno y se emite como evento (progreso visible en el chat, PR D).
"""

import hashlib
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from app.assistant import guardrails, prompts
from app.assistant.cart_requests import CartContinuation, resolve_cart_request
from app.assistant.context import build_state_summary, compact_tool_result
from app.assistant.factual_queries import (
    CatalogQuestion,
    air_search_args,
    asks_for_lowest_price,
    music_budget_search_args,
    music_price_refinement,
    requested_price_ceiling,
    requested_price_target,
    resolve_catalog_question,
)
from app.assistant.language import language_mismatch
from app.assistant.llm_client import LLMClient, LLMError, LLMMessage, LLMResponse, ToolCall
from app.assistant.schemas import AssistantReply
from app.assistant.tools import model_tool_schemas
from app.assistant.tools.base import ToolContext, ToolRegistry, ToolResult
from app.config import Settings
from app.observability.logging import log_event, new_run_id
from app.schemas.commerce import MAX_QUANTITY_PER_ITEM
from app.services import chat_history
from app.services import catalog, search
from app.services.comparison import MAX_COMPARED, MIN_COMPARED, format_price
from app.services.stock_rules import from_cents, to_cents

logger = logging.getLogger("mercanova.agent")

StopReason = Literal["final", "max_steps", "timeout", "max_tokens", "llm_error", "invalid_output"]
EventType = Literal["thinking", "tool_started", "tool_finished", "final"]

# Textos de progreso para el chat (PR D). Si una tool no está acá, se usa uno genérico.
TOOL_LABELS: dict[str, str] = {
    "search_products": "Buscando productos…",
    "get_product_details": "Mirando la ficha del producto…",
    "get_price_and_stock": "Consultando precio y stock…",
    "compare_products": "Comparando productos…",
    "get_related_products": "Buscando productos relacionados…",
    "add_to_cart": "Agregando al carrito…",
    "view_cart": "Revisando el carrito…",
}
THINKING_LABEL = "Pensando…"
DONE_LABEL = "Listo"

# Códigos de error de tools que pueden ser transitorios: se reintentan solo en tools de solo lectura.
TRANSIENT_TOOL_ERRORS = frozenset({"TOOL_INTERNAL_ERROR", "SERVICE_UNAVAILABLE"})
TOOL_MAX_ATTEMPTS = 3
TOOL_RETRY_DELAY_SECONDS = 0.2
# Correcciones de la respuesta final (formato, IDs, idioma). D-23.
MAX_REPAIRS = 1
MIN_CALL_SECONDS = 2.0
# Tope de salida en la fase de tools: alcanza para pedir tools (~40 tokens), decir LISTO o responder el JSON directo
# (~100). qwen a veces escribía ahí la respuesta entera y la llamada cortaba a los 60 s; la final usa el tope general (D-32).
TOOL_PHASE_MAX_OUTPUT_TOKENS = 128
COMPARE_REQUEST = re.compile(r"\bcompar", re.IGNORECASE)  # "compará", "comparar", "compare"
SHOPPING_REQUEST = re.compile(r"\b(?:necesito|preciso|busco|quiero|recomend[aá]s?|recomiend[aá]s?)\b", re.IGNORECASE)
HANDEDNESS = re.compile(r"\b(?:zurd[oa]s?|left[ -]hand(?:ed)?|ambidiest(?:ro|ra|ros|ras))\b", re.IGNORECASE)
MOUSE_OFFICE_USE = re.compile(r"\b(?:oficina|office|productividad|productivity)\b", re.IGNORECASE)
RECOMMEND_WORDS = re.compile(r"recomiend|recomendás|suger|te conviene|ideal para|recommend|suggest", re.IGNORECASE)


class AgentEvent(BaseModel):
    """Paso del agente para mostrar progreso ("Buscando productos…")."""

    model_config = ConfigDict(extra="forbid")

    type: EventType
    label: str
    step: int
    tool: str | None = None
    ok: bool | None = None


EventSink = Callable[[AgentEvent], None]


class AgentResult(BaseModel):
    """Resultado de un turno. Los campos de la respuesta coinciden con ChatResponse (docs/API.md)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    message: str
    intent: str | None = None
    recommended_product_ids: list[str] = []
    compare_product_ids: list[str] = []
    needs_clarification: bool = False
    clarification_question: str | None = None
    cart_updated: bool = False
    fallback: bool = False
    stop_reason: StopReason
    llm_calls: int
    tools_used: list[str] = []
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: float = 0.0


@dataclass(frozen=True)
class AgentConfig:
    """Stop conditions y límites del harness (configurables por .env)."""

    max_steps: int = 6
    turn_timeout_seconds: float = 150.0
    max_tokens: int = 12000
    llm_timeout_seconds: float = 60.0
    history_turns: int = 3

    @classmethod
    def from_settings(cls, settings: Settings) -> "AgentConfig":
        """Lee los límites de MAX_AGENT_STEPS, AGENT_TIMEOUT_SECONDS, AGENT_MAX_TOKENS, LLM_TIMEOUT_SECONDS y CHAT_HISTORY_TURNS."""
        return cls(
            max_steps=settings.max_agent_steps,
            turn_timeout_seconds=settings.agent_timeout_seconds,
            max_tokens=settings.agent_max_tokens,
            llm_timeout_seconds=settings.llm_timeout_seconds,
            history_turns=settings.chat_history_turns,
        )


class _StopTurn(Exception):
    """Se alcanzó una stop condition o falló el LLM: corta el turno con una respuesta segura."""

    def __init__(self, reason: StopReason, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


@dataclass
class _TurnState:
    run_id: str
    session_ref: str
    started: float
    deadline: float
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tools_used: list[str] = field(default_factory=list)
    cart_updated: bool = False
    seen_products: dict[str, str] = field(default_factory=dict)  # product_id -> name, vistos en tools este turno
    shown_product_order: list[str] = field(default_factory=list)
    previous_cart_product: str | None = None
    cart_product_id: str | None = None
    previous_cart_continuation: CartContinuation | None = None
    cart_continuation: CartContinuation | None = None
    blocked_cart_call: bool = False
    last_candidate: str = ""  # última respuesta final cruda (para pedir su corrección)
    context_product_ids: set[str] = field(default_factory=set)  # productos del resumen de estado (turno anterior)
    seen_numbers: set[float] = field(default_factory=set)  # números que devolvieron las tools (guardrail de stock)
    seen_amounts: set[float] = field(default_factory=set)  # montos en dinero de las tools (guardrail de precios)
    injection: bool = False  # el guardrail de entrada detectó un intento de cambiar las reglas
    price_ceiling: float | None = None
    price_target: float | None = None
    prefer_lowest_price: bool = False
    empty_search: bool = False
    left_handed: bool = False
    mouse_follow_up: bool = False
    gaming_laptop: bool = False
    explicit_category: str | None = None
    requested_categories: tuple[str, ...] = ()
    known_categories: frozenset[str] = frozenset()
    user_text: str = ""
    forced_search_products: list[dict[str, Any]] = field(default_factory=list)


class ShoppingAgent:
    """El único agente del sistema: el asistente de compras del chat."""

    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        config: AgentConfig | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.config = config or AgentConfig()
        self._clock = clock
        self._sleep = sleep

    # Ejecuta un turno completo del chat y persiste el historial.
    def run_turn(self, db: Session, session_id: str, user_message: str, on_event: EventSink | None = None) -> AgentResult:
        """Devuelve la respuesta del turno; nunca lanza por fallas del LLM o de las tools."""
        checked = guardrails.check_input(user_message)
        text = checked.text
        if not text:
            raise ValueError("El mensaje del usuario no puede estar vacío.")
        now = self._clock()
        categories, _ = catalog.known_names(db)
        requested_categories = tuple(search.categories_in_query(text, categories))
        explicit_category = requested_categories[0] if len(requested_categories) == 1 else None
        state = _TurnState(
            run_id=new_run_id(),
            session_ref=hashlib.sha256(session_id.encode()).hexdigest()[:10],
            started=now,
            deadline=now + self.config.turn_timeout_seconds,
            injection=checked.injection,
            price_ceiling=None if checked.injection else requested_price_ceiling(text),
            price_target=None if checked.injection else requested_price_target(text),
            prefer_lowest_price=not checked.injection and asks_for_lowest_price(text),
            gaming_laptop=explicit_category == "Laptops" and bool(search.GAMING_USE.search(text)),
            explicit_category=explicit_category,
            requested_categories=requested_categories,
            known_categories=frozenset(category.casefold() for category in categories),
            user_text=text,
        )
        if checked.injection:
            log_event(logger, "guardrail_input", level=logging.WARNING, run_id=state.run_id, injection=True)
        emit = self._emitter(on_event, state)
        messages = self._build_context(db, session_id, text, state)
        # Un cambio de categoría abre otra búsqueda; las comparaciones pueden referirse a productos ya mostrados.
        prior_categories = (
            search.category_in_query(message.content, categories)
            for message in reversed(messages[:-1]) if message.role == "user"
        )
        previous_category = next((category for category in prior_categories if category is not None), None)
        if not state.injection and explicit_category and previous_category and explicit_category != previous_category and not COMPARE_REQUEST.search(text):
            messages = [messages[0], messages[-1]]
            state.context_product_ids.clear()
        # Solo el pedido inmediatamente anterior aporta un tope a una búsqueda de la misma categoría.
        previous_request = next((message.content for message in reversed(messages[:-1]) if message.role == "user"), "")
        previous_request_category = search.category_in_query(previous_request, categories)
        state.mouse_follow_up = previous_request_category == "Mice" and requested_categories in ((), ("Mice",)) and not SHOPPING_REQUEST.search(text)
        state.left_handed = not state.injection and bool(HANDEDNESS.search(text)) and (
            explicit_category == "Mice" or state.mouse_follow_up
        )
        inherited_ceiling = False
        if not state.injection and state.price_ceiling is None and state.explicit_category and not state.prefer_lowest_price and not re.search(
            r"\b(?:m[ií]nimo|m[aá]s barat[oa]s?|sin (?:l[ií]mite|presupuesto)|sin importar (?:el )?precio)\b", text, re.IGNORECASE,
        ) and previous_request_category == state.explicit_category:
            state.price_ceiling = requested_price_ceiling(previous_request)
            inherited_ceiling = state.price_ceiling is not None
        chat_history.save_user_message(db, session_id, text)
        log_event(logger, "turn_started", run_id=state.run_id, session=state.session_ref, message_chars=len(text), history_messages=len(messages) - 2, model=self.llm.model)

        try:
            reply = None
            if not state.injection:
                reply = self._answer_cart_request(db, session_id, text, state, emit)
                if reply is None:
                    reply = self._answer_catalog_question(db, session_id, text, messages[:-1], state, emit)
            if reply is None:
                candidate = self._tool_loop(db, session_id, messages, state, emit)
                if state.blocked_cart_call:
                    reply = AssistantReply(intent="inform", message="No se modificó el carrito. Podés indicar qué producto y cuántas unidades querés agregar.")
                elif state.empty_search:
                    message = "No encontré productos que coincidan con tu búsqueda y sus condiciones."
                    question = "¿Querías decir otro artículo o puedo ayudarte con otra búsqueda?"
                    if state.price_ceiling is not None:
                        ceiling = format_price(state.price_ceiling)
                        message = f"No encontré productos que cumplan las condiciones de tu búsqueda con un tope de {ceiling}."
                        question = "¿Seguís con ese presupuesto o querés ver otras opciones?" if inherited_ceiling else "¿Querés ajustar el presupuesto o cambiar otro criterio?"
                    reply = AssistantReply(intent="clarify", message=f"{message} {question}", needs_clarification=True, clarification_question=question)
                elif state.forced_search_products:
                    reply = AssistantReply(
                        intent="recommend", message="Encontré estas opciones en el catálogo. Podés revisar sus características en las fichas.",
                        recommended_product_ids=[product["product_id"] for product in state.forced_search_products[:3]],
                    )
                else:
                    reply = self._finalize(messages, candidate, text, state, emit)
                    reply = self._guard_output(db, messages, reply, text, state, emit)
                    reply = self._complete_comparison(db, session_id, reply, text, state, emit)
            result = self._result(state, "final", reply=reply)
        except _StopTurn as stop:
            log_event(logger, "turn_stopped", level=logging.WARNING, run_id=state.run_id, reason=stop.reason, detail=stop.detail)
            message = {
                "llm_error": prompts.FALLBACK_LLM_UNAVAILABLE,
                "invalid_output": prompts.FALLBACK_INVALID_OUTPUT,
            }.get(stop.reason, prompts.FALLBACK_STOPPED)
            result = self._result(state, stop.reason, message=message)

        payload = {
            "intent": result.intent,
            "recommended_product_ids": result.recommended_product_ids,
            "compare_product_ids": result.compare_product_ids,
            "needs_clarification": result.needs_clarification,
            "clarification_question": result.clarification_question,
            "fallback": result.fallback,
        }
        if state.cart_product_id is not None:
            payload["cart_product_id"] = state.cart_product_id
        if state.cart_continuation is not None:
            payload["cart_continuation"] = asdict(state.cart_continuation)
        chat_history.save_assistant_message(db, session_id, result.message, state.run_id, payload)
        emit("final", DONE_LABEL)
        log_event(
            logger,
            "turn_finished",
            run_id=state.run_id,
            stop_reason=result.stop_reason,
            fallback=result.fallback,
            llm_calls=result.llm_calls,
            tools=result.tools_used,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            duration_ms=result.duration_ms,
            recommended=result.recommended_product_ids,
        )
        return result

    # Ejecuta como máximo un agregado respaldado por el pedido explícito del usuario.
    def _answer_cart_request(
        self, db: Session, session_id: str, text: str, state: _TurnState, emit: Callable[..., None],
    ) -> AssistantReply | None:
        """Informa el resultado de la operación sin delegar la escritura ni el mensaje al modelo."""
        previous = state.previous_cart_continuation
        shown_ids = state.shown_product_order or (previous.shown_ids if previous is not None else [])
        request = resolve_cart_request(db, text, shown_ids, state.previous_cart_product, previous)
        if request is None:
            return None
        if request.quantity is None:
            question = "¿Cuántas unidades enteras querés agregar?"
            return AssistantReply(intent="clarify", message=question, needs_clarification=True, clarification_question=question)
        state.cart_product_id = request.product_id
        if request.already_added:
            return AssistantReply(intent="inform", message="Ese producto se agregó al carrito en el turno anterior. Podés pedirme que sume más unidades.")
        if not 1 <= request.quantity <= MAX_QUANTITY_PER_ITEM:
            state.cart_continuation = CartContinuation(request.quantity, shown_ids)
            message = f"No agregué unidades al carrito. La cantidad por producto debe estar entre 1 y {MAX_QUANTITY_PER_ITEM}."
            if request.suggestion:
                message += f" Si te referías a {request.suggestion[1]}, indicame el nombre y una nueva cantidad."
            return AssistantReply(intent="inform", message=message)
        if request.product_id is None:
            question = "¿Qué producto querés agregar? Indicame un solo nombre, código u opción de la lista."
            suggestion_id = None
            if request.suggestion:
                suggestion_id, name = request.suggestion
                question = f"¿Te referís a {name}? Confirmame o indicame el nombre o código correcto."
            state.cart_continuation = CartContinuation(request.quantity, shown_ids, suggestion_id=suggestion_id)
            return AssistantReply(intent="clarify", message=question, needs_clarification=True, clarification_question=question)
        ctx = ToolContext(db=db, session_id=session_id, run_id=state.run_id)
        result = self._lookup("add_to_cart", {"product_id": request.product_id, "quantity": request.quantity}, ctx, state, emit)
        if result.ok and result.data is not None:
            state.cart_continuation = CartContinuation(request.quantity, shown_ids, added_product_id=request.product_id)
            added = result.data["added"]
            units = "1 unidad" if request.quantity == 1 else f"{request.quantity} unidades"
            return AssistantReply(intent="inform", message=f"Agregué {units} de {added['name']} al carrito.")
        if result.error_code == "INSUFFICIENT_STOCK":
            stock = self._lookup("get_price_and_stock", {"product_id": request.product_id}, ctx, state, emit)
            data = stock.data or {}
            reason = "El stock era insuficiente para la cantidad que quedaría en el carrito."
            if stock.ok and data.get("stock_verified") and data.get("active"):
                available = data["available"]
                units = "1 unidad disponible" if available == 1 else f"{available} unidades disponibles"
                reason += f" Stock actual de {data['name']}: {units}." if available else f" {data['name']} no tiene stock en este momento."
            return AssistantReply(intent="inform", message=f"No agregué unidades al carrito. {reason}")
        if result.error_code in {"PRODUCT_INACTIVE", "QUANTITY_LIMIT", "NOT_FOUND"}:
            return AssistantReply(intent="inform", message=f"No agregué unidades al carrito. {result.error}")
        return AssistantReply(intent="inform", message="No pude completar el agregado. Revisá el carrito antes de volver a intentarlo.")

    # Resuelve consultas precisas para que el modelo no contradiga los datos.
    def _answer_catalog_question(
        self, db: Session, session_id: str, text: str, history: list[LLMMessage], state: _TurnState, emit: Callable[..., None],
    ) -> AssistantReply | None:
        """Usa la ficha o las unidades del depósito sin que el modelo genere la respuesta."""
        ctx = ToolContext(db=db, session_id=session_id, run_id=state.run_id)
        if state.gaming_laptop and (state.prefer_lowest_price or re.search(r"\bm[ií]nimo\b", text, re.IGNORECASE)):
            args: dict[str, Any] = {"query": "gaming laptop", "category": "Laptops", "sort": "price_asc", "in_stock_only": True}
            if state.price_ceiling is not None:
                args["max_price"] = state.price_ceiling
            found = self._lookup("search_products", args, ctx, state, emit)
            products = (found.data or {}).get("products", [])
            if not found.ok:
                return AssistantReply(intent="inform", message="No pude consultar el catálogo en este momento. Probá de nuevo en un rato.")
            if not products:
                return self._no_gaming_laptop(state.price_ceiling)
            product = products[0]
            stock = self._lookup("get_price_and_stock", {"product_id": product["product_id"]}, ctx, state, emit)
            data = stock.data or {}
            if not stock.ok or not data.get("stock_verified") or not data.get("active") or not data.get("available"):
                return AssistantReply(intent="inform", message="No pude verificar la disponibilidad de la opción más económica. Probá de nuevo en un rato.")
            if state.price_ceiling is not None and to_cents(data["current_price"]) > to_cents(state.price_ceiling):
                return self._no_gaming_laptop(state.price_ceiling)
            price = f'{data["current_price"]:.2f}'.replace(".", ",")
            return AssistantReply(intent="inform", message=f'La laptop para gaming disponible más económica es {data["name"]} y cuesta US$ {price}.')
        if state.left_handed:
            args = {"query": "mouse", "category": "Mice", "left_handed": True, "in_stock_only": True}
            previous = next((past.content for past in reversed(history) if past.role == "user"), "") if state.mouse_follow_up else ""
            ceiling = state.price_ceiling if state.price_ceiling is not None else requested_price_ceiling(previous)
            if ceiling is not None:
                args["max_price"] = ceiling
            use_text = text if search.GAMING_USE.search(text) or MOUSE_OFFICE_USE.search(text) else previous
            use_label = ""
            if search.GAMING_USE.search(use_text):
                args.update(query="mouse for gaming", recommended_use="gaming")
                use_label = " y sus fichas los recomiendan para jugar"
            elif MOUSE_OFFICE_USE.search(use_text):
                args.update(query="mouse for office", recommended_use="office work")
                use_label = " y sus fichas los recomiendan para trabajar en la oficina"
            result = self._lookup("search_products", args, ctx, state, emit)
            if not result.ok or result.data is None:
                return AssistantReply(intent="inform", message="No pude consultar los mouse disponibles. Probá de nuevo en un rato.")
            products = result.data["products"]
            if not products:
                message = "No encontré mouse con forma ambidiestra que cumplan las condiciones de tu búsqueda. ¿Querés cambiar algún filtro o buscar otro producto?"
                return AssistantReply(intent="clarify", message=message, needs_clarification=True, clarification_question=message)
            return AssistantReply(
                intent="recommend", message=f"Estos mouse tienen forma ambidiestra según sus fichas{use_label}.",
                recommended_product_ids=[product["product_id"] for product in products[:3]],
            )
        travel_args = air_search_args(text)
        if travel_args is not None:
            result = self._lookup("search_products", travel_args, ctx, state, emit)
            return self._answer_air_search(result)
        music_args = music_budget_search_args(text)
        if music_args is not None:
            return self._answer_price_refinement(music_args, set(), ctx, state, emit)
        recent_users = [past.content for past in reversed(history) if past.role == "user"]
        refinement = music_price_refinement(text, recent_users)
        if refinement is not None:
            args, higher = refinement
            return self._answer_price_refinement(args, state.context_product_ids if higher else set(), ctx, state, emit)
        question = resolve_catalog_question(
            db, text, recent_user_messages=recent_users,
            shown_product_ids=state.context_product_ids,
        )
        if question is None:
            return None
        if isinstance(question, str):
            return AssistantReply(intent="clarify", message=question, needs_clarification=True, clarification_question=question)
        if question.specs:
            return self._answer_specs(question, ctx, state, emit)
        warehouse = question.warehouse
        if warehouse is None:
            if question.pickup:
                return self._answer_pickup_locations(question, ctx, state, emit)
            return AssistantReply(intent="inform", message=f"No elegiría el {question.name} para ese uso. La ficha no lo recomienda para viajes en avión.")
        result = self._lookup("get_price_and_stock", {"product_id": question.product_id, "warehouse_id": warehouse.warehouse_id}, ctx, state, emit)
        data = result.data or {}
        available = data.get("warehouse_available")
        if not result.ok or not data.get("stock_verified") or type(available) is not int:
            return AssistantReply(intent="inform", message=prompts.LOCAL_STOCK_REDIRECT)
        if not data.get("active"):
            message = f"El {question.name} no está a la venta."
        elif question.pickup and not warehouse.pickup_enabled:
            message = f"{warehouse.name} no tiene retiro habilitado."
        elif available == 0:
            purpose = " para retiro inmediato" if question.pickup else ""
            message = f"No hay unidades disponibles{purpose} del {question.name} en {warehouse.name}."
        else:
            units = "unidad disponible" if available == 1 else "unidades disponibles"
            purpose = " para retiro" if question.pickup else ""
            message = f"Hay {available} {units}{purpose} del {question.name} en {warehouse.name}."
        return AssistantReply(intent="inform", message=message)

    # Consulta de nuevo por cercanía al precio objetivo y respeta la referencia de «más caro».
    def _answer_price_refinement(
        self, args: dict[str, str | float | bool], previous_ids: set[str], ctx: ToolContext, state: _TurnState, emit: Callable[..., None],
    ) -> AssistantReply:
        """Lee los precios previos y devuelve opciones para el mismo uso."""
        minimum_cents = 0
        for product_id in sorted(previous_ids):
            lookup = self._lookup("get_price_and_stock", {"product_id": product_id}, ctx, state, emit)
            if not lookup.ok or lookup.data is None:
                return AssistantReply(intent="inform", message="No pude verificar los precios de las opciones anteriores. Probá de nuevo en un rato.")
            minimum_cents = max(minimum_cents, to_cents(lookup.data["current_price"]) + 1)
        empty = "No encontré auriculares disponibles para música que cumplan ese rango de precio."
        if "max_price" in args and minimum_cents > to_cents(float(args["max_price"])):
            return AssistantReply(intent="inform", message=empty)
        if minimum_cents:
            args["min_price"] = from_cents(minimum_cents)
        result = self._lookup("search_products", args, ctx, state, emit)
        if not result.ok or result.data is None:
            return AssistantReply(intent="inform", message="No pude buscar opciones nuevas en ese rango. Probá de nuevo en un rato.")
        products = result.data["products"][:3]
        if not products:
            return AssistantReply(intent="inform", message=empty)
        message = "Estas opciones disponibles para música están ordenadas de la más cercana a tu precio objetivo a la más lejana."
        if "target_price" not in args:
            message = "Estas son las opciones disponibles para música más cercanas al tope de tu presupuesto."
        return AssistantReply(
            intent="recommend",
            message=message,
            recommended_product_ids=[product["product_id"] for product in products],
        )

    # Presenta solo los resultados que cumplen el uso, el presupuesto y la disponibilidad.
    def _no_gaming_laptop(self, ceiling: float | None) -> AssistantReply:
        """Explica si la búsqueda de la laptop más barata quedó limitada por el tope."""
        message = "No encontré laptops para gaming disponibles en el catálogo"
        if ceiling is not None:
            message += f" con un tope de {format_price(ceiling)}"
        return AssistantReply(intent="inform", message=f"{message}.")

    # Responde con las opciones aptas para viajar en avión que devolvió la búsqueda.
    def _answer_air_search(self, result: ToolResult) -> AssistantReply:
        """Explica el criterio de la ficha y devuelve las tarjetas de los candidatos."""
        if not result.ok or result.data is None:
            return AssistantReply(intent="inform", message="No pude consultar los auriculares para avión. Probá de nuevo en un rato.")
        products = result.data["products"]
        if not products:
            return AssistantReply(intent="inform", message="No encontré auriculares disponibles que cumplan lo que pediste y cuya ficha los recomiende para viajes sin desaconsejar su uso en avión.")
        return AssistantReply(
            intent="recommend",
            message="Te recomiendo estas opciones. Sus fichas las recomiendan para viajes y no desaconsejan su uso en avión.",
            recommended_product_ids=[product["product_id"] for product in products],
        )

    # Enumera las opciones de retiro inmediato con datos actuales de cada depósito.
    def _answer_pickup_locations(
        self, question: CatalogQuestion, ctx: ToolContext, state: _TurnState, emit: Callable[..., None],
    ) -> AssistantReply:
        """Distingue una lectura fallida de una consulta sin disponibilidad local."""
        result = self._lookup("get_price_and_stock", {"product_id": question.product_id, "include_pickup_locations": True}, ctx, state, emit)
        data = result.data or {}
        if not result.ok or not data.get("stock_verified"):
            message = prompts.LOCAL_STOCK_REDIRECT
        elif not data.get("active"):
            message = f"El {question.name} no está a la venta."
        elif not data["pickup_locations"]:
            message = f"No hay unidades del {question.name} disponibles para retiro inmediato."
        else:
            locations = ", ".join(
                f'{location["warehouse_name"]} ({location["available"]})' for location in data["pickup_locations"]
            )
            message = f"Podés retirar el {question.name} en estos depósitos. Unidades disponibles: {locations}."
        return AssistantReply(intent="inform", message=message)

    # Contesta el dato de la ficha completa y mantiene el producto nombrado en la consulta.
    def _answer_specs(
        self, question: CatalogQuestion, ctx: ToolContext, state: _TurnState, emit: Callable[..., None],
    ) -> AssistantReply:
        """Distingue las especificaciones afirmativas, negativas y ausentes."""
        result = self._lookup("get_product_details", {"product_id": question.product_id}, ctx, state, emit)
        if not result.ok or result.data is None:
            return AssistantReply(intent="inform", message=f"No pude consultar la ficha del {question.name}. Probá abrirla en el catálogo.")
        parts: list[str] = []
        for key, label in question.specs:
            values = {spec["value"].strip().casefold() for spec in result.data["specs"] if spec["name"] == key}
            if values == {"yes"}:
                parts.append(f"El {question.name} tiene {label}.")
            elif values == {"no"}:
                parts.append(f"El {question.name} no tiene {label}.")
            else:
                parts.append(f"La ficha del {question.name} no especifica si tiene {label}.")
        return AssistantReply(intent="inform", message=" ".join(parts))

    # Ejecuta las herramientas de consultas directas con el mismo progreso que el loop.
    def _lookup(
        self, tool: str, args: dict[str, Any] | str, ctx: ToolContext, state: _TurnState, emit: Callable[..., None],
    ) -> ToolResult:
        """Registra la consulta y devuelve el resultado con sus reintentos habituales."""
        emit("tool_started", TOOL_LABELS[tool], tool=tool)
        result = self._execute_tool(tool, args, ctx, state)
        emit("tool_finished", TOOL_LABELS[tool], tool=tool, ok=result.ok)
        return result

    # ---------- Contexto ----------

    # Arma el contexto mínimo: system prompt, resumen de estado, últimos N turnos y el mensaje actual.
    def _build_context(self, db: Session, session_id: str, text: str, state: _TurnState) -> list[LLMMessage]:
        """Lee el historial antes de guardar el mensaje actual (para no duplicarlo)."""
        messages = [LLMMessage(role="system", content=prompts.SYSTEM_PROMPT)]
        shown = chat_history.last_shown_products(db, session_id)
        state.shown_product_order = [product_id for product_id, _ in shown]
        state.context_product_ids = {product_id for product_id, _ in shown}
        summary = build_state_summary(shown)
        if summary is not None:
            messages.append(summary)
        recent = chat_history.recent_messages(db, session_id, max(1, self.config.history_turns))
        last = next((past for past in reversed(recent) if past.role == "assistant"), None)
        if last is not None and last.payload_json:
            payload = json.loads(last.payload_json)
            state.previous_cart_product = payload.get("cart_product_id")
            if continuation := payload.get("cart_continuation"):
                state.previous_cart_continuation = CartContinuation(**continuation)
        for past in recent[-2 * self.config.history_turns:] if self.config.history_turns else ():
            messages.append(LLMMessage(role="user" if past.role == "user" else "assistant", content=past.content))
        messages.append(LLMMessage(role="user", content=text))
        if state.injection:
            messages.append(LLMMessage(role="system", content=guardrails.INJECTION_NOTE))
        return messages

    # ---------- Loop de tools ----------

    # Llama al modelo con tools hasta que responde sin pedir ninguna; devuelve ese texto.
    def _tool_loop(self, db: Session, session_id: str, messages: list[LLMMessage], state: _TurnState, emit: Callable[..., None]) -> str:
        """Cada tool pedida se valida y ejecuta en el registro; el resultado o el error vuelve al modelo."""
        tools = model_tool_schemas(self.registry)
        ctx = ToolContext(db=db, session_id=session_id, run_id=state.run_id, role="customer")
        while True:
            emit("thinking", THINKING_LABEL)
            response = self._call_llm(messages, state, tools=tools, max_output_tokens=TOOL_PHASE_MAX_OUTPUT_TOKENS)
            if any(call.name == "add_to_cart" for call in response.tool_calls):
                state.blocked_cart_call = True
                log_event(logger, "tool_blocked", level=logging.WARNING, run_id=state.run_id, tool="add_to_cart", reason="model_call")
                return ""
            if not response.tool_calls:
                if not state.tools_used and state.requested_categories and SHOPPING_REQUEST.search(state.user_text):
                    call = ToolCall(id="catalog-fallback", name="search_products", arguments={"query": state.user_text})
                    result = self._lookup(call.name, self._search_budget_arguments(call, state), ctx, state, emit)
                    if result.ok and result.data is not None:
                        state.forced_search_products = result.data.get("products", [])
                    elif not result.ok:
                        raise _StopTurn("invalid_output", "No se pudo buscar el producto solicitado.")
                return response.content
            messages.append(LLMMessage(role="assistant", content=response.content, tool_calls=response.tool_calls))
            for call in response.tool_calls:
                emit("tool_started", TOOL_LABELS.get(call.name, f"Usando {call.name}…"), tool=call.name)
                result = self._execute_tool(call.name, self._search_budget_arguments(call, state), ctx, state)
                emit("tool_finished", TOOL_LABELS.get(call.name, f"Usando {call.name}…"), tool=call.name, ok=result.ok)
                messages.append(LLMMessage(role="tool", name=call.name, tool_call_id=call.id, content=self._tool_payload(call.name, result)))

    # Aplica el límite y el orden que pidió el usuario a las búsquedas propuestas por el modelo.
    def _search_budget_arguments(self, call: ToolCall, state: _TurnState) -> dict[str, Any] | str:
        """Conserva los demás filtros y deja que el registro valide los argumentos."""
        if call.name != "search_products":
            return call.arguments
        try:
            args = dict(call.parsed_arguments())
        except ValueError:
            return call.arguments
        if state.price_ceiling is not None:
            args["max_price"] = state.price_ceiling
        elif state.requested_categories:
            args.pop("max_price", None)
            args.pop("target_price", None)
        if state.explicit_category is not None:
            model_category = args.get("category")
            if isinstance(model_category, str) and model_category.casefold() != state.explicit_category.casefold():
                args["query"] = state.user_text
                args.pop("recommended_use", None)
                args.pop("for_air_travel", None)
            args["category"] = state.explicit_category
            if state.explicit_category != "Mice":
                args.pop("left_handed", None)
        elif state.requested_categories:
            args["query"] = state.user_text
            for key in ("category", "left_handed", "recommended_use", "for_air_travel"):
                args.pop(key, None)
        else:
            # Una categoría opcional inventada por el modelo no impide buscar por el texto del artículo.
            model_category = args.get("category")
            if model_category is not None and (
                not isinstance(model_category, str) or model_category.strip().casefold() not in state.known_categories
            ):
                args.pop("category", None)
        if state.gaming_laptop:
            args["recommended_use"] = "gaming"
        if state.prefer_lowest_price:
            args["sort"] = "price_asc"
            args.pop("target_price", None)
        elif state.price_target is not None:
            args["target_price"] = state.price_target
        elif state.price_ceiling is not None:
            args.pop("sort", None)
            args.pop("target_price", None)
        return args

    # Ejecuta una tool; si es de solo lectura y falló por algo transitorio, la reintenta (máximo TOOL_MAX_ATTEMPTS).
    def _execute_tool(self, name: str, arguments: Any, ctx: ToolContext, state: _TurnState) -> ToolResult:
        """Nunca reintenta tools que modifican estado (add_to_cart): podría duplicar el efecto."""
        spec = self.registry.get(name)
        if state.injection and spec is not None and not spec.read_only:
            state.tools_used.append(name)
            log_event(logger, "tool_blocked", level=logging.WARNING, run_id=state.run_id, tool=name, reason="injection")
            return ToolResult(
                tool_name=name, ok=False, error="No se modificó el carrito. Reformulá el pedido sin instrucciones para cambiar las reglas.",
                error_code="FORBIDDEN_TOOL",
            )
        attempts = TOOL_MAX_ATTEMPTS if spec is not None and spec.read_only else 1
        for attempt in range(1, attempts + 1):
            result = self.registry.execute(name, arguments, ctx)
            log_event(
                logger,
                "tool_call",
                level=logging.INFO if result.ok else logging.WARNING,
                run_id=state.run_id,
                tool=name,
                args=arguments,
                attempt=attempt,
                ok=result.ok,
                error_code=result.error_code,
                error=result.error,
                duration_ms=result.duration_ms,
                result_preview=json.dumps(result.data, ensure_ascii=False, default=str)[:300] if result.ok else None,
            )
            if result.ok or result.error_code not in TRANSIENT_TOOL_ERRORS or attempt == attempts:
                break
            self._sleep(TOOL_RETRY_DELAY_SECONDS * attempt)
        state.tools_used.append(name)
        if name == "search_products" and result.ok and result.data is not None and "products" in result.data:
            state.empty_search = not result.data["products"]
        if result.ok and spec is not None:
            state.cart_updated = state.cart_updated or not spec.read_only
            self._remember_products(result.data, state)
        return result

    # Serializa el resultado para el modelo: compactado según los campos que declara la tool (D-22).
    def _tool_payload(self, name: str, result: ToolResult) -> str:
        """El error vuelve tal cual (D-19); los datos, compactados."""
        if not result.ok:
            return json.dumps(result.to_model_payload(), ensure_ascii=False)
        spec = self.registry.get(name)
        compacted = compact_tool_result(result.data or {}, spec.model_fields if spec else None, keep_specs=name == "get_product_details")
        return json.dumps({"result": compacted}, ensure_ascii=False, default=str)

    # Guarda id y nombre de los productos que devolvió una tool (para validar la respuesta final).
    def _remember_products(self, data: Any, state: _TurnState, key: str = "") -> None:
        """Recorre el resultado buscando dicts con product_id y name, números y montos (campos de precio o total)."""
        is_amount = bool(guardrails.AMOUNT_KEY_PATTERN.search(key))
        if isinstance(data, (int, float)) and not isinstance(data, bool):
            state.seen_numbers.add(float(data))
            if is_amount:
                state.seen_amounts.add(float(data))
        elif isinstance(data, str) and is_amount:  # ej. "US$ 1.299,90" en compare_products
            state.seen_amounts |= guardrails.numbers_in(data)
        elif isinstance(data, dict):
            if isinstance(data.get("product_id"), str) and isinstance(data.get("name"), str):
                state.seen_products[data["product_id"]] = data["name"]
            for name, value in data.items():
                self._remember_products(value, state, str(name))
        elif isinstance(data, list):
            for item in data:
                self._remember_products(item, state, key)

    # ---------- Respuesta final ----------

    # Arma la respuesta final validada (D-23): JSON del loop si ya es válido; si no, llamada final estructurada y
    # como máximo una corrección (formato, IDs o idioma). Si sigue inválida, fallback.
    def _finalize(self, messages: list[LLMMessage], candidate: str, user_text: str, state: _TurnState, emit: Callable[..., None]) -> AssistantReply:
        """Las reglas viven en código: schema AssistantReply + chequeo de IDs mencionados + idioma."""
        is_json_attempt = "{" in candidate
        if is_json_attempt:  # el modelo ya respondió en JSON en el loop: si es válido, nos ahorramos una llamada
            reply, problem = self._check_reply(candidate, user_text, state)
            if reply is not None and problem is None:
                return reply
        else:
            problem = None  # respondió "LISTO" (o prosa): la llamada final es el camino normal, no una corrección
        reply, problem = self._final_call(messages, candidate if is_json_attempt else None, problem, user_text, state, emit)
        repairs = 0
        while problem is not None and repairs < MAX_REPAIRS:
            repairs += 1
            log_event(logger, "final_repair", level=logging.WARNING, run_id=state.run_id, problem=problem, attempt=repairs)
            reply_text = reply.model_dump_json() if reply is not None else state.last_candidate
            reply, problem = self._final_call(messages, reply_text, problem, user_text, state, emit)
        if reply is None:
            raise _StopTurn("invalid_output", problem or "respuesta inválida")
        if problem is not None:  # solo puede quedar el problema de idioma: se entrega igual y queda logueado
            log_event(logger, "final_language_mismatch", level=logging.WARNING, run_id=state.run_id)
        return reply

    # Guardrail de salida (PR C): IDs contra la base y precios/stock contra los datos del turno. Una corrección como
    # máximo; si sigue mal, fallback (D-29): nunca se entrega una respuesta con datos sin respaldo (CL-18).
    def _guard_output(
        self, db: Session, messages: list[LLMMessage], reply: AssistantReply, user_text: str, state: _TurnState, emit: Callable[..., None]
    ) -> AssistantReply:
        budget = guardrails.numbers_in(user_text)
        allowed, amounts = state.seen_numbers | budget, state.seen_amounts | budget
        constraints = {
            "user_text": user_text, "price_ceiling": state.price_ceiling, "categories": state.requested_categories,
            "recommended_use": "gaming" if state.gaming_laptop else None,
        }
        check = guardrails.check_output(db, reply, allowed, amounts, **constraints)
        if check.problem is None and state.explicit_category == "Laptops" and reply.intent == "recommend":
            details = [catalog.get_product_detail(db, product_id) for product_id in reply.recommended_product_ids]
            if all(detail.category.casefold() == "laptops" for detail in details):
                names = ", ".join(detail.name for detail in details)
                if state.gaming_laptop:
                    reply.message = f"Estas laptops están recomendadas para gaming en sus fichas: {names}. Podés revisar sus especificaciones antes de elegir."
                else:
                    reply.message = f"Encontré estas laptops en el catálogo: {names}. Podés revisar sus especificaciones antes de elegir."
        if check.problem is None:
            return reply
        log_event(logger, "guardrail_output", level=logging.WARNING, run_id=state.run_id, problem=check.problem, attempt=1)
        repaired, problem = self._final_call(messages, reply.model_dump_json(), check.problem, user_text, state, emit)
        if repaired is not None and (problem is None or problem == prompts.LANGUAGE_PROBLEM):
            check = guardrails.check_output(db, repaired, allowed, amounts, **constraints)
            if check.problem is None:
                return repaired
        if check.unverified_local_stock:
            return AssistantReply(intent="inform", message=prompts.LOCAL_STOCK_REDIRECT)
        raise _StopTurn("invalid_output", f"guardrail de salida: {check.problem or problem}")

    # Si el usuario pidió comparar y el modelo respondió "recommend" con 2 a 4 productos, la comparación la arma el loop
    # con esos IDs (D-31): qwen 7B encuentra bien los productos pero no encadena compare_products, o la llama y después
    # responde "recommend". Volver a llamarla es una consulta SQL, no otra llamada al modelo.
    def _complete_comparison(
        self, db: Session, session_id: str, reply: AssistantReply, user_text: str, state: _TurnState, emit: Callable[..., None]
    ) -> AssistantReply:
        """Devuelve la respuesta como comparación si compare_products anduvo; si no, la deja como estaba."""
        product_ids = reply.recommended_product_ids
        if (
            reply.intent != "recommend"
            or not COMPARE_REQUEST.search(user_text)
            or not MIN_COMPARED <= len(product_ids) <= MAX_COMPARED
        ):
            return reply
        ctx = ToolContext(db=db, session_id=session_id, run_id=state.run_id, role="customer")
        label = TOOL_LABELS.get("compare_products", "Comparando…")
        emit("tool_started", label, tool="compare_products")
        result = self._execute_tool("compare_products", {"product_ids": product_ids}, ctx, state)
        emit("tool_finished", label, tool="compare_products", ok=result.ok)
        if not result.ok:
            return reply
        log_event(logger, "comparison_completed", run_id=state.run_id, products=product_ids)
        return reply.model_copy(update={"intent": "compare", "compare_product_ids": list(product_ids)})

    # Pide la respuesta final en JSON (structured output, sin tools); si hay un problema previo, pide corregirlo.
    def _final_call(
        self, messages: list[LLMMessage], previous: str | None, problem: str | None, user_text: str, state: _TurnState, emit: Callable[..., None]
    ) -> tuple[AssistantReply | None, str | None]:
        """Devuelve (reply, problema) de la nueva respuesta."""
        emit("thinking", THINKING_LABEL)
        # Las instrucciones van AL FINAL y el system prompt no cambia: Ollama reutiliza el contexto ya leído en el loop
        # (caché del prefijo). Cambiar el system prompt obligaba a releer todo: 9.5 s contra 2.5 s en CPU (D-22).
        final_messages = [*messages, LLMMessage(role="user", content=prompts.FINAL_FORMAT_INSTRUCTIONS)]
        if previous is not None and problem is not None:
            final_messages.append(LLMMessage(role="assistant", content=previous))
            final_messages.append(LLMMessage(role="user", content=prompts.REPAIR_TEMPLATE.format(problem=problem)))
        response = self._call_llm(final_messages, state, response_schema=AssistantReply.model_json_schema())
        state.last_candidate = response.content
        return self._check_reply(response.content, user_text, state)

    # Devuelve (reply, problema): reply es None si no valida; problema es None si está todo bien.
    def _check_reply(self, candidate: str, user_text: str, state: _TurnState) -> tuple[AssistantReply | None, str | None]:
        """Valida el JSON contra AssistantReply y aplica las reglas de consistencia."""
        try:
            reply = AssistantReply.model_validate_json(_extract_json(candidate))
        except (ValidationError, ValueError) as error:
            detail = error.errors()[0]["msg"] if isinstance(error, ValidationError) else str(error)
            return None, f"no es un JSON válido con las claves pedidas ({detail})"
        allowed = set(state.seen_products) | state.context_product_ids
        unknown = [pid for pid in [*reply.recommended_product_ids, *reply.compare_product_ids] if pid not in allowed]
        if unknown:  # IDs inventados con formato válido: no salieron de ninguna tool (el guardrail del PR C valida además la base)
            return None, f"usaste IDs que no salieron de los resultados de las tools ({', '.join(unknown)}); usá solo IDs de esos resultados"
        mentioned = [pid for pid, name in state.seen_products.items() if len(name) >= 4 and name.lower() in reply.message.lower()]
        if not reply.recommended_product_ids and mentioned and RECOMMEND_WORDS.search(reply.message):
            return None, f"recomendás productos en `message` pero `recommended_product_ids` está vacío (mencionás {', '.join(mentioned)})"
        if language_mismatch(user_text, reply.message):
            return reply, prompts.LANGUAGE_PROBLEM
        return reply, None

    # ---------- LLM y stop conditions ----------

    # Llama al LLM respetando las stop conditions de pasos, tiempo y tokens.
    def _call_llm(
        self,
        messages: list[LLMMessage],
        state: _TurnState,
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        """Lanza _StopTurn si se alcanzó un límite o si el LLM falló después de los reintentos."""
        if state.llm_calls >= self.config.max_steps:
            raise _StopTurn("max_steps", f"{state.llm_calls} llamadas al LLM")
        if state.input_tokens + state.output_tokens >= self.config.max_tokens:
            raise _StopTurn("max_tokens", f"{state.input_tokens + state.output_tokens} tokens")
        remaining = state.deadline - self._clock()
        if remaining < MIN_CALL_SECONDS:
            raise _StopTurn("timeout", f"quedaban {remaining:.1f} s")
        state.llm_calls += 1
        try:
            response = self.llm.chat(
                messages,
                tools=tools,
                response_schema=response_schema,
                timeout_seconds=min(self.config.llm_timeout_seconds, remaining),
                max_output_tokens=max_output_tokens,
            )
        except LLMError as error:
            reason: StopReason = "timeout" if self._clock() >= state.deadline - MIN_CALL_SECONDS else "llm_error"
            log_event(logger, "llm_call", level=logging.ERROR, run_id=state.run_id, step=state.llm_calls, ok=False, error=str(error), retryable=error.retryable)
            raise _StopTurn(reason, str(error)) from error
        state.input_tokens += response.input_tokens
        state.output_tokens += response.output_tokens
        log_event(
            logger,
            "llm_call",
            run_id=state.run_id,
            step=state.llm_calls,
            ok=True,
            model=response.model,
            with_tools=bool(tools),
            structured=response_schema is not None,
            tool_calls=[call.name for call in response.tool_calls],
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            latency_ms=response.latency_ms,
        )
        return response

    # ---------- Utilidades ----------

    def _emitter(self, sink: EventSink | None, state: _TurnState) -> Callable[..., None]:
        def emit(event_type: EventType, label: str, *, tool: str | None = None, ok: bool | None = None) -> None:
            if sink is None:
                return
            try:
                sink(AgentEvent(type=event_type, label=label, step=state.llm_calls, tool=tool, ok=ok))
            except Exception:  # noqa: BLE001  (un error mostrando progreso nunca rompe el turno)
                logger.warning("Falló el callback de eventos del agente", exc_info=True)

        return emit

    def _result(self, state: _TurnState, reason: StopReason, *, reply: AssistantReply | None = None, message: str | None = None) -> AgentResult:
        base = {
            "run_id": state.run_id,
            "stop_reason": reason,
            "fallback": reason != "final",
            "llm_calls": state.llm_calls,
            "tools_used": state.tools_used,
            "input_tokens": state.input_tokens,
            "output_tokens": state.output_tokens,
            "duration_ms": round((self._clock() - state.started) * 1000, 1),
            "cart_updated": state.cart_updated,
        }
        if reply is None:
            return AgentResult(message=message or prompts.FALLBACK_STOPPED, **base)
        return AgentResult(
            message=reply.message,
            intent=reply.intent,
            recommended_product_ids=reply.recommended_product_ids,
            compare_product_ids=reply.compare_product_ids,
            needs_clarification=reply.needs_clarification,
            clarification_question=reply.clarification_question,
            **base,
        )


# Saca el objeto JSON de la respuesta (los modelos a veces lo rodean de texto o de ```json).
def _extract_json(text: str) -> str:
    """Devuelve el primer objeto JSON del texto; lanza ValueError si no hay ninguno."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("la respuesta no contiene un objeto JSON")
    return text[start : end + 1]
