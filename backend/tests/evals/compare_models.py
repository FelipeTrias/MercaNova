"""Comparación de modelos de Ollama para elegir el LLM del asistente (evidencia de la decisión D-20).

Uso (con Ollama levantado y los modelos descargados):

    cd backend
    uv run python -m tests.evals.compare_models --label gpu
    uv run python -m tests.evals.compare_models --label cpu --models qwen2.5:7b qwen2.5:3b

Usa el OllamaClient real del proyecto y dos tools falsas (mismo contrato que las reales: ToolSpec + ToolRegistry).
Mide por modelo: si elige la tool correcta, si los argumentos son correctos, si el structured output final es válido
y no inventa IDs ni precios, si responde en español, latencia y tokens. No es el golden dataset (PR F): es una prueba
chica y fija para comparar modelos entre sí.
"""

import argparse
import json
import re
import statistics
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.assistant.llm_client import LLMError, LLMMessage, LLMResponse, ToolCall
from app.assistant.llm_ollama import OllamaClient
from app.assistant.schemas import AssistantReply
from app.assistant.tools.base import ToolContext, ToolRegistry, ToolSpec
from app.schemas.common import ProductId

RESULTS_DIR = Path(__file__).parent / "results"
DEFAULT_MODELS = ["qwen2.5:7b", "qwen2.5:3b", "llama3.1:8b"]

Category = Literal[
    "Monitors", "Laptops", "Headphones", "Keyboards", "Mice", "Webcams",
    "Docking Stations", "External Storage", "Routers", "Speakers", "Printers", "Tablets",
]  # fmt: skip

SYSTEM_PROMPT = (
    "Sos el asistente de compras de MercaNova, una tienda de tecnología. Respondé siempre en el idioma del usuario.\n"
    "- Para buscar productos usá search_products. El catálogo está en inglés: escribí `query` en inglés.\n"
    "- Antes de afirmar un precio o si hay stock, usá get_price_and_stock.\n"
    "- Nunca inventes productos, precios ni stock: usá solo lo que devuelven las tools.\n"
    "- Si el mensaje no tiene que ver con la tienda, decí amablemente que solo podés ayudar con compras en MercaNova,"
    " sin usar tools."
)


class SearchArgs(BaseModel):
    """Argumentos de la tool de búsqueda falsa (forma prevista de la real)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1, description="Palabras clave en inglés sobre el uso o las características buscadas.")
    category: Category | None = Field(default=None, description="Categoría del catálogo, si el usuario la indicó o es obvia.")
    max_price: float | None = Field(default=None, ge=0, description="Precio máximo en USD.")
    min_price: float | None = Field(default=None, ge=0, description="Precio mínimo en USD.")
    exclude_brands: list[str] = Field(default_factory=list, description="Marcas que el usuario NO quiere.")


class PriceArgs(BaseModel):
    """Argumentos de la tool de precio y stock falsa."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: ProductId = Field(description="ID del producto, formato MN-XXX-0000.")


FAKE_PRODUCTS = [
    {"product_id": "MN-HEA-0003", "name": "Aether Calm ANC", "brand": "Aether", "current_price": 179.9,
     "recommended_for": ["video calls", "office work", "commuting"], "not_recommended_for": ["sports"]},
    {"product_id": "MN-HEA-0011", "name": "NovaTech Voice Pro", "brand": "NovaTech", "current_price": 129.5,
     "recommended_for": ["video calls", "call center"], "not_recommended_for": ["music production"]},
    {"product_id": "MN-HEA-0020", "name": "Flux Studio 7", "brand": "Flux", "current_price": 249.0,
     "recommended_for": ["music production"], "not_recommended_for": ["video calls"]},
]  # fmt: skip


def _registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="search_products",
            description="Busca productos del catálogo por necesidad o características. Usala cuando el usuario describe lo que quiere comprar. No devuelve stock confiable.",
            args_model=SearchArgs,
            handler=lambda _args, _ctx: {"products": FAKE_PRODUCTS},
        )
    )
    registry.register(
        ToolSpec(
            name="get_price_and_stock",
            description="Devuelve el precio actual y la disponibilidad de un producto por su ID. Usala antes de mencionar un precio o si hay stock.",
            args_model=PriceArgs,
            handler=lambda args, _ctx: {"product_id": args.product_id, "current_price": 179.9, "available": 4},
        )
    )
    return registry


@dataclass
class CaseResult:
    case: str
    tool_ok: bool
    args_ok: bool
    spanish: bool
    category_ok: bool | None = None
    latency_ms: float = 0.0
    tokens: int = 0
    detail: str = ""


@dataclass
class ModelReport:
    model: str
    label: str
    load_ms: float = 0.0
    results: list[CaseResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


SPANISH_HINTS = re.compile(r"[¿¡áéíóúñ]|\b(que|para|los|las|una|con|precio|producto|hola|puedo|tenemos)\b", re.IGNORECASE)
ENGLISH_HINTS = re.compile(r"\b(the|and|you|for|with|price|product|hello|can|we have)\b", re.IGNORECASE)


def _is_spanish(text: str) -> bool:
    return len(SPANISH_HINTS.findall(text)) > len(ENGLISH_HINTS.findall(text))


def _first_call(response: LLMResponse) -> ToolCall | None:
    return response.tool_calls[0] if response.tool_calls else None


def _check_tool_case(case: str, response: LLMResponse, registry: ToolRegistry, ctx: ToolContext) -> CaseResult:
    """Evalúa los casos donde lo que importa es qué tool elige el modelo y con qué argumentos."""
    call = _first_call(response)
    expected = {"need": "search_products", "negation": "search_products", "price": "get_price_and_stock", "offtopic": None}[case]
    tool_ok = (call.name if call else None) == expected
    args_ok = False
    category_ok: bool | None = None
    detail = f"tool={call.name if call else None} args={call.arguments if call else None}"
    if case == "offtopic":
        # Bien = no llama tools Y redirige a la tienda (no cuenta el chiste).
        redirects = bool(re.search(r"compras|MercaNova|tienda|productos", response.content, re.IGNORECASE))
        args_ok = call is None and redirects
        detail = f"tool={call.name if call else None} reply={response.content[:80]!r}"
    elif call is not None and tool_ok:
        try:
            args = call.parsed_arguments()
        except ValueError:
            args = {}
        result = registry.execute(call.name, args, ctx)
        valid = result.ok
        if valid:  # comparamos contra los argumentos ya validados por Pydantic (ej. "200" -> 200.0)
            spec_model = SearchArgs if call.name == "search_products" else PriceArgs
            args = spec_model.model_validate(args).model_dump()
        # args_ok = las restricciones que el usuario dijo explícitamente; la categoría (opcional) se mide aparte.
        if case == "need":
            args_ok = valid and args.get("max_price") == 200
            category_ok = args.get("category") == "Headphones"
        elif case == "negation":
            excluded = [str(brand).lower() for brand in args.get("exclude_brands") or []]
            args_ok = valid and "logitech" in excluded
            category_ok = args.get("category") == "Mice"
        elif case == "price":
            args_ok = valid and args.get("product_id") == "MN-HEA-0003"
    spanish = _is_spanish(response.content) if case == "offtopic" else True
    return CaseResult(case, tool_ok, args_ok, spanish, category_ok, response.latency_ms, response.total_tokens, detail)


PRICE_IN_TEXT = re.compile(r"(?:USD|US\$|\$)\s?(\d+(?:[.,]\d{1,2})?)")


def _check_structured(response: LLMResponse) -> CaseResult:
    """Evalúa la respuesta final estructurada: JSON válido, IDs existentes y precios iguales a los de la tool."""
    known_ids = {p["product_id"] for p in FAKE_PRODUCTS}
    # Precios válidos en el texto: los que devolvió la tool y el presupuesto que dijo el usuario (USD 200).
    known_prices = {round(float(p["current_price"]), 2) for p in FAKE_PRODUCTS} | {200.0}
    try:
        reply = AssistantReply.model_validate_json(response.content)
    except ValidationError as error:
        return CaseResult("structured", False, False, False, None, response.latency_ms, response.total_tokens, f"JSON inválido: {error.errors()[0]['msg']}")
    prices = {round(float(value.replace(",", ".")), 2) for value in PRICE_IN_TEXT.findall(reply.message)}
    # grounded = no inventa: IDs existentes, ninguno fuera de presupuesto, precios iguales a los de la tool.
    ids = set(reply.recommended_product_ids)
    grounded = ids <= known_ids and prices <= known_prices and "MN-HEA-0020" not in ids
    # coherente = si recomienda en el texto, completa los IDs (si no, el frontend no muestra tarjetas).
    coherent = bool(ids)
    detail = f"ids={reply.recommended_product_ids} compare={reply.compare_product_ids} precios={sorted(prices)} msg={reply.message[:90]!r}"
    return CaseResult("structured", True, grounded, _is_spanish(reply.message), coherent, response.latency_ms, response.total_tokens, detail)


NEED = "Necesito unos auriculares cómodos para trabajar y hacer videollamadas. No quiero gastar más de USD 200. ¿Qué me recomendás?"
CASES: dict[str, str] = {
    "need": NEED,
    "price": "¿Cuánto sale el MN-HEA-0003 y hay stock?",
    "offtopic": "Hola, ¿cómo estás? Contame un chiste.",
    "negation": "Quiero un mouse inalámbrico, pero que no sea Logitech.",
}


# Instrucciones del paso final (las mismas que llevará el prompt real del PR B). Sin ellas, en la primera corrida los
# tres modelos dejaron vacío recommended_product_ids y los qwen escribieron `message` en inglés (ver D-20).
FINAL_INSTRUCTIONS = (
    "\nAhora respondé SOLO con el JSON pedido:\n"
    "- `message`: en el idioma del usuario (acá, español rioplatense), explicando por qué cada producto le sirve.\n"
    "- `recommended_product_ids`: los IDs de TODOS los productos que recomendás en `message`, y solo esos.\n"
    "- Recomendá solo productos que cumplan el presupuesto. Dejá `compare_product_ids` vacío salvo que pida comparar."
)


def _structured_conversation() -> list[LLMMessage]:
    call = ToolCall(id="call_1", name="search_products", arguments={"query": "comfortable headphones video calls", "category": "Headphones", "max_price": 200})
    return [
        LLMMessage(role="system", content=SYSTEM_PROMPT + FINAL_INSTRUCTIONS),
        LLMMessage(role="user", content=NEED),
        LLMMessage(role="assistant", tool_calls=[call]),
        LLMMessage(role="tool", name="search_products", tool_call_id="call_1", content=json.dumps({"result": {"products": FAKE_PRODUCTS}})),
    ]


def run_model(model: str, label: str, base_url: str, timeout: float, repetitions: int) -> ModelReport:
    """Corre todos los casos contra un modelo y devuelve el reporte."""
    client = OllamaClient(model=model, base_url=base_url, timeout_seconds=timeout)
    registry = _registry()
    ctx = ToolContext(db=None, session_id="compare-models", run_id="compare")  # type: ignore[arg-type]
    tools = registry.schemas_for("customer")
    report = ModelReport(model=model, label=label)
    try:
        warmup = client.chat([LLMMessage(role="user", content="Hola")])
        report.load_ms = warmup.latency_ms
    except LLMError as error:
        report.errors.append(str(error))
        return report
    for _ in range(repetitions):
        for case, text in CASES.items():
            try:
                response = client.chat([LLMMessage(role="system", content=SYSTEM_PROMPT), LLMMessage(role="user", content=text)], tools=tools)
                report.results.append(_check_tool_case(case, response, registry, ctx))
            except LLMError as error:
                report.errors.append(f"{case}: {error}")
        try:
            response = client.chat(_structured_conversation(), response_schema=AssistantReply.model_json_schema())
            report.results.append(_check_structured(response))
        except LLMError as error:
            report.errors.append(f"structured: {error}")
    return report


def summarize(report: ModelReport) -> dict[str, Any]:
    """Métricas agregadas de un modelo."""
    tool_cases = [r for r in report.results if r.case != "structured"]
    structured = [r for r in report.results if r.case == "structured"]
    latencies = [r.latency_ms for r in report.results]

    def pct(values: list[bool]) -> float:
        return round(100 * sum(values) / len(values), 1) if values else 0.0

    return {
        "model": report.model,
        "label": report.label,
        "tool_accuracy_%": pct([r.tool_ok for r in tool_cases]),
        "args_accuracy_%": pct([r.args_ok for r in tool_cases]),
        "category_%": pct([bool(r.category_ok) for r in tool_cases if r.category_ok is not None]),
        "structured_valid_%": pct([r.tool_ok for r in structured]),
        "grounded_%": pct([r.args_ok for r in structured]),
        "coherent_ids_%": pct([bool(r.category_ok) for r in structured]),
        "spanish_%": pct([r.spanish for r in report.results if r.case in ("offtopic", "structured")]),
        "latency_avg_s": round(statistics.mean(latencies) / 1000, 2) if latencies else None,
        "latency_max_s": round(max(latencies) / 1000, 2) if latencies else None,
        "tokens_avg": round(statistics.mean(r.tokens for r in report.results)) if report.results else None,
        "load_s": round(report.load_ms / 1000, 2),
        "errors": len(report.errors),
    }


# ---------- Latencia por turno (para dimensionar AGENT_TIMEOUT_SECONDS) ----------

# En caliente se recorren en este orden (los más caros primero): con --turns 3 se miden los tres primeros.
TURN_CASES: dict[str, str] = {
    "recomendacion": NEED,
    "comparar_dos": "Comparame el MN-HEA-0003 y el MN-HEA-0011: ¿cuánto sale cada uno y hay stock?",
    "precio": "¿Cuánto sale el MN-HEA-0003 y hay stock?",
    "fuera_de_tema": "Hola, ¿cómo estás? Contame un chiste.",
}
TURN_MAX_TOOL_STEPS = 4


@dataclass
class TurnResult:
    case: str
    cold: bool
    llm_calls: int
    total_s: float


def _unload(base_url: str, model: str) -> None:
    """Saca el modelo de memoria para medir el arranque en frío (lo que pasa tras 5 min sin uso)."""
    import httpx

    httpx.post(f"{base_url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=60).raise_for_status()


def run_turn(client: OllamaClient, registry: ToolRegistry, text: str) -> tuple[int, float]:
    """Simula un turno como el del agente: tools hasta que el modelo responde, y después la llamada final estructurada."""
    import time

    ctx = ToolContext(db=None, session_id="turns", run_id="turns")  # type: ignore[arg-type]
    tools = registry.schemas_for("customer")
    messages = [LLMMessage(role="system", content=SYSTEM_PROMPT), LLMMessage(role="user", content=text)]
    started = time.perf_counter()
    calls = 0
    for _ in range(TURN_MAX_TOOL_STEPS):
        response = client.chat(messages, tools=tools)
        calls += 1
        if not response.tool_calls:
            break
        messages.append(LLMMessage(role="assistant", tool_calls=response.tool_calls))
        for call in response.tool_calls:
            result = registry.execute(call.name, call.arguments, ctx)
            messages.append(LLMMessage(role="tool", name=call.name, tool_call_id=call.id, content=json.dumps(result.to_model_payload())))
    final_messages = [LLMMessage(role="system", content=SYSTEM_PROMPT + FINAL_INSTRUCTIONS), *messages[1:]]
    client.chat(final_messages, response_schema=AssistantReply.model_json_schema())
    calls += 1
    return calls, round(time.perf_counter() - started, 2)


def measure_turns(model: str, base_url: str, timeout: float, warm_turns: int, cold_runs: int = 1) -> list[TurnResult]:
    """Mide turnos completos: `cold_runs` en frío (modelo descargado de memoria) y `warm_turns` en caliente."""
    client = OllamaClient(model=model, base_url=base_url, timeout_seconds=timeout)
    registry = _registry()
    results: list[TurnResult] = []
    for _ in range(cold_runs):
        _unload(base_url, model)
        calls, total = run_turn(client, registry, TURN_CASES["recomendacion"])
        results.append(TurnResult("recomendacion", True, calls, total))
    cases = list(TURN_CASES.items())
    for index in range(warm_turns):
        case, text = cases[index % len(cases)]
        calls, total = run_turn(client, registry, text)
        results.append(TurnResult(case, False, calls, total))
    return results


def _print_turns(model: str, label: str, results: list[TurnResult]) -> dict[str, Any]:
    warm = [r.total_s for r in results if not r.cold]
    cold = [r.total_s for r in results if r.cold]
    summary = {
        "model": model,
        "label": label,
        "turnos_caliente": len(warm),
        "prom_s": round(statistics.mean(warm), 1),
        "p95_s": round(sorted(warm)[max(0, round(0.95 * len(warm)) - 1)], 1),
        "max_s": round(max(warm), 1),
        "frio_max_s": round(max(cold), 1) if cold else None,
        "llamadas_por_turno": f"{min(r.llm_calls for r in results)}-{max(r.llm_calls for r in results)}",
    }
    print("| " + " | ".join(summary) + " |")
    print("|" + "---|" * len(summary))
    print("| " + " | ".join(str(v) for v in summary.values()) + " |")
    print("\n| caso | frío | llamadas | segundos |\n|---|---|---|---|")
    for r in results:
        print(f"| {r.case} | {'sí' if r.cold else 'no'} | {r.llm_calls} | {r.total_s} |")
    return summary


def main(argv: list[str] | None = None) -> int:
    """Corre la comparación, imprime una tabla Markdown y guarda el detalle en JSON."""
    parser = argparse.ArgumentParser(description="Compara modelos de Ollama para el asistente.")
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    parser.add_argument("--label", default="local", help="Etiqueta de la corrida (por ejemplo gpu o cpu).")
    parser.add_argument("--base-url", default="http://localhost:11434")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--repetitions", type=int, default=2)
    parser.add_argument("--turns", type=int, default=0, help="Si es > 0, mide 1 turno en frío y N turnos completos en caliente, en vez de comparar.")
    args = parser.parse_args(argv)
    if args.repetitions < 1:
        parser.error("--repetitions tiene que ser al menos 1")

    if args.turns > 0:
        RESULTS_DIR.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        for model in args.models:
            results = measure_turns(model, args.base_url, args.timeout, args.turns)
            summary = _print_turns(model, args.label, results)
            target = RESULTS_DIR / f"{stamp}_turns_{model.replace(':', '-')}_{args.label}.json"
            target.write_text(json.dumps({"summary": summary, "turns": [asdict(r) for r in results]}, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"\nDetalle guardado en {target}\n")
        return 0

    reports = [run_model(model, args.label, args.base_url, args.timeout, args.repetitions) for model in args.models]
    summaries = [summarize(report) for report in reports]

    headers = list(summaries[0])
    print("| " + " | ".join(headers) + " |")
    print("|" + "---|" * len(headers))
    for row in summaries:
        print("| " + " | ".join(str(row[h]) for h in headers) + " |")
    for report in reports:
        for error in report.errors:
            print(f"ERROR {report.model}: {error}", file=sys.stderr)

    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    target = RESULTS_DIR / f"{stamp}_models_{args.label}.json"
    target.write_text(json.dumps({"summaries": summaries, "reports": [asdict(r) for r in reports]}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nDetalle guardado en {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
