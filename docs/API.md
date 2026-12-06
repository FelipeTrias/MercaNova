# Contrato de la API

Contrato compartido entre los tres recorridos, fijado en la base común. Los schemas viven en código y este
documento los describe:

- Backend: `backend/app/schemas/` (`common.py`, `catalog.py`, `commerce.py`, `chat.py`)
- Frontend: `frontend/src/api/types.ts`
- Docs interactivas con el backend levantado: <http://localhost:8000/docs>

**Si cambiás un endpoint o un schema, actualizá los tres lugares en el mismo PR** y avisale al recorrido que lo
consume.

## Convenciones

- Prefijo `/api`. JSON con nombres en `snake_case`. Fechas en ISO 8601.
- **Dinero:** la API expone montos en USD como número con dos decimales (`468.62`); internamente se calculan en
  centavos enteros (D-16). El frontend nunca calcula totales: los muestra tal como vienen.
- **Sesión:** `session_id` es un UUID que genera el frontend (`frontend/src/session.ts`). Va como query param en
  `GET`/`DELETE` y en el body en `POST`/`PATCH`. No hay login.
- **IDs de producto:** formato del dataset `MN-XXX-0001` (validado con regex).
- **Errores:** todo error devuelve el mismo cuerpo (`ErrorResponse`):

  ```json
  { "detail": "Solo hay 2 unidades disponibles de Flux Vision 24.", "code": "INSUFFICIENT_STOCK", "data": { "available": 2 } }
  ```

  | HTTP | `code` | Cuándo |
  |---|---|---|
  | 400 | `DOMAIN_ERROR`, `EMPTY_CART`, `QUANTITY_LIMIT` | Regla de negocio violada que no es conflicto de estado |
  | 404 | `NOT_FOUND` | Producto, orden o token inexistente |
  | 409 | `CONFLICT`, `INSUFFICIENT_STOCK`, `PRODUCT_INACTIVE`, `PREVIEW_OUTDATED` | Choca con el estado actual |
  | 410 | `PREVIEW_EXPIRED` | El token de confirmación venció |
  | 413 | `AUDIO_TOO_LARGE` | Audio por encima del límite |
  | 415 | `UNSUPPORTED_AUDIO_FORMAT` | Archivo que no es un audio soportado o no se puede decodificar |
  | 422 | `VALIDATION_ERROR`, `AUDIO_UNINTELLIGIBLE`, `AUDIO_TOO_LONG` | Datos de entrada inválidos (Pydantic), audio sin voz o de más de 30 s |
  | 500 | `INTERNAL_ERROR` | Error inesperado (sin detalles internos) |
  | 503 | `SERVICE_UNAVAILABLE` | Ollama o Whisper no disponibles |

  En el backend, los errores de negocio se lanzan como subclases de `DomainError` (`app/errors.py`) y el handler
  de `app/api/errors.py` los convierte (D-19). Los códigos nuevos se agregan a esta tabla.

---

## Salud (base común)

### `GET /api/health` → `HealthResponse`
`{ "status": "ok", "app": "MercaNova", "version": "0.1.0", "llm_provider": "ollama" }`

---

## Catálogo — recorrido **Descubrir**

### `GET /api/products` → `Page[ProductSummary]`

Query params (`ProductFilters`):

| Param | Tipo | Default | Notas |
|---|---|---|---|
| `q` | string ≤ 200 | — | Texto libre sobre nombre, marca y descripciones (búsqueda simple, no semántica) |
| `category`, `subcategory`, `brand` | string | — | Nombre exacto, como en el dataset (`Headphones`, `Gaming`, `Flux`) |
| `min_price`, `max_price` | number | — | Sobre `current_price` |
| `in_stock` | bool | `false` | Solo productos con `available > 0` |
| `include_inactive` | bool | `false` | Por defecto los inactivos no se listan |
| `sort` | `relevance` \| `price_asc` \| `price_desc` \| `rating` | `relevance` | |
| `page`, `page_size` | int | `1`, `24` | `page_size` ≤ 100 |

`ProductSummary`: `product_id, sku, name, brand, category, subcategory, short_description, image_url, rating,
review_count, active, currency, current_price, list_price, discount_percent, available, stock_status`.

`stock_status` (`in_stock` \| `low_stock` \| `out_of_stock`) usa la regla del dataset: 0 / 1–2 / 3+
(`app/services/stock_rules.py`).

### `GET /api/products/{product_id}` → `ProductDetail`
Todo lo de `ProductSummary` más: `description, recommended_for[], not_recommended_for[], key_features[], tags[],
color, weight_kg, dimensions{width_cm,height_cm,depth_cm}, warranty_months, return_days, launch_date,
tax_included, price_updated_at, specs[] {group,name,value,value_number,unit}, stock_by_warehouse[]
{warehouse_id,warehouse_name,available,pickup_enabled}, related[] {product_id,name,relation_type,strength}`.

Los productos inactivos **sí** se devuelven (con `active: false`) para que la ficha muestre "No disponible para la
venta". Errores: 404 `NOT_FOUND`.

### `GET /api/categories` → `CategoryOut[]`
`{category_id, name, product_count, subcategories[{subcategory_id, name}]}` (`product_count` = productos activos).

### `GET /api/brands` → `BrandOut[]`
`{brand_id, name, country_of_origin, positioning}`

### `GET /api/warehouses` → `WarehouseOut[]`
`{warehouse_id, name, city, department, pickup_enabled, shipping_enabled}`. La usa el checkout para el retiro.

---

## Carrito — recorrido **Comprar**

El carrito no guarda precios: se leen de la base cada vez que se devuelve (`CartOut`).

| Método y ruta | Request | Respuesta | Errores |
|---|---|---|---|
| `GET /api/cart?session_id=` | — | `CartOut` (vacío si no existe) | — |
| `POST /api/cart/items` | `AddCartItemRequest {session_id, product_id, quantity=1}` — **suma** a lo que ya había | `CartOut` | 400 `QUANTITY_LIMIT` (la línea pasaría de 20), 404 `NOT_FOUND`, 409 `PRODUCT_INACTIVE`, 409 `INSUFFICIENT_STOCK` |
| `PATCH /api/cart/items/{product_id}` | `UpdateCartItemRequest {session_id, quantity}` — **fija** la cantidad | `CartOut` | 404 si no estaba en el carrito, 409 `PRODUCT_INACTIVE`, 409 `INSUFFICIENT_STOCK` |
| `DELETE /api/cart/items/{product_id}?session_id=` | — | `CartOut` | 404 si no estaba en el carrito |
| `DELETE /api/cart?session_id=` | — | `CartOut` vacío | — |

`quantity`: entero de 1 a 20 por línea (`MAX_QUANTITY_PER_ITEM`). La cantidad total de la línea nunca puede superar
`available`: si la supera, 409 y el carrito no cambia (D-28). En `INSUFFICIENT_STOCK`, `data = {product_id, available, requested}`.

`CartOut`: `{session_id, items[CartItemOut], total_items, total, currency}`.
`CartItemOut`: `{product_id, name, image_url, unit_price, quantity, line_total, available, stock_status, active}`.

---

## Checkout y órdenes — recorrido **Comprar**

### `POST /api/checkout/preview` → `CheckoutPreviewOut`
Request: `{session_id}`. Valida el carrito contra el stock y el precio **actuales** y devuelve el resumen para el
modal de confirmación:

```json
{
  "confirmation_token": "c0f1…",
  "expires_at": "2026-11-26T15:10:00Z",
  "lines": [{ "product_id": "MN-HEA-0003", "name": "…", "quantity": 1, "unit_price": 149.9, "line_total": 149.9 }],
  "total": 149.9,
  "currency": "USD",
  "message": "Al confirmar se registrará la orden, se descontará el stock de los productos y se vaciará el carrito. Es una compra ficticia: no se realiza ningún cobro."
}
```

Errores: 400 `EMPTY_CART`, 409 `INSUFFICIENT_STOCK` / `PRODUCT_INACTIVE` (en `data` la lista de líneas con problema).
El token vive `CHECKOUT_TOKEN_TTL_SECONDS` (600 s por defecto) y es el **ID de operación** para la idempotencia.

### `POST /api/orders` → `OrderOut` (201 la primera vez, 200 si el token ya se usó)
Request (`CreateOrderRequest`):

```json
{
  "session_id": "…",
  "confirmation_token": "c0f1…",
  "customer": { "name": "Ana Pérez", "email": "ana@example.com" },
  "fulfillment": { "type": "pickup", "warehouse_id": "WH-MVD-CEN" },
  "payment_method": "fictitious"
}
```

`fulfillment` es `{type: "shipping", address}` o `{type: "pickup", warehouse_id}`. No hay campos de tarjeta: un
campo extra es rechazado con 422.

En una sola transacción: revalida stock y precio contra el preview, descuenta stock repartido entre depósitos (D-13),
crea la orden `MN-ORD-000123` con el precio de cada línea al momento de la compra, marca el token como usado y vacía
el carrito. Ante cualquier error, rollback completo.

Errores: 404 token inexistente (o de otra sesión) o depósito inexistente, 400 `DOMAIN_ERROR` depósito sin retiro
habilitado, 410 `PREVIEW_EXPIRED`, 409 `PREVIEW_OUTDATED` (cambió precio, cantidades o productos del carrito: en
`data.preview` viene un `CheckoutPreviewOut` nuevo para volver a confirmar), 409 `INSUFFICIENT_STOCK` (ya no alcanza el
stock). Un token ya usado devuelve su orden con 200 aunque haya vencido (D-27).

### `GET /api/orders?session_id=` → `OrderSummaryOut[]`
Más recientes primero. `{order_number, status, created_at, item_count, total, currency}`.

### `GET /api/orders/{order_number}?session_id=` → `OrderOut`
`{order_number, status, created_at, customer_name, fulfillment_type, shipping_address, pickup_warehouse_id,
payment_method, items[{product_id,name,quantity,unit_price,line_total}], total, currency}`. No expone el email.
404 si no existe o pertenece a otra sesión.

---

## Chat y voz — recorrido **Asistir**

### `POST /api/chat` → `ChatResponse`
Request: `{session_id, message}` (1 a 1000 caracteres).

```json
{
  "run_id": "run_8f2c…",
  "message": "Te recomiendo estos dos auriculares para videollamadas…",
  "recommended_product_ids": ["MN-HEA-0003", "MN-HEA-0011"],
  "comparison": null,
  "needs_clarification": false,
  "clarification_question": null,
  "cart_updated": false,
  "fallback": false
}
```

- El frontend arma las tarjetas pidiendo `GET /api/products/{id}` por cada ID: **nunca** muestra precio o stock
  sacados de `message`.
- `comparison` (`{product_ids[2..4], rows[{attribute, values{product_id: valor}}]}`) la arma el backend con datos de
  la base cuando el asistente decide comparar (`services/comparison.py`): filas Producto (nombre), Marca, Precio,
  Disponibilidad, Valoración, Garantía y hasta 8 specs que compartan al menos dos productos.
- `cart_updated: true` → el frontend refresca el carrito.
- `fallback: true` → el LLM falló y se devolvió la respuesta segura; la app sigue funcionando.
- Errores: 422 por validación (incluido `EMPTY_MESSAGE` si el mensaje es solo espacios). Las fallas del LLM **no**
  son error HTTP: vuelven como `fallback: true`.

### `POST /api/chat/stream` y `GET /api/chat/status` (PR D de Asistir)
- `POST /api/chat/stream`: mismo request que `/api/chat`; responde `text/event-stream` con eventos `step`
  (`{type, label, tool}`: "Buscando productos…", "Consultando precio y stock…") a medida que ocurren y un evento
  `final` con el `ChatResponse` completo (o `error`). `/api/chat` queda como versión sin streaming.
- `GET /api/chat/status`: `{provider, model, accelerated: bool | null}`. `accelerated` sale de `/api/ps` de Ollama
  (memoria de GPU usada por el modelo); el chat avisa que la respuesta puede tardar hasta un minuto si no es `true`.
Son endpoints solo de Asistir: no cambian nada de Descubrir ni de Comprar.

### `GET /api/chat/history?session_id=&limit=50` → `ChatMessageOut[]`
`{role, content, created_at, recommended_product_ids[]}`, en orden cronológico.

### `POST /api/voice/transcribe` → `TranscriptionOut`
`multipart/form-data` con el campo `audio` (webm, ogg, mp4 o wav; máximo 10 MB y 30 s). Respuesta:
`{text, language, duration_seconds}`. El texto se manda después a `POST /api/chat` como una consulta normal.
Transcribe faster-whisper (`small`, CPU, int8), cargado una sola vez por proceso (D-30).
Errores (el `detail` está en español, listo para mostrar): 413 `AUDIO_TOO_LARGE`; 415 `UNSUPPORTED_AUDIO_FORMAT`
(tipo no soportado o no se puede decodificar); 422 `AUDIO_TOO_LONG` (más de 30 s), `AUDIO_UNINTELLIGIBLE`
(vacío, silencio o sin texto reconocible); 503 `SERVICE_UNAVAILABLE` (el modelo no se pudo cargar).

---

## Contratos internos del asistente (base común)

No son endpoints, pero los comparten los tres recorridos:

| Contrato | Archivo | Qué fija |
|---|---|---|
| `LLMClient` | `app/assistant/llm_client.py` | `chat(messages, tools=, response_schema=, timeout_seconds=) -> LLMResponse`; toda falla es `LLMError(retryable)`. Tipos `LLMMessage`, `ToolCall`, `LLMResponse {content, tool_calls, model, input_tokens, output_tokens, latency_ms}` (`latency_ms` agregado en el PR A de Asistir, campo con default: no rompe a nadie). |
| Tools | `app/assistant/tools/base.py` | `ToolSpec` (nombre, descripción, `args_model` Pydantic estricto, handler, roles, **`model_fields`** = campos del resultado que ve el modelo, **`read_only`** = se puede reintentar), `ToolRegistry.register/get/schemas_for/execute`, `ToolContext`, `ToolResult`. `execute` nunca lanza. `model_fields` y `read_only` se agregaron en el PR B de Asistir con default: no rompen a nadie. |
| Structured output | `app/assistant/schemas.py` | `AssistantReply {intent, message, recommended_product_ids[≤5], compare_product_ids[0 o 2..4], needs_clarification, clarification_question}`. `intent` (`recommend`/`compare`/`clarify`/`inform`/`out_of_scope`) es obligatorio y condiciona los demás campos (D-23). Solo lo usa Asistir. |
| Agente | `app/assistant/agent.py` | `ShoppingAgent.run_turn(db, session_id, mensaje, on_event=) -> AgentResult` (campos de `ChatResponse` + `stop_reason`, tokens, duración). `AgentEvent {type, label, step, tool, ok}` para el progreso. |
| Errores de dominio | `app/errors.py` | `DomainError` → HTTP en la API y → `{"error": …}` en las tools. |
| Fakes de test | `backend/tests/fakes.py`, `backend/tests/factories.py` | `FakeLLM` guionado y `make_product(db, price=, stock=)`. |
