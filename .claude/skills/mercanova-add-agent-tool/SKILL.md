---
name: mercanova-add-agent-tool
description: Receta para agregar o modificar una tool del asistente de compras de MercaNova (service, schema Pydantic, permisos por rol, registro en el loop, test con FakeLLM, caso en el golden dataset y documentación). Usala siempre que el asistente necesite una capacidad nueva o cambie una existente.
---

# Agregar una tool al asistente

Antes de empezar: ¿hace falta una tool nueva o alcanza con ampliar una existente? Cada tool extra hace más difícil
que un modelo de 7B elija bien. Tools vigentes (ver D-11 y D-12 en `docs/DECISIONES.md`):
`search_products`, `get_product_details`, `get_price_and_stock`, `compare_products`, `get_related_products`,
`add_to_cart`, `view_cart`. **No existe ni va a existir una tool para crear órdenes.**

## Pasos

1. **Service primero.** La lógica va en `backend/app/services/<modulo>.py`: determinística, sin saber que existe
   un LLM. Si escribe estado, usa transacción. **La tool llama al service, nunca a la base directo.**
2. **Nombre explícito** en snake_case que diga qué hace: `get_price_and_stock`, `compare_products`.
   Nunca nombres genéricos como `get_data`, `query` o `do_action`.
3. **Descripción para el modelo**: cuándo usarla, cuándo **no** usarla y qué devuelve. Ejemplo:
   "Usala antes de mencionar el precio o la disponibilidad de un producto. No la uses para buscar productos."
4. **Parámetros tipados con Pydantic** en `backend/app/assistant/tools.py`:
   `ConfigDict(extra="forbid", str_strip_whitespace=True)`, IDs con `Field(min_length=1)`, límites
   (`Field(ge=1, le=10)`), opcionales `X | None = None`. El JSON schema que ve el modelo se genera desde este modelo.
5. **Validación y permisos en el backend.** Registrá la tool con su rol permitido (`customer`). Antes de ejecutar,
   el loop verifica que la tool exista, que el rol la tenga permitida y que los argumentos validen. Nada de esto
   depende del prompt.
6. **Errores como tool result.** El handler captura las excepciones del service (`CartError`, `CatalogError`…) y
   devuelve `{"error": "<mensaje en español>"}` para que el modelo lo explique. Nunca propaga la excepción al loop.
7. **Datos como dato.** Los textos del catálogo van en campos estructurados del resultado, nunca concatenados a
   instrucciones. Precio y stock siempre leídos de SQLite en ese momento.
8. **Registro en el loop.** Agregala al registro de tools que usa `backend/app/assistant/agent.py`. Verificá que
   el log del `run_id` muestre la llamada con argumentos, resultado y duración, sin datos personales.
9. **Unit test con `FakeLLM`** en `backend/tests/test_assistant_tools.py` y `backend/tests/test_agent.py`:
   argumentos válidos, argumentos inválidos (error como tool result), permiso denegado, y un turno guionado donde
   el `FakeLLM` la invoca y la respuesta final usa su resultado. Ver Skill `mercanova-testing`.
10. **Caso en el golden dataset**: agregá en `backend/tests/evals/golden.yaml` un caso donde la tool sea la
    esperada (`expected.tools` incluye su nombre). Ver Skill `mercanova-run-evals`.
11. **Documentación**: una línea en la tabla de tools de `docs/ARQUITECTURA.md` (nombre, para qué, service que
    llama). Si la tool implica una decisión (por ejemplo, unir o separar tools), registrala con
    `mercanova-decision-record`.

## Terminado cuando

- [ ] La tool llama a un service con tests propios.
- [ ] Argumentos inválidos y permiso denegado devuelven un error como tool result (con test).
- [ ] Hay un test del agente con `FakeLLM` y un caso en `golden.yaml`.
- [ ] Está en la tabla de tools de `docs/ARQUITECTURA.md`.
- [ ] `uv run pytest` pasa.
