---
name: testing
description: Cómo escribir y correr los tests de MercaNova (pytest en backend, Vitest en frontend). Usala al agregar o cambiar cualquier service, tool del asistente, guardrail, endpoint o componente, y antes de cerrar una fase o abrir un PR.
---

# Testing en MercaNova

Regla: **todo cambio lleva su test**. Lo determinístico se testea siempre; lo que depende del LLM se testea
con un LLM falso (unit) y con el golden dataset (evals).

## Correr

```bash
cd backend && uv run pytest                 # todo el backend
cd backend && uv run pytest tests/test_cart.py -k stock   # un archivo / un filtro
cd frontend && npm test                     # Vitest
```

Los tests del backend **no** necesitan Ollama ni Docker. Si un test necesita red o un modelo real, está mal ubicado:
va a `tests/evals/`, que se corre aparte (`uv run python -m tests.evals.run`).

## Estructura

- `backend/tests/conftest.py`: fixtures compartidas.
- Un archivo por módulo: `test_<modulo>.py`. Nombres de tests en español describiendo el comportamiento:
  `test_add_to_cart_rechaza_cantidad_mayor_al_stock`.
- Patrón Arrange / Act / Assert, con una línea en blanco entre bloques.

## Fixtures

- **Base de datos:** SQLite en memoria (`sqlite://` con `StaticPool`) creando las tablas con
  `Base.metadata.create_all`. Cada test arranca con una base limpia. Nunca usar `var/mercanova.db`.
- **Datos:** fábricas chicas (`make_product(db, product_id="MN-TST-0001", price=100, stock={"WH-1": 3})`)
  en vez de cargar el Excel entero. El seed real se prueba una sola vez en `test_seed.py`.
- **API:** `TestClient(create_app())` con `app.dependency_overrides` para inyectar la sesión de test.
- **LLM falso:** una clase `FakeLLMClient` que implementa `LLMClient` y devuelve una lista guionada de
  respuestas (tool calls y respuesta final). Así se prueba el loop del agente sin red.
- **Embeddings falsos:** vectores fijos por texto, para probar la búsqueda híbrida sin Ollama.

## Qué cubrir siempre

1. **Stock e inventario:** no se puede agregar ni comprar más que lo disponible; el descuento se reparte
   entre depósitos y deja `available = on_hand - reserved`.
2. **Checkout:** preview con token; confirmación que revalida precio y stock; token vencido; token reusado
   devuelve la misma orden (idempotencia); rollback completo si algo falla a mitad.
3. **Guardrails:** IDs de producto citados que no existen, precios en el texto que no coinciden con la base,
   prompt injection en el input o en datos del catálogo.
4. **Tools del agente:** tool inexistente, tool no permitida para el rol, argumentos inválidos → el error
   vuelve al modelo como tool result, no rompe el loop.
5. **Agente:** stop conditions (máximo de pasos, timeout, tope de tokens), retry con máximo 3 y fallback seguro.
6. **Casos límite (RF-17):** producto inexistente, inactivo, sin stock, cantidades ≤ 0.

## Checklist antes de dar algo por terminado

- [ ] `uv run pytest` y `npm test` en verde (pegá el resumen en el PR).
- [ ] El test falla si sacás la línea de código que protege (probalo una vez).
- [ ] No hay tests que dependan del orden de ejecución ni de la hora real (inyectá el reloj si hace falta).
