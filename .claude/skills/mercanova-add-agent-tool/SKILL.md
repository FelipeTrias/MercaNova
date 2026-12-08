---
name: mercanova-add-agent-tool
description: Receta para agregar o modificar una tool del asistente de compras de MercaNova (service, schema Pydantic, permisos por rol, registro en el loop, test con FakeLLM, caso en el golden dataset y documentación). Usala siempre que el asistente necesite una capacidad nueva o cambie una existente.
---

# Agregar una tool al asistente

Antes de empezar: ¿hace falta una tool nueva o alcanza con ampliar una existente? Cada tool extra hace más difícil
que un modelo de 7B elija bien. Tools vigentes (ver D-11, D-12 y D-41 en `docs/DECISIONES.md`):
`search_products`, `get_product_details`, `get_price_and_stock`, `compare_products`, `add_to_cart`, `view_cart`
(`add_to_cart` la llama el código, no el modelo, D-41; `get_related_products` quedó fuera del alcance, D-29). **No existe ni va a existir una tool para crear órdenes.**

## Pasos

1. **Service primero.** La lógica va en `backend/app/services/<modulo>.py`: determinística, sin saber que existe
   un LLM. Si escribe estado, usa transacción. **La tool llama al service, nunca a la base directo.**
2. **Nombre explícito** en snake_case que diga qué hace: `get_price_and_stock`, `compare_products`.
   Nunca nombres genéricos como `get_data`, `query` o `do_action`.
3. **Descripción para el modelo**: cuándo usarla, cuándo **no** usarla y qué devuelve. Ejemplo:
   "Usala antes de mencionar el precio o la disponibilidad de un producto. No la uses para buscar productos."
4. **Parámetros tipados con Pydantic** en el módulo de tu recorrido (`backend/app/assistant/tools/catalog_tools.py`, `compare_tools.py` o `commerce_tools.py`):
   `ConfigDict(extra="forbid", str_strip_whitespace=True)`, IDs con `Field(min_length=1)`, límites
   (`Field(ge=1, le=10)`), opcionales `X | None = None`. El JSON schema que ve el modelo se genera desde este modelo.
5. **Validación y permisos en el backend.** Registrá la tool con su rol permitido (`customer`). Antes de ejecutar,
   el loop verifica que la tool exista, que el rol la tenga permitida y que los argumentos validen. Nada de esto
   depende del prompt.
6. **Errores como tool result.** El service lanza su `DomainError` (`CartError`, `CatalogError`…) con un mensaje en
   español; el handler no lo atrapa: `ToolRegistry.execute` lo convierte en `{"error": ..., "code": ...}` para que el
   modelo lo explique (D-19). Cualquier otra excepción vuelve como `TOOL_INTERNAL_ERROR`, sin detalles internos.
7. **Datos como dato.** Los textos del catálogo van en campos estructurados del resultado, nunca concatenados a
   instrucciones. Precio y stock siempre leídos de SQLite en ese momento.
7b. **Contexto mínimo (D-22): declará `model_fields`** con los campos del resultado que le sirven al modelo (se
   aplican a las claves de los dicts en cualquier nivel, también dentro de listas). Ejemplos:
   - `search_products`: `{"products", "product_id", "name", "brand", "current_price", "available", "recommended_for", "not_recommended_for"}`
     y devolver como máximo 4 o 5 productos.
   - `get_product_details` y `compare_products`: suman las specs (`"specs", "group", "name", "value", "unit"`).
   - `get_price_and_stock`: `{"product_id", "name", "current_price", "list_price", "available", "stock_status", "stock_verified"}`.
   El loop aplica además una red de seguridad igual para todas (listas a 5, textos a 300 caracteres, 3000 caracteres
   por resultado), pero no reemplaza tu declaración: cada campo extra son tokens que el modelo lee en cada paso y en
   CPU eso son segundos.
7c. **`read_only=True` si la tool no modifica estado.** Solo esas se reintentan ante errores transitorios
   (`TOOL_INTERNAL_ERROR`, `SERVICE_UNAVAILABLE`), hasta 3 veces. Las que escriben (`add_to_cart`) quedan en `False` y
   nunca se reintentan, para no duplicar el efecto; si una tool que escribe termina bien, el turno marca `cart_updated`.
7d. **Fallback parcial** si la tool junta datos de dos fuentes: devolvé lo que sí obtuviste y marcá lo que no. Ejemplo
   acordado para `get_price_and_stock`: si el precio está pero el stock no se pudo leer, devolver el precio con
   `"stock_verified": false`; el prompt le pide al modelo decir "no pude verificar el stock, el precio es X".
8. **Registro.** Definí un `ToolSpec(name=..., description=..., args_model=..., handler=..., model_fields=..., read_only=...)` (contrato en `backend/app/assistant/tools/base.py`), agregalo a la lista `TOOLS` de tu módulo y sumá ese módulo en `build_registry()` (`tools/__init__.py`). `ToolRegistry.register` rechaza nombres genéricos, descripciones cortas y argumentos sin `extra="forbid"`. Verificá que
   el log del `run_id` muestre la llamada con argumentos, resultado y duración, sin datos personales.
9. **Unit test** en `backend/tests/test_<recorrido>_tools.py` ejecutando la tool con `build_registry([SPEC]).execute(...)` (sin loop, como en `test_tool_registry.py`) y, cuando exista el loop, con `FakeLLM` en `backend/tests/test_agent.py`:
   argumentos válidos, argumentos inválidos (error como tool result), permiso denegado, y un turno guionado donde
   el `FakeLLM` la invoca y la respuesta final usa su resultado. Ver Skill `mercanova-testing`.
10. **Caso en el golden dataset**: agregá en `backend/tests/evals/golden.yaml` un caso donde la tool sea la
    esperada (`expected.tools` incluye su nombre). Ver Skill `mercanova-run-evals`.
11. **Documentación**: una línea en la tabla de tools de `docs/ARQUITECTURA.md` (nombre, para qué, service que
    llama). Si la tool implica una decisión (por ejemplo, unir o separar tools), registrala con
    `mercanova-decision-record`.

## Terminado cuando

- [ ] La tool llama a un service con tests propios.
- [ ] Declara `model_fields` (solo lo que el modelo necesita) y `read_only` correcto.
- [ ] Argumentos inválidos y permiso denegado devuelven un error como tool result (con test).
- [ ] Hay un test del agente con `FakeLLM` y un caso en `golden.yaml`.
- [ ] Está en la tabla de tools de `docs/ARQUITECTURA.md`.
- [ ] `uv run pytest` pasa.
