---
name: add-agent-tool
description: Procedimiento para agregar o modificar una tool del asistente de compras de MercaNova (schema, service, registro, permisos, test y documentación). Usala siempre que el asistente necesite una capacidad nueva.
---

# Agregar una tool al asistente

Antes de empezar, preguntate: ¿hace falta una tool nueva o alcanza con ampliar una existente?
Cada tool extra hace más difícil que un modelo de 7B elija bien. Preferí pocas tools claras.

## Pasos

1. **Service primero.** La lógica va en `backend/app/services/<modulo>.py`, es determinística y no sabe que
   existe un LLM. Si toca stock u órdenes, usa transacción. Escribí su test en `tests/test_<modulo>.py`.
2. **Schema de argumentos.** En `backend/app/assistant/tools.py`, un modelo Pydantic con
   `ConfigDict(extra="forbid", str_strip_whitespace=True)`, tipos estrictos y límites
   (`Field(ge=1, le=...)`, `min_length=1`). Nombres de campos en inglés.
3. **Definición de la tool.** Nombre explícito en snake_case (`get_price_and_stock`), descripción que diga
   **cuándo usarla y cuándo no**, y qué devuelve. El JSON schema se genera desde el modelo Pydantic.
4. **Registro y permisos.** Agregala al registro de tools con su rol permitido (`customer`). El asistente
   solo tiene tools de cliente: **nunca** crear órdenes, cambiar precios ni stock directo.
5. **Ejecución segura.** El handler valida argumentos con el schema, llama al service y devuelve un dict
   serializable con datos reales. Los errores (`CartError`, producto inexistente…) se devuelven como
   `{"error": "..."}` para que el modelo los explique; nunca se propagan como excepción al loop.
6. **Datos como dato.** Si la tool devuelve texto del catálogo, va en campos estructurados, no concatenado
   a instrucciones.
7. **Logs.** El loop ya registra nombre, argumentos, duración y resultado con el `run_id`; verificá que la
   tool no devuelva datos personales.
8. **Tests.** En `tests/test_assistant_tools.py`: argumentos válidos, inválidos (error como tool result),
   permiso denegado, y un test del agente con `FakeLLMClient` que la invoque.
9. **Prompt y evals.** Si cambia cómo debe razonar el modelo, ajustá `prompts.py` (breve) y sumá o ajustá un
   caso en `tests/evals/golden.yaml` con la tool esperada.
10. **Docs.** Agregala a la tabla de tools de `docs/ARQUITECTURA.md` y, si es una decisión, a
    `docs/DECISIONES.md`.
