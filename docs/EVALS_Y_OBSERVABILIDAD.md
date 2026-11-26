# Evals y observabilidad

> Se completa en la fase 4.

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
turno. Con eso se fijó `AGENT_TIMEOUT_SECONDS=120` y `OLLAMA_KEEP_ALIVE=30m` (**D-21**).

## Golden dataset (planificado, PR F)

Ya hay un caso sembrado en `backend/tests/evals/golden.yaml`: **`no-tools-hallucination`**, a partir de un bug real del
PR B (el modelo respondió "LISTO" sin buscar e inventó productos; ver D-23). Cada bug del asistente suma un caso.

`backend/tests/evals/golden.yaml`: 10 a 15 casos (ambiguos, negaciones, fuera de tema, sin stock, comparación,
presupuesto, prompt injection), cada uno con su expectativa explícita: tools esperadas, IDs válidos y si
corresponde pedir aclaración.

## Métricas (planificado)

| Métrica | Qué mide |
|---|---|
| Task success | El turno cumple la expectativa del caso. |
| Tool accuracy | El agente llamó las tools esperadas. |
| Grounding | Todo ID y precio citado existe y coincide con la base. |
| Costo / latencia | Tokens y segundos por turno. |

## Observabilidad (planificado)

Logs JSON con un `run_id` por turno del chat: cada tool call con argumentos, resultado, duración y errores,
sin secretos ni datos personales. Comparación de MLflow y Langfuse y justificación de la herramienta elegida.

## Resultados

Una fila por corrida relevante del golden dataset (Skill `mercanova-run-evals`).

| Fecha | Modelo | Proveedor | Commit | Task success | Tool accuracy | Grounding | Latencia p50/p95 | Observaciones |
|---|---|---|---|---|---|---|---|---|
| _(sin corridas todavía: se completa en la Fase 4)_ | | | | | | | | |
