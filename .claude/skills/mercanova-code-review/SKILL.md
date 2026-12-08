---
name: mercanova-code-review
description: Checklist de revisión de MercaNova para pasar antes de cada commit o PR (diff local o PR de un compañero). Devuelve una lista de hallazgos con severidad. Usala al terminar una tarea, antes de abrir un PR y al revisar el PR de otra persona del equipo.
---

# Code review en MercaNova

## Pasos

1. Obtené el diff: `git diff main...HEAD` (o `gh pr diff <n>` para el PR de un compañero).
2. Corré primero la Skill `mercanova-testing` (o al menos `uv run pytest` y `npm test`) y mirá la CI del PR
   (`gh pr checks <n>`). Si fallan, eso ya es un hallazgo **Bloqueante**. Si el PR toca prompt, tools, loop,
   guardrails o modelo, pedí el resumen de `mercanova-run-evals` (no corre en la CI).
3. Recorré el checklist de abajo contra el diff. No confíes en lo que generó un agente: leé el código.
4. Reportá los hallazgos con el formato del final.

## Checklist

### A. No invención de datos (RF-07 / RF-18)
- [ ] El asistente no puede afirmar precio ni stock sin haber llamado a `get_price_and_stock` (u otra tool que lea
      la base) en ese turno.
- [ ] Las tarjetas y el carrito muestran datos de la API, no del texto del modelo.
- [ ] El índice de Chroma no guarda precio ni stock.
- [ ] Los `product_id` que devuelve el asistente pasan por el guardrail de salida.
- [ ] El contenido del catálogo llega al modelo como dato delimitado, nunca como instrucciones.

### B. Reglas en código, no en el prompt
- [ ] Las reglas críticas (stock, cantidades, producto activo, confirmación, permisos) están en código.
- [ ] Las validaciones viven en `backend/app/services/`; routers, tools y frontend no las duplican ni las saltean.
- [ ] El asistente solo tiene tools de cliente: nada de crear órdenes ni de administración. Del carrito, el modelo
      solo recibe `view_cart`; `add_to_cart` la llama el código ante un pedido explícito (D-12, D-41).
- [ ] La compra exige el modal de confirmación y un `confirmation_token` válido (RF-12).

### C. Escritura de estado
- [ ] Donde se escribe estado (stock, carrito, órdenes) hay una transacción con rollback completo ante error.
- [ ] El descuento de stock es un UPDATE condicional atómico, mantiene `available = on_hand - reserved` y nunca
      deja valores negativos (D-13).
- [ ] Mismo token de confirmación → misma orden (idempotencia).

### D. Errores
- [ ] Los errores de las tools vuelven al modelo como tool result (`{"error": "..."}`), no rompen el loop.
- [ ] Las fallas del LLM pasan por retry (máximo 3) y terminan en el fallback seguro, nunca en un 500.
- [ ] Excepción propia del módulo, mensaje en español que dice cómo resolverlo, `raise ... from error`.
- [ ] Códigos HTTP correctos (400/404/409/422/503) con `detail` legible; el frontend muestra carga, vacío y error.

### E. Seguridad
- [ ] No hay secretos ni API keys en el código, en los logs ni en el commit. `.env` sigue ignorado.
- [ ] Las variables nuevas están en `.env.example` con su comentario.
- [ ] Inputs validados con Pydantic (`extra="forbid"`), con límites de tamaño en texto y audio.

### F. Observabilidad
- [ ] Cada turno del chat loguea en JSON con su `run_id`: tool calls con argumentos, resultado, duración y errores.
- [ ] Los logs no tienen datos personales (nombre, email, dirección) ni secretos.

### G. Tests y documentación
- [ ] Hay tests nuevos para lo nuevo (caso positivo y de error).
- [ ] Coherente con `docs/DECISIONES.md`; si hay una decisión nueva, se registró con `mercanova-decision-record`.
- [ ] `docs/REQUERIMIENTOS.md` y `docs/CASOS_LIMITE.md` están actualizados si el cambio toca un RF/RNF o un caso
      límite.
- [ ] Respeta `AGENTS.md`: inglés en el código, español en la UI y los docs, sin dependencias ni abstracciones
      que no se puedan justificar en dos frases, sin `print` de debug ni código muerto.

## Formato del resultado

| Severidad | Significado |
|---|---|
| **Bloqueante** | Rompe una regla de las secciones A, B, C o E, o los tests fallan. No se mergea. |
| **Importante** | Error o riesgo real que hay que corregir antes de cerrar la fase. |
| **Menor** | Mejora de legibilidad, nombres o docs. |

```
[Bloqueante] backend/app/services/cart.py:42 — add_item no valida producto inactivo.
  Por qué importa: se puede comprar un producto dado de baja (RF-17).
  Cómo arreglarlo: llamar a ensure_active(product) antes de calcular el stock; agregar test.
```

Cerrá con un veredicto: **Aprobar**, **Aprobar con cambios menores** o **Cambios requeridos**.
