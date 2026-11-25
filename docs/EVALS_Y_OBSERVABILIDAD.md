# Evals y observabilidad

> Se completa en la fase 4.

## Golden dataset (planificado)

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
