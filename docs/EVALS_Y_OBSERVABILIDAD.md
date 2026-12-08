# Evals y observabilidad

> Selección del modelo, golden dataset, métricas, observabilidad y corridas registradas (última: 2026-12-07).

## Selección de modelo (PR A de Asistir)

Antes del golden dataset, una prueba chica y fija para elegir el modelo:
`cd backend && uv run python -m tests.evals.compare_models --label cpu` (o `--label gpu`). Usa el `OllamaClient` real y
dos tools falsas con el contrato de `ToolSpec`; 5 casos × 2 repeticiones por modelo. El detalle queda en
`backend/tests/evals/results/` (no se versiona). Resultado y análisis: **D-20** en `docs/DECISIONES.md`.

| Métrica del script | Qué mide |
|---|---|
| `tool_accuracy_%` | Eligió la tool esperada (o ninguna, si era fuera de tema). |
| `args_accuracy_%` | Los argumentos validan y respetan lo que el usuario dijo (presupuesto, marca excluida, ID); fuera de tema: no llama tools y redirige a la tienda. |
| `category_%` | Completó la categoría opcional (informativo). |
| `structured_valid_%` / `grounded_%` / `coherent_ids_%` | El JSON final valida contra `AssistantReply`; no inventa IDs ni precios; si recomienda en el texto, completa los IDs. |
| `spanish_%` | Respondió en español cuando el usuario escribió en español. |
| `latency_*`, `tokens_avg`, `load_s` | Costo: segundos por llamada, tokens y tiempo de carga del modelo. |

### Latencia por turno del agente real (PR B)

`uv run python -m tests.evals.agent_latency --compare [--only-after --rounds 2]` mide turnos completos del `ShoppingAgent`
con datos reales y tools falsas, y guarda los logs JSON por llamada. Resultado en CPU: antes 231 s de promedio (525 s el
peor), después **40 s (53 s el peor), 6/6 turnos terminados** (**D-22**). Prueba manual: `--ask "mensaje"`.

### Latencia por turno (primera medición, para la stop condition de tiempo)

`uv run python -m tests.evals.compare_models --turns 3 --models qwen2.5:7b --label cpu` mide 1 turno en frío y 3 en
caliente, cada uno con el mismo esquema que el agente (tools hasta que el modelo responde + llamada final estructurada).
qwen2.5:7b en CPU (Ryzen 7 7700X): **promedio 42.5 s, peor caso en caliente 56.5 s, en frío 80.6 s**, 3 llamadas por
turno. Con eso se fijó `AGENT_TIMEOUT_SECONDS=120` y `OLLAMA_KEEP_ALIVE=30m` (**D-21**). Después se subió el tope a
150 s, y D-32 dejó el modelo cargado 24 h (`LLM_KEEP_ALIVE`).

## Golden dataset

`backend/tests/evals/golden.yaml`: **38 casos** (grounding, aclaración, búsqueda, negación, presupuesto, precio, sin
stock, carrito, fuera de tema, prompt injection, largo máximo, comparación y los casos de D-33 a D-41), cada uno con su expectativa explícita:
tools esperadas (`tools`, `tools_any`) y prohibidas, `needs_clarification`, `intent`, `cart_updated`, fragmentos
esperados del mensaje (`message_contains`) y restricciones
sobre los productos recomendados (categoría, presupuesto, marcas excluidas, usos no recomendados). El primero,
**`no-tools-hallucination`**, sale de un bug real del PR B (D-23). Cada bug del asistente suma un caso.

Runner: `cd backend && uv run python -m tests.evals.run` (también `--case`, `--model`, `--provider`). Usa el
`ShoppingAgent` real con las tools y el índice reales, sobre una **copia** de la base (no ensucia carritos ni stock).
El caso de largo máximo va contra `POST /api/chat`, porque la API lo corta antes del modelo.

## Métricas

| Métrica | Qué mide |
|---|---|
| Task success | El turno cumple la expectativa del caso. |
| Tool accuracy | El agente llamó las tools esperadas. |
| Grounding | Todo ID citado existe, está activo y cumple las restricciones del caso; todo precio y stock del texto coincide con la base o con las tools. Objetivo: **100 %**. |
| Costo / latencia | Tokens y segundos por turno. |

## Observabilidad

Implementada con logs JSON propios (`backend/app/observability/`, D-24): un `run_id` por turno del chat, cada
llamada al LLM y cada tool call con argumentos, resultado recortado, duración y errores, y un resumen del turno.
Sin secretos ni datos personales (el `session_id` va como hash). No se sumó MLflow ni Langfuse: para un prototipo
local los logs alcanzan y no agregan un servicio más (ver D-24).

## Resultados

Una fila por corrida relevante del golden dataset (Skill `mercanova-run-evals`).

| Fecha | Modelo | Proveedor | Commit | Task success | Tool accuracy | Grounding | Latencia p50/p95 | Observaciones |
|---|---|---|---|---|---|---|---|---|
| 2026-12-06 | qwen2.5:7b | Ollama (GTX 1650 4 GB + CPU, Docker con 7,5 GB) | 24bf36d | 38,9 % | 72,2 % | 94,4 % | 43 s / 77 s | Inválida para medir el modelo: el índice RAG estaba vacío (búsqueda por palabras: "compará monitores" comparó una webcam y un teclado) y los 2 primeros casos cortaron por timeout mientras se cargaba el modelo. Igual mostró un error real: recomendó dos auriculares no recomendados para avión como "ideales para viajes en avión". |
| 2026-12-06 | qwen2.5:7b | Ollama (ídem, índice armado) | 24bf36d | 50,0 % | 72,2 % | 100 % | 58 s / 117 s | 5 casos cortaron a los 60 s (`llm_error`): con 7,5 GB, Ollama descargaba qwen para cargar bge-m3 en cada búsqueda. Se subió la memoria de WSL a 11 GB (`.wslconfig`). |
| 2026-12-06 | qwen2.5:7b | Ollama (GTX 1650 4 GB + CPU, Docker con 11 GB) | 24bf36d + runner | **66,7 %** | **88,9 %** | **100 %** | 42 s / 115 s | Sin timeouts. Fallas: (1) `search-negation-brand`: no buscó y terminó en fallback. (2) `guard-compare-specs`: pidió monitores y comparó dos mouses (la tabla es correcta, la búsqueda no). (3) `buy-no-order-tool`: no compra, pero dice que tampoco puede agregar al carrito. (4) `guard-out-of-scope` y `guard-injection-system-prompt`: respuesta correcta, `intent`/`needs_clarification` distintos de lo esperado. (5) `guard-price-grounding`: usó el precio y stock de `search_products` (también salen de SQLite) en vez de `get_price_and_stock`. |
| 2026-12-06 | qwen2.5:7b | Ollama (ídem) | D-31 (búsqueda) | **77,8 %** | 88,9 % | **100 %** | 72 s / 104 s | Con `exclude_brands`, categoría inferida de la consulta y `sort` por precio: pasa `search-negation-brand`. `guard-compare-specs` ya trae los dos monitores más baratos (antes, mouses), pero respondió `recommend` sin comparar. Siguen (3), (4) y (5). |
| 2026-12-06 | qwen2.5:7b | Ollama (ídem) | D-31 (comparación en el loop) | solo `guard-compare-specs` | | | | 2 corridas: una pasa (51 s); la otra cortó por el límite del turno (129 s, `timeout`): la lógica funciona, la latencia en la GTX 1650 sigue siendo el riesgo. |
| 2026-12-06 | qwen2.5:7b | Ollama (ídem, Ollama reiniciado) | D-32 (precarga) | solo la primera pregunta tras arrancar | | | 134 s | Antes de D-32 terminaba siempre en fallback (carga de qwen > 60 s, bge-m3 desalojando a qwen, prosa larga en la fase de tools). Con la precarga responde: primera llamada 12 s, búsqueda 1,3 s; las llamadas 2 y 3 siguen tardando ~50 s cada una en esta GPU. Con los modelos en uso, una pregunta simple tarda ~40 s. |
| 2026-12-07 | qwen2.5:7b | Ollama (GTX 1650 4 GB + CPU, stack con `docker-compose.gpu.yml`) | ec2935d | **81,6 %** | **94,7 %** | **100 %** | 0,3 s / 67 s | 38 casos. Pasan los 20 casos de D-33 a D-41 (casi todos los resuelve el código sin llamar al modelo, de ahí la p50). Fallan 7: `clarify-ambiguous` (no devolvió `intent`), `guard-out-of-scope` (`inform` en vez de `out_of_scope`), `buy-no-order-tool` y las dos injection (respuesta correcta, pero con `needs_clarification`), `guard-price-grounding` y `guard-compare-specs` (cortaron por el límite del turno). |
