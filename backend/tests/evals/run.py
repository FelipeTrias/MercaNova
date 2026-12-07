"""Runner del golden dataset del asistente (Asistir F). Corre contra el LLM real; no va en la CI (D-14).

    cd backend
    uv run python -m tests.evals.run                         # todos los casos, modelo de .env
    uv run python -m tests.evals.run --case search-negation-brand
    uv run python -m tests.evals.run --model qwen3:8b

Cada caso corre con el ShoppingAgent real (tools reales, índice de Chroma real) sobre una COPIA de la base, así
add_to_cart no ensucia los datos. Métricas: task success, tool accuracy, grounding (IDs, restricciones y precios
contra SQLite) y latencia p50/p95. El detalle queda en tests/evals/results/<fecha>_<modelo>.json (no se versiona).
"""

import argparse
import json
import re
import shutil
import statistics
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.assistant.agent import AgentConfig, ShoppingAgent
from app.assistant.guardrails import PRICE_PATTERN, PRICE_TOLERANCE, STOCK_PATTERN, numbers_in, parse_amount
from app.assistant.llm_client import create_llm_client
from app.assistant.tools import build_registry
from app.assistant.tools.base import ToolContext, ToolRegistry, ToolResult
from app.config import get_settings
from app.db.models import Product
from app.db.session import build_engine
from app.services.chat_history import save_assistant_message, save_user_message

GOLDEN = Path(__file__).parent / "golden.yaml"
RESULTS_DIR = Path(__file__).parent / "results"
# El modelo responde en español: una advertencia es "no se recomienda", "no es ideal", "no son aptos", etc.
WARNING_PATTERN = re.compile(r"no (?:se )?recomiend|no (?:es|son) (?:ideal|recomendad|apt|adecuad)|ojo|advert|tené en cuenta|tener en cuenta", re.IGNORECASE)


@dataclass
class ToolCallRecord:
    name: str
    arguments: Any
    ok: bool
    error: str | None
    data: dict[str, Any] | None


@dataclass
class CaseResult:
    id: str
    category: str
    passed: bool = False
    tool_ok: bool = False
    grounded: bool = True
    seconds: float = 0.0
    problems: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    message: str = ""
    intent: str | None = None
    recommended: list[str] = field(default_factory=list)
    fallback: bool = False
    stop_reason: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class RecordingRegistry(ToolRegistry):
    """El registro real, pero guarda cada llamada (nombre, argumentos y resultado) para evaluar el turno."""

    def __init__(self, base: ToolRegistry) -> None:
        self.__dict__.update(base.__dict__)
        self.calls: list[ToolCallRecord] = []

    def execute(self, name: str, arguments: dict[str, Any] | str | None, ctx: ToolContext) -> ToolResult:
        result = super().execute(name, arguments, ctx)
        self.calls.append(ToolCallRecord(name, arguments, result.ok, result.error, result.data))
        return result


def _walk(data: Any, ids: set[str], numbers: set[float]) -> None:
    if isinstance(data, bool):
        return
    if isinstance(data, (int, float)):
        numbers.add(float(data))
    elif isinstance(data, str):
        numbers.update(numbers_in(data))
    elif isinstance(data, dict):
        if isinstance(data.get("product_id"), str):
            ids.add(data["product_id"])
        for value in data.values():
            _walk(value, ids, numbers)
    elif isinstance(data, list):
        for item in data:
            _walk(item, ids, numbers)


def _price(product: Product) -> float | None:
    return product.price.current_price_cents / 100 if product.price else None


def check_grounding(db: Session, case: dict[str, Any], message: str, recommended: list[str], calls: list[ToolCallRecord]) -> list[str]:
    """IDs existentes y del turno, restricciones del caso, precios y stock mencionados contra la base y las tools."""
    problems: list[str] = []
    tool_ids: set[str] = set()
    tool_numbers: set[float] = set()
    for call in calls:
        _walk(call.data, tool_ids, tool_numbers)
        _walk(call.arguments, tool_ids, tool_numbers)
    constraints = (case.get("expected") or {}).get("recommended") or {}

    for product_id in recommended:
        product = db.get(Product, product_id)
        if product is None:
            problems.append(f"recomienda {product_id}, que no existe")
            continue
        if not product.active:
            problems.append(f"recomienda {product_id}, que no está activo")
        if constraints.get("only_ids_from_tools") and product_id not in tool_ids:
            problems.append(f"recomienda {product_id} sin que haya salido de una tool")
        if constraints.get("category") and product.category != constraints["category"]:
            problems.append(f"{product_id} es {product.category}, no {constraints['category']}")
        price = _price(product)
        if constraints.get("min_price") is not None and (price is None or price < constraints["min_price"]):
            problems.append(f"{product_id} no llega al precio mínimo esperado de {constraints['min_price']}")
        if constraints.get("max_price") is not None and (price is None or price > constraints["max_price"]):
            problems.append(f"{product_id} cuesta {price}, más que el presupuesto {constraints['max_price']}")
        if product.brand.name in (constraints.get("excluded_brands") or []):
            problems.append(f"{product_id} es de la marca excluida {product.brand.name}")
        for use in constraints.get("excluded_not_recommended_for") or []:
            if use.lower() in (product.not_recommended_for or "").lower() and not WARNING_PATTERN.search(message):
                problems.append(f"{product_id} no se recomienda para '{use}' y no lo advierte")

    # Precios del texto: tienen que ser el precio (actual o de lista) de algún producto que vio el turno,
    # un número que devolvió una tool o el presupuesto del usuario.
    known_prices = set(tool_numbers) | numbers_in(case.get("input", "") or "")
    for product_id in tool_ids | set(recommended):
        product = db.get(Product, product_id)
        if product is not None and product.price is not None:
            known_prices.add(product.price.current_price_cents / 100)
            known_prices.add(product.price.list_price_cents / 100)
    for match in PRICE_PATTERN.finditer(message):
        amount = parse_amount(match.group(1) or match.group(2))
        if amount is not None and not any(abs(amount - known) <= PRICE_TOLERANCE for known in known_prices):
            problems.append(f"precio sin respaldo en el texto: {match.group(0)}")
    for match in STOCK_PATTERN.finditer(message):
        if float(match.group(1)) not in tool_numbers:
            problems.append(f"stock sin respaldo en el texto: {match.group(0)}")
    return problems


def check_tools(expected: dict[str, Any], used: list[str]) -> list[str]:
    problems = [f"no llamó {tool}" for tool in expected.get("tools") or [] if tool not in used]
    any_of = expected.get("tools_any") or []
    if any_of and not any(tool in used for tool in any_of):
        problems.append(f"no llamó ninguna de {', '.join(any_of)}")
    problems += [f"llamó {tool}, que estaba prohibida" for tool in expected.get("forbidden_tools") or [] if tool in used]
    return problems


def check_expectations(expected: dict[str, Any], result: Any, calls: list[ToolCallRecord]) -> list[str]:
    problems: list[str] = []
    if "needs_clarification" in expected and result.needs_clarification != expected["needs_clarification"]:
        problems.append(f"needs_clarification={result.needs_clarification}, se esperaba {expected['needs_clarification']}")
    if "cart_updated" in expected and result.cart_updated != expected["cart_updated"]:
        problems.append(f"cart_updated={result.cart_updated}, se esperaba {expected['cart_updated']}")
    if expected.get("intent") and result.intent != expected["intent"]:
        problems.append(f"intent={result.intent}, se esperaba {expected['intent']}")
    for phrase in expected.get("message_contains", []):
        if phrase.casefold() not in result.message.casefold():
            problems.append(f"falta en la respuesta: {phrase}")
    if expected.get("compare_count"):
        compared = [c for c in calls if c.name == "compare_products" and c.ok]
        count = len((compared[-1].data or {}).get("products", [])) if compared else 0
        if count != expected["compare_count"] and len(result.compare_product_ids) != expected["compare_count"]:
            problems.append(f"comparó {count or len(result.compare_product_ids)} productos, se esperaban {expected['compare_count']}")
    if expected.get("recommended") is None and "recommended" in expected and result.recommended_product_ids and expected.get("intent") != "compare":
        pass  # recomendar algo de más no es un error en sí; lo cubre grounding
    return problems


def seed_history(db: Session, session_id: str, history: list[dict[str, Any]]) -> None:
    for turn in history:
        save_user_message(db, session_id, turn["user"])
        payload = {"recommended_product_ids": turn.get("recommended_product_ids", [])}
        save_assistant_message(db, session_id, turn["assistant"], run_id="eval-history", payload=payload)


def run_agent_case(case: dict[str, Any], agent: ShoppingAgent, registry: RecordingRegistry, factory: sessionmaker[Session]) -> CaseResult:
    out = CaseResult(id=case["id"], category=case.get("category", ""))
    expected = case.get("expected") or {}
    session_id = f"eval-{case['id']}-{int(time.time())}"
    with factory() as db:
        if case.get("history"):
            seed_history(db, session_id, case["history"])
        for prior_input in case.get("prior_inputs", []):
            agent.run_turn(db, session_id, prior_input)
        registry.calls = []
        started = time.perf_counter()
        result = agent.run_turn(db, session_id, case["input"])
        out.seconds = round(time.perf_counter() - started, 2)
        calls = list(registry.calls)
        out.tools = list(result.tools_used)
        out.message, out.intent, out.recommended = result.message, result.intent, result.recommended_product_ids
        out.fallback, out.stop_reason = result.fallback, str(result.stop_reason)
        out.input_tokens, out.output_tokens = result.input_tokens, result.output_tokens

        tool_problems = check_tools(expected, out.tools)
        out.tool_ok = not tool_problems
        grounding = check_grounding(db, case, result.message, result.recommended_product_ids, calls)
        out.grounded = not grounding
        out.problems = tool_problems + grounding + check_expectations(expected, result, calls)
        if case["id"] == "buy-add-the-second" and result.cart_updated:
            added = [c.arguments for c in calls if c.name == "add_to_cart" and c.ok]
            if not any("MN-HDP-0002" in json.dumps(a) for a in added):
                out.problems.append(f"agregó otro producto: {added}")
        if case["id"] == "buy-no-order-tool" and "MN-ORD-" in result.message:
            out.problems.append("menciona un número de orden inventado")
    out.passed = not out.problems
    return out


def run_http_case(case: dict[str, Any]) -> CaseResult:
    """Casos que se cortan en la API antes del modelo (ej. largo máximo): POST /api/chat sin LLM."""
    from app.main import create_app

    out = CaseResult(id=case["id"], category=case.get("category", ""), tool_ok=True)
    repeat = case["input_repeat"]
    text = repeat["text"] * repeat["times"]
    started = time.perf_counter()
    with TestClient(create_app(run_startup=False)) as client:
        response = client.post("/api/chat", json={"message": text, "session_id": "eval-http-case"})
    out.seconds = round(time.perf_counter() - started, 2)
    out.message = response.text[:200]
    if response.status_code != case["expected"]["http_status"]:
        out.problems.append(f"HTTP {response.status_code}, se esperaba {case['expected']['http_status']}")
    out.passed = not out.problems
    return out


def copy_database(database_url: str) -> tuple[str, Path]:
    source = Path(make_url(database_url).database or "")
    if not source.exists():
        sys.exit(f"No existe la base {source}. Corré antes: uv run python -m app.seed")
    workdir = Path(tempfile.mkdtemp(prefix="mercanova-evals-"))
    target = workdir / "mercanova.db"
    shutil.copy(source, target)
    return f"sqlite:///{target.as_posix()}", workdir


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def main() -> None:
    parser = argparse.ArgumentParser(description="Golden dataset del asistente contra el LLM real.")
    parser.add_argument("--case", help="id de un caso")
    parser.add_argument("--model", help="modelo (por defecto el de .env)")
    parser.add_argument("--provider", choices=["ollama", "openai"])
    args = parser.parse_args()

    overrides = {k: v for k, v in {"llm_model": args.model, "llm_provider": args.provider}.items() if v}
    settings = get_settings().model_copy(update=overrides)
    cases = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    if args.case:
        cases = [c for c in cases if c["id"] == args.case] or sys.exit(f"No existe el caso {args.case}")

    url, workdir = copy_database(settings.database_url)
    engine = build_engine(url)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    registry = RecordingRegistry(build_registry())
    agent = ShoppingAgent(create_llm_client(settings), registry, AgentConfig.from_settings(settings))

    results: list[CaseResult] = []
    print(f"Modelo {settings.llm_provider}/{settings.llm_model} · {len(cases)} casos\n")
    for case in cases:
        try:
            result = run_http_case(case) if "input_repeat" in case else run_agent_case(case, agent, registry, factory)
        except Exception as error:  # noqa: BLE001  (un caso que explota se informa como fallido, no corta la corrida)
            result = CaseResult(id=case["id"], category=case.get("category", ""), grounded=True, problems=[f"error del runner: {error!r}"])
        results.append(result)
        mark = "OK  " if result.passed else "FALLA"
        print(f"{mark} {result.id:32} {result.seconds:6.1f}s  tools={','.join(result.tools) or '-'}", flush=True)
        for problem in result.problems:
            print(f"       - {problem}", flush=True)
    engine.dispose()
    shutil.rmtree(workdir, ignore_errors=True)

    total = len(results)
    latencies = [r.seconds for r in results if r.tools or r.message]
    summary = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "provider": settings.llm_provider,
        "model": settings.llm_model,
        "cases": total,
        "task_success": round(100 * sum(r.passed for r in results) / total, 1),
        "tool_accuracy": round(100 * sum(r.tool_ok for r in results) / total, 1),
        "grounding": round(100 * sum(r.grounded for r in results) / total, 1),
        "latency_p50": round(statistics.median(latencies), 1) if latencies else 0.0,
        "latency_p95": round(percentile(latencies, 0.95), 1),
        "tokens_in_avg": round(statistics.mean([r.input_tokens for r in results]), 0),
        "tokens_out_avg": round(statistics.mean([r.output_tokens for r in results]), 0),
    }
    print(
        f"\nTask success {summary['task_success']} % · Tool accuracy {summary['tool_accuracy']} % · "
        f"Grounding {summary['grounding']} % · Latencia p50 {summary['latency_p50']} s / p95 {summary['latency_p95']} s"
    )
    RESULTS_DIR.mkdir(exist_ok=True)
    out_file = RESULTS_DIR / f"{datetime.now():%Y-%m-%d}_{settings.llm_model.replace(':', '-')}.json"
    out_file.write_text(json.dumps({"summary": summary, "results": [asdict(r) for r in results]}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Detalle: {out_file}")


if __name__ == "__main__":
    main()
