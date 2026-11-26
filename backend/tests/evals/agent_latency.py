"""Latencia por turno antes/después del contexto mínimo (evidencia de D-22) y prueba manual del agente.

    cd backend
    uv run python -m tests.evals.agent_latency --compare            # mide "antes" vs "después" (3 turnos c/u)
    uv run python -m tests.evals.agent_latency --ask "Necesito auriculares para videollamadas hasta USD 200"

Usa Ollama real, datos reales del Excel y tools FALSAS (solo de evals): las reales las implementan Descubrir y
Comprar. Las tools devuelven a propósito la ficha completa: en "después" la compacta el agente según `model_fields`.
- antes:   tools sin model_fields, 6 turnos de historial, loop + llamada final estructurada siempre aparte.
- después: ShoppingAgent real (compactación por tool + red de seguridad, 3 turnos + resumen de estado, JSON desde el loop).
"""

import argparse
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.assistant.agent import AgentConfig, AgentEvent, ShoppingAgent
from app.assistant.llm_client import LLMMessage, RetryingLLMClient
from app.assistant.llm_ollama import OllamaClient
from app.assistant.prompts import FINAL_FORMAT_INSTRUCTIONS, SYSTEM_PROMPT
from app.assistant.schemas import AssistantReply
from app.assistant.tools import build_registry
from app.assistant.tools.base import ToolContext, ToolRegistry, ToolSpec
from app.db.session import build_engine, init_db
from app.schemas.common import ProductId
from app.seed.loader import load_catalog
from app.seed.seed import run_seed
from app.services.chat_history import save_assistant_message, save_user_message

DATASET = Path(__file__).resolve().parents[3] / "data" / "MercaNova_dataset_obligatorio_2.xlsx"
RESULTS_DIR = Path(__file__).parent / "results"
SESSION = "latency-session-01"
TURNS = {
    "recomendacion": "Necesito unos auriculares cómodos para trabajar y hacer videollamadas. No quiero gastar más de USD 200. ¿Qué me recomendás?",
    "comparar_dos": "Comparame el MN-HEA-0003 y el MN-HEA-0011: ¿cuánto sale cada uno y hay stock?",
    "precio": "¿Cuánto sale el MN-HEA-0003 y hay stock?",
}
PAST_TURNS = [
    ("Hola, ¿qué vendés?", "¡Hola! Soy el asistente de MercaNova: te ayudo a encontrar productos de tecnología como monitores, laptops, auriculares, teclados y más. ¿Qué estás buscando?"),
    ("Quiero ver monitores para programar", "Para programar te conviene un monitor de 27 pulgadas con buena resolución. ¿Tenés un presupuesto en mente?"),
    ("Hasta 400 dólares", "Con hasta USD 400 hay varias opciones QHD de 27 pulgadas. Te puedo mostrar las que tienen mejor puntaje."),
    ("Mejor dejalo, ahora quiero un mouse", "Perfecto. ¿Lo querés inalámbrico o con cable? ¿Lo vas a usar para trabajar o para jugar?"),
    ("Inalámbrico para trabajar", "Para trabajar te recomiendo un mouse inalámbrico ergonómico y silencioso. ¿Querés que te muestre opciones?"),
    ("No, gracias. Ahora pensemos en auriculares", "¡Dale! Contame para qué los vas a usar y si tenés un presupuesto."),
]


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, description="Palabras clave en inglés.")
    category: str | None = None
    max_price: float | None = Field(default=None, ge=0)
    exclude_brands: list[str] = Field(default_factory=list)


class IdArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    product_id: ProductId


def _full_products() -> dict[str, dict[str, Any]]:
    """Fichas completas (como devolvería una tool sin cuidado del contexto) armadas con el Excel real."""
    data = load_catalog(DATASET)
    prices = {p.product_id: p for p in data.prices}
    stock: dict[str, int] = {}
    for item in data.inventory:
        stock[item.product_id] = stock.get(item.product_id, 0) + item.available_qty
    specs: dict[str, list[dict[str, Any]]] = {}
    for spec in data.specs:
        specs.setdefault(spec.product_id, []).append({"group": spec.attribute_group, "name": spec.attribute_name, "value": spec.value_text or spec.value_number, "unit": spec.unit})
    products = {}
    for p in data.products:
        products[p.product_id] = {
            **p.model_dump(mode="json"),
            "recommended_for": (p.recommended_for or "").split("; "),
            "not_recommended_for": (p.not_recommended_for or "").split("; ") if p.not_recommended_for else [],
            "key_features": (p.key_features or "").split("; "),
            "tags": (p.tags or "").split("; "),
            "current_price": prices[p.product_id].current_price,
            "list_price": prices[p.product_id].list_price,
            "available": stock.get(p.product_id, 0),
            "specs": specs.get(p.product_id, []),
        }
    return products


def _registry(products: dict[str, dict[str, Any]], compact: bool) -> ToolRegistry:
    def search(args: SearchArgs, _ctx: ToolContext) -> dict[str, Any]:
        found = [p for p in products.values() if p["category"] == "Headphones" and p["active"] and (args.max_price is None or p["current_price"] <= args.max_price)]
        return {"products": sorted(found, key=lambda p: -p["rating"])[:10]}

    def price(args: IdArgs, _ctx: ToolContext) -> dict[str, Any]:
        p = products.get(args.product_id)
        if p is None:
            return {"error": "no existe"}
        return {**p, "stock_status": "in_stock" if p["available"] > 2 else "low_stock"}

    search_fields = frozenset({"products", "product_id", "name", "brand", "current_price", "available", "recommended_for", "not_recommended_for"})
    price_fields = frozenset({"product_id", "name", "current_price", "list_price", "available", "stock_status"})
    return build_registry(
        [
            ToolSpec(name="search_products", description="Busca productos del catálogo por necesidad. Usala cuando el usuario describe lo que quiere.",
                     args_model=SearchArgs, handler=search, model_fields=search_fields if compact else None, read_only=True),
            ToolSpec(name="get_price_and_stock", description="Precio actual y stock de un producto por ID. Usala antes de afirmar precio o stock.",
                     args_model=IdArgs, handler=price, model_fields=price_fields if compact else None, read_only=True),
        ]
    )  # fmt: skip


def _db(with_history: bool) -> Session:
    engine = build_engine("sqlite://", poolclass=StaticPool)
    init_db(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    run_seed(session, DATASET)
    if with_history:
        for user, assistant in PAST_TURNS:
            save_user_message(session, SESSION, user)
            save_assistant_message(session, SESSION, assistant, "run_past", {"recommended_product_ids": []})
    return session


def turn_before(llm: OllamaClient, registry: ToolRegistry, text: str) -> tuple[float, int, int]:
    """Diseño ingenuo: ficha completa, 6 turnos de historial y llamada final estructurada siempre aparte."""
    history = [LLMMessage(role=r, content=c) for user, assistant in PAST_TURNS for r, c in (("user", user), ("assistant", assistant))]
    messages = [LLMMessage(role="system", content=SYSTEM_PROMPT), *history, LLMMessage(role="user", content=text)]
    ctx = ToolContext(db=None, session_id=SESSION, run_id="before")  # type: ignore[arg-type]
    started, calls, tokens = time.perf_counter(), 0, 0
    for _ in range(4):
        response = llm.chat(messages, tools=registry.schemas_for("customer"))
        calls, tokens = calls + 1, tokens + response.input_tokens
        if not response.tool_calls:
            break
        messages.append(LLMMessage(role="assistant", tool_calls=response.tool_calls))
        for call in response.tool_calls:
            result = registry.execute(call.name, call.arguments, ctx)
            messages.append(LLMMessage(role="tool", name=call.name, tool_call_id=call.id, content=json.dumps(result.to_model_payload(), ensure_ascii=False, default=str)))
    final = llm.chat([LLMMessage(role="system", content=SYSTEM_PROMPT + "\n\n" + FINAL_FORMAT_INSTRUCTIONS), *messages[1:]], response_schema=AssistantReply.model_json_schema())
    return round(time.perf_counter() - started, 1), calls + 1, tokens + final.input_tokens


def _log_to_file(target: Path) -> None:
    """Manda los logs JSON del agente a un archivo (detalle por llamada: tokens, latencia, correcciones)."""
    import logging

    from app.observability.logging import JsonFormatter

    handler = logging.FileHandler(target, encoding="utf-8")
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)


def compare(model: str, base_url: str, only_after: bool = False, rounds: int = 1) -> int:
    """Mide 3 turnos en caliente por vuelta con cada variante e imprime la tabla."""
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y-%m-%d_%H%M}"
    _log_to_file(RESULTS_DIR / f"{stamp}_context_{model.replace(':', '-')}_logs.jsonl")
    products = _full_products()
    llm = OllamaClient(model=model, base_url=base_url, timeout_seconds=300)
    llm.chat([LLMMessage(role="user", content="hola")])  # carga el modelo: medimos en caliente
    rows: list[dict[str, Any]] = []
    before_registry = _registry(products, compact=False)
    for case, text in ([] if only_after else TURNS.items()):
        seconds, calls, tokens = turn_before(llm, before_registry, text)
        rows.append({"variante": "antes", "caso": case, "segundos": seconds, "llamadas": calls, "tokens_entrada": tokens})
        print(rows[-1], flush=True)
    for case, text in [item for _ in range(rounds) for item in TURNS.items()]:
        db = _db(with_history=True)
        agent = ShoppingAgent(llm, _registry(products, compact=True), AgentConfig(turn_timeout_seconds=600, max_tokens=100000))
        started = time.perf_counter()
        result = agent.run_turn(db, SESSION, text)
        rows.append({"variante": "después", "caso": case, "segundos": round(time.perf_counter() - started, 1), "llamadas": result.llm_calls,
                     "tokens_entrada": result.input_tokens, "stop": result.stop_reason, "ids": result.recommended_product_ids})  # fmt: skip
        print(rows[-1], flush=True)
    print("\n| variante | prom. s | peor s | llamadas prom. | tokens de entrada prom. |\n|---|---|---|---|---|")
    for variant in ("antes", "después"):
        subset = [r for r in rows if r["variante"] == variant]
        if not subset:
            continue
        print(f"| {variant} | {statistics.mean(r['segundos'] for r in subset):.1f} | {max(r['segundos'] for r in subset):.1f} | "
              f"{statistics.mean(r['llamadas'] for r in subset):.1f} | {statistics.mean(r['tokens_entrada'] for r in subset):.0f} |")  # fmt: skip
    target = RESULTS_DIR / f"{stamp}_context_{model.replace(':', '-')}.json"
    target.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nDetalle guardado en {target}")
    return 0


def ask(model: str, base_url: str, text: str) -> int:
    """Prueba manual: corre un turno del agente real e imprime los eventos y la respuesta."""
    db = _db(with_history=False)
    llm = RetryingLLMClient(OllamaClient(model=model, base_url=base_url, timeout_seconds=60))
    agent = ShoppingAgent(llm, _registry(_full_products(), compact=True))

    def show(event: AgentEvent) -> None:
        print(f"  [{event.type}] {event.label}" + (f" ({'ok' if event.ok else 'error'})" if event.ok is not None else ""), flush=True)

    result = agent.run_turn(db, SESSION, text, on_event=show)
    print(json.dumps(result.model_dump(), indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada."""
    parser = argparse.ArgumentParser(description="Latencia del agente y prueba manual.")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--base-url", default="http://localhost:11434")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--compare", action="store_true", help="Mide antes/después del contexto mínimo.")
    group.add_argument("--ask", metavar="MENSAJE", help="Corre un turno del agente con este mensaje.")
    parser.add_argument("--only-after", action="store_true", help="Con --compare, mide solo la variante \"después\".")
    parser.add_argument("--rounds", type=int, default=1, help="Vueltas de los 3 turnos (más vueltas = menos ruido).")
    args = parser.parse_args(argv)
    if args.compare:
        return compare(args.model, args.base_url, args.only_after, args.rounds)
    return ask(args.model, args.base_url, args.ask)


if __name__ == "__main__":
    sys.exit(main())
