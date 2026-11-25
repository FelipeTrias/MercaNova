---
name: code-review
description: Checklist para revisar un cambio de MercaNova antes de mergear (diff local o PR). Usala cuando te pidan revisar código, antes de abrir un PR o al terminar una fase.
---

# Code review en MercaNova

Revisá el diff (`git diff main...HEAD`) contra esta lista. Reportá cada hallazgo con archivo:línea,
qué está mal, por qué importa y cómo arreglarlo. Separá **bloqueantes** de **sugerencias**.

## 1. No invención de datos (bloqueante)
- [ ] Precio, stock y datos de producto que ve el usuario salen de la base (tool o API), no del texto del LLM.
- [ ] El índice de Chroma no guarda precio ni stock.
- [ ] Los IDs que devuelve el asistente se validan contra la base antes de mostrarse.
- [ ] El contenido del catálogo se pasa al modelo como dato delimitado, nunca como instrucciones.

## 2. Reglas en código, no en el prompt (bloqueante)
- [ ] Validaciones de stock, cantidades y estado del producto viven en `services/`.
- [ ] Ningún router ni componente de React duplica o saltea esas validaciones.
- [ ] El asistente no tiene tools para crear órdenes ni tools de administración.
- [ ] La compra exige confirmación explícita en la UI y un `confirmation_token` válido.

## 3. Transacciones y consistencia (bloqueante)
- [ ] Lo que toca stock u órdenes corre en una sola transacción; ante error, rollback completo.
- [ ] El descuento de stock es atómico (UPDATE condicional) y no puede dejar valores negativos.
- [ ] La confirmación es idempotente: mismo token → misma orden.

## 4. Manejo de errores
- [ ] Excepción propia del módulo, mensaje en español que dice cómo resolverlo, `raise ... from error`.
- [ ] Los endpoints devuelven códigos HTTP correctos (400/404/409/422/503) y un `detail` legible.
- [ ] En el agente, los errores de tools vuelven al modelo como tool result; las fallas del LLM terminan en el
      fallback seguro, no en un 500.
- [ ] El frontend muestra estados de carga, vacío y error.

## 5. Seguridad básica (bloqueante)
- [ ] No hay secretos ni API keys en el código, en logs ni en commits. `.env` sigue ignorado.
- [ ] Las variables nuevas están en `.env.example` con comentario.
- [ ] Los logs no tienen datos personales (nombre, email, dirección).
- [ ] Inputs validados con Pydantic (`extra="forbid"`), límites de tamaño en texto y audio.

## 6. Tests
- [ ] Hay tests nuevos para el comportamiento nuevo (ver Skill `testing`).
- [ ] Cubren el camino feliz y al menos un caso límite.
- [ ] `uv run pytest` y `npm test` pasan.

## 7. Coherencia y simplicidad
- [ ] Respeta la estructura y convenciones de `AGENTS.md` (inglés en código, español en UI y docs).
- [ ] Coincide con `docs/DECISIONES.md`; si introduce una decisión nueva, la agrega ahí.
- [ ] No agrega dependencias ni abstracciones que no se puedan justificar en dos frases.
- [ ] No quedó código muerto, `print` de debug ni TODOs sin dueño.

## Resultado
Cerrá con un veredicto: **Aprobar**, **Aprobar con sugerencias** o **Cambios requeridos**, más la lista de
bloqueantes pendientes.
