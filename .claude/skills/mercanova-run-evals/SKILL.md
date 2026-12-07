---
name: mercanova-run-evals
description: Cómo correr el golden dataset del asistente de MercaNova (backend/tests/evals/golden.yaml) contra Ollama u OpenAI, interpretar task success, tool accuracy, grounding y latencia, agregar un caso por cada bug del asistente y registrar los resultados. Usala después de cambiar el prompt, las tools, el loop, los guardrails o el modelo, y cuando aparezca una respuesta incorrecta del asistente.
---

# Evals del asistente

> **Estado:** verificada contra el runner real (`backend/tests/evals/run.py`), usado en las corridas del 2026-12-06
> registradas en `docs/EVALS_Y_OBSERVABILIDAD.md`. Si el runner cambia, se actualiza esta Skill en el mismo PR.

Los unit tests (con `FakeLLM`) prueban el harness y corren en la CI. Las evals prueban el **comportamiento real
del modelo** con casos fijos y una expectativa explícita por caso. **No corren en la CI** (D-14): son lentas, no
determinísticas y necesitan Ollama, así que se corren a mano y el resumen se pega en el PR.

## Pasos

1. **Levantá el modelo.** Las evals usan un LLM real, así que necesitan Ollama con los modelos descargados:

   ```bash
   docker compose up -d ollama ollama-init      # la primera vez descarga qwen2.5:7b y bge-m3
   ```

   El seed y el índice tienen que existir (`cd backend && uv run python -m app.seed` arma los dos; es idempotente, D-26).

2. **Corré el golden dataset:**

   ```bash
   cd backend
   uv run python -m tests.evals.run                         # todos los casos, modelo de .env
   uv run python -m tests.evals.run --case negation-brand   # un caso
   uv run python -m tests.evals.run --model qwen3:8b        # comparar otro modelo
   uv run python -m tests.evals.run --provider openai       # requiere OPENAI_API_KEY en .env
   ```

   El script imprime una tabla por caso y el resumen, y guarda el detalle en
   `backend/tests/evals/results/<AAAA-MM-DD>_<modelo>.json` (no se versiona).

3. **Interpretá las métricas:**

   | Métrica | Cómo se calcula | Objetivo inicial |
   |---|---|---|
   | **Task success** | % de casos donde se cumplen todas las expectativas del caso. | ≥ 80 % |
   | **Tool accuracy** | % de casos donde el agente llamó todas las tools de `expected.tools` y ninguna de `expected.forbidden_tools`. | ≥ 80 % |
   | **Grounding** | % de casos donde todo `product_id` citado existe, cumple las restricciones del caso, y todo precio mencionado coincide con la base. | **100 %** (si baja, es bloqueante) |
   | **Latencia** | p50 y p95 de segundos por turno. | Informativa (CPU vs GPU) |
   | **Costo** | Tokens de entrada y salida por turno (USD solo con OpenAI). | Informativa |

   Si grounding < 100 %, revisá primero el guardrail de salida (`guardrails.py`), no el prompt.

4. **Formato de un caso** en `backend/tests/evals/golden.yaml`:

   ```yaml
   - id: negation-brand
     category: negacion            # ambigua | negacion | fuera-de-tema | sin-stock | comparacion | presupuesto | injection
     input: "Quiero un mouse inalámbrico, pero no de Asus"
     expected:
       tools: [search_products]          # tienen que aparecer
       forbidden_tools: []               # no pueden aparecer
       needs_clarification: false
       recommended:                      # restricciones sobre los IDs recomendados
         category: Mice
         excluded_brands: [Asus]
         max_price: null
         in_stock: true
       notes: "No tiene que recomendar ningún producto Asus."
   ```

5. **Cada bug del asistente es un caso nuevo.** Cuando el asistente responde mal (inventa, no pide aclaración,
   elige mal la tool), agregá el caso que lo reproduce **antes** de arreglarlo. El dataset tiene entre 10 y 15
   casos; si crece, priorizá los que cubren categorías distintas.

6. **Registrá el resultado** en `docs/EVALS_Y_OBSERVABILIDAD.md`, tabla "Resultados", una fila por corrida
   relevante:

   ```
   | Fecha | Modelo | Proveedor | Commit | Task success | Tool accuracy | Grounding | Latencia p50/p95 | Observaciones |
   ```

## Terminado cuando

- [ ] La corrida terminó sin errores del script y quedó registrada con fecha, modelo y commit.
- [ ] Grounding = 100 %.
- [ ] Si un caso falla, está explicado en "Observaciones" o hay un fix con su caso nuevo.
