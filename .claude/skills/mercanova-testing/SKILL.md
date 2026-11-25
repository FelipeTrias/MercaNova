---
name: mercanova-testing
description: Cómo escribir y correr los tests de MercaNova (pytest en backend/, Vitest en frontend/). Usala cada vez que agregues o cambies un service, una tool del asistente, un guardrail, un endpoint o un componente, y antes de cada commit o PR.
---

# Tests en MercaNova

Regla de `AGENTS.md`: **todo cambio lleva su test**. Lo determinístico se testea siempre con unit tests.
Lo que depende del LLM se testea con `FakeLLM` (unit) y con el golden dataset (Skill `mercanova-run-evals`).

## Pasos

1. **Identificá qué cambió** y dónde va el test:

   | Cambió… | Archivo de test |
   |---|---|
   | un service (`backend/app/services/<x>.py`) | `backend/tests/test_<x>.py` |
   | una tool del asistente (`backend/app/assistant/tools/<recorrido>_tools.py`) | `backend/tests/test_<recorrido>_tools.py` |
   | el loop o los guardrails (`agent.py`, `guardrails.py`) | `backend/tests/test_agent.py`, `backend/tests/test_guardrails.py` |
   | un endpoint (`backend/app/api/<x>.py`) | `backend/tests/test_api_<x>.py` |
   | el seed o el loader | `backend/tests/test_seed.py` |
   | un componente o página de React | `frontend/src/**/<Componente>.test.tsx` |

2. **Escribí un caso positivo y al menos un caso de error.** Nombre del test en español, describiendo el
   comportamiento: `test_add_to_cart_rechaza_cantidad_mayor_al_stock`. Estructura Arrange / Act / Assert.

3. **Usá las fixtures del proyecto** (ya existen, no las dupliques):
   - `db_session` (`backend/tests/conftest.py`): SQLite en memoria con foreign keys y CHECKs activos, limpia en cada
     test. **Nunca** `var/mercanova.db`.
   - `client` / `app` (`conftest.py`): `TestClient` sobre `create_app(run_startup=False)` con `get_db` apuntando a la
     base en memoria. Para un router nuevo, registralo en `create_app` y usá `client`.
   - Datos: `make_product(db_session, "MN-TST-0001", price=100, stock={"WH-1": 3}, active=True)` de
     `backend/tests/factories.py` (crea marca, depósito, precio e inventario coherentes). No cargues el Excel entero:
     el Excel real se prueba solo en `test_seed.py` y `test_loader.py` (`DATASET_PATH` en `conftest.py`).
   - LLM: `FakeLLM` de `backend/tests/fakes.py`. Guion con `FakeLLM.tool_call(name, args)`, `FakeLLM.final(json)` o
     un `LLMError(...)` para probar retry y fallback; `llm.calls` registra lo que recibió el modelo.
     **Nunca Ollama ni OpenAI en unit tests**: si un test necesita red, va a `tests/evals/`.
   - Tools sin el loop: `build_registry([...]).execute(name, args, ToolContext(db=db_session, session_id=..., run_id=...))`
     (ver `test_tool_registry.py`).
   - Embeddings: vectores fijos por texto, para probar la búsqueda sin Ollama.

4. **Cubrí siempre, si tu cambio toca esa zona:**
   - **Stock insuficiente**: agregar o comprar más que lo disponible → error claro, el stock no cambia.
   - **Precio cambiado** entre el preview del checkout y la confirmación → se rechaza y se devuelve el resumen nuevo.
   - **Token de confirmación repetido** (doble clic) → devuelve la misma orden, no crea otra ni descuenta dos veces.
   - **Rollback**: si algo falla a mitad de la compra, ni stock ni orden ni carrito quedan modificados.
   - **Guardrails**: ID de producto inexistente en la respuesta, precio en el texto que no coincide con la base,
     prompt injection en el input o dentro de un texto del catálogo.
   - **Tools**: tool inexistente, tool no permitida para el rol, argumentos inválidos → el error vuelve al modelo
     como tool result y el loop sigue.
   - **Agente**: máximo de pasos, timeout, tope de tokens, retry (máximo 3) y fallback seguro.

5. **Corré los tests:**

   ```bash
   cd backend && uv run pytest                         # todo el backend
   cd backend && uv run pytest tests/test_cart.py -k stock
   cd frontend && npm test
   ```

6. **Actualizá la trazabilidad:** si el test cubre un requerimiento o un caso límite, anotalo en la columna
   "Test" de `docs/REQUERIMIENTOS.md` y de `docs/CASOS_LIMITE.md`.

## Terminado cuando

- [ ] `uv run pytest` y `npm test` pasan completos. **Si algo falla, no está terminado**: no se commitea ni se
      dice que funciona.
- [ ] En el PR, la CI (`.github/workflows/ci.yml`) está en verde. La CI corre sin Ollama (`OLLAMA_BASE_URL`
      apunta a un puerto cerrado): si un unit test necesita el LLM real, está mal escrito.
- [ ] Hay al menos un caso positivo y uno de error para lo nuevo.
- [ ] Probaste una vez que el test falla si sacás la línea que protege.
- [ ] Ningún test depende del orden de ejecución, de la red ni de la hora real (inyectá el reloj si hace falta).
