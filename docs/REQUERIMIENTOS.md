# Matriz de trazabilidad de requerimientos

Cada requerimiento de la letra → dónde está implementado → qué test lo cubre → estado.
**Se actualiza al cerrar cada etapa, y cada recorrido actualiza sus filas** (regla de `AGENTS.md`).

Estados: **Completo** (implementado y con test) · **Parcial** (implementado en parte o sin test) · **Pendiente**.
Recorridos: **D** = Descubrir · **A** = Asistir · **C** = Comprar · **Base** = base común · **Todos**.

Última actualización: **Descubrir (catálogo, RAG y tools)** — 2026-12-03.

## Requerimientos funcionales

| ID | Requerimiento | Recorrido | Dónde se implementa | Test que lo cubre | Estado |
|---|---|---|---|---|---|
| RF-01 | Catálogo de productos | Base + D | Hecho: modelos `db/models/catalog.py`, `seed/` (360 productos), `services/catalog.py`, `GET /api/products` (filtros, orden, paginación), `/api/products/{id}` (ficha con specs, stock por depósito y relacionados), `/api/categories`, `/api/brands`, `/api/warehouses`. Falta: páginas Catálogo y Ficha | `test_seed.py`, `test_loader.py`, `test_catalog.py`, `test_api_catalog.py` | Parcial |
| RF-02 | Búsqueda en lenguaje natural | D | Hecho: índice Chroma con `bge-m3` armado desde SQLite (D-17, D-25, D-26), búsqueda híbrida en `services/search.py` (filtros SQL + similitud, fallback por palabras), tools `search_products` y `get_product_details`. Falta: correr los casos de Descubrir del golden dataset con el runner (PR F) | `test_rag.py`, `test_search.py`, `test_catalog_tools.py` · golden: `search-*` | Parcial |
| RF-03 | Asistente inteligente | A | Hecho: clientes Ollama/OpenAI con retry (PR A); loop del agente con stop conditions, fallback, historial por sesión, contexto mínimo, logs con `run_id` y eventos de progreso (PR B). Falta: `POST /api/chat` y panel de chat (PR D) | `test_agent.py` (27 casos con FakeLLM), `test_llm_*.py`, `test_context.py`, `test_chat_history.py` | Parcial |
| RF-04 | Recomendaciones explicadas | A | `AssistantReply.recommended_product_ids`, `prompts.py`, tarjetas en el chat | `test_llm_contract.py` · pendiente `test_agent.py`, golden | Pendiente |
| RF-05 | Aclaraciones | A | `AssistantReply.intent = clarify` exige `needs_clarification` y la pregunta (validado en código, D-23); el prompt pide aclarar si falta tipo de producto o uso | `test_llm_contract.py` · pendiente golden (ambiguas, PR F) | Parcial |
| RF-06 | Comparación | A | tool `compare_products` (D-29), `ChatResponse.comparison` armada por el backend (`services/comparison.py`), tabla en el chat | `test_compare_tools.py`, `test_api_chat.py`, golden `guard-compare-specs` | Hecho |
| RF-07 | Información actual (precio, stock) | C + D | Hecho (D): índice sin precio ni stock (D-06); `search_products` y `get_product_details` leen precio y disponibilidad de SQLite. Falta (C): tool `get_price_and_stock` (D-11), guardrail de precios | `test_rag.py::test_documento_tiene_contenido_estatico_y_nunca_precio_ni_stock`, `test_search.py::test_precio_y_stock_salen_de_sqlite` · pendiente `test_commerce_tools.py`, `test_guardrails.py`, golden (grounding) | Parcial |
| RF-08 | Entrada por voz | A | `POST /api/voice/transcribe` (`services/voice.py`: faster-whisper `small`, CPU, int8, cargado una vez; D-30), botón de micrófono `chat/VoiceButton.tsx` que manda el texto como consulta normal; ffmpeg en la imagen y modelo en el volumen `whisper-models` | `test_api_voice.py`, `VoiceButton.test.tsx` | Hecho |
| RF-09 | Carrito | C | Hecho: `services/cart.py`, `/api/cart` (`api/commerce.py`), tools `add_to_cart` y `view_cart`. Falta: página Carrito | `test_cart.py`, `test_api_commerce.py`, `test_commerce_tools.py` | Parcial |
| RF-10 | Validación de disponibilidad | C | Hecho: CHECK en `inventory`, validación en `services/cart.py`, `checkout.py` y `orders.py`, tool `get_price_and_stock` (`services/inventory.py`) | `test_models.py`, `test_cart.py`, `test_checkout.py`, `test_inventory.py`, `test_commerce_tools.py` | Hecho |
| RF-11 | Checkout | C | Hecho: `services/checkout.py`, `POST /api/checkout/preview`. Falta: página Checkout | `test_checkout.py`, `test_api_commerce.py` | Parcial |
| RF-12 | Confirmación explícita | C | Hecho: `confirmation_token` con TTL, revalidación al confirmar (D-27), sin tool de órdenes (D-12). Falta: modal "Confirmar compra" | `test_orders.py`, `test_commerce_tools.py::test_tools_de_compra_registradas_con_minimo_privilegio` | Parcial |
| RF-13 | Compra ficticia | C | Hecho: `CreateOrderRequest` solo acepta `payment_method: "fictitious"` y rechaza campos de tarjeta; `POST /api/orders` | `test_schemas.py`, `test_api_commerce.py::test_orden_rechaza_campos_de_tarjeta` | Hecho |
| RF-14 | Orden con identificador | C | Hecho: `orders.order_number` (`MN-ORD-000123`). Falta: pantalla de confirmación | `test_orders.py`, `test_api_commerce.py` | Parcial |
| RF-15 | Actualización de estado | C | Hecho: descuento con UPDATE condicional por depósito dentro de la transacción de la orden (D-13, D-27) | `test_orders.py`, `test_inventory.py` | Hecho |
| RF-16 | Historial de órdenes | C | Hecho: `GET /api/orders` y `/api/orders/{n}` por sesión, sin email. Falta: página Órdenes | `test_orders.py::test_historial_y_detalle_por_sesion`, `test_api_commerce.py` | Parcial |
| RF-17 | Casos límite | Todos | Ver [`CASOS_LIMITE.md`](CASOS_LIMITE.md) | Ver `CASOS_LIMITE.md` | Parcial |
| RF-18 | No invención de información | A + C | Tools contra SQLite; `AssistantReply` sin campos de precio; `intent=recommend` exige IDs y se detectan productos recomendados sin ID (D-23). Guardrail de salida: IDs existentes/activos, precios y stock contra las tools, un reintento y fallback (D-29). Tarjetas del chat con datos de la API (PR D) | `test_llm_contract.py`, `test_agent.py`, `test_guardrails.py`, `test_api_chat.py`, golden `guard-price-grounding` | Hecho |

## Requerimientos no funcionales

| ID | Requerimiento | Recorrido | Dónde se implementa | Test / evidencia | Estado |
|---|---|---|---|---|---|
| RNF-01 | Ejecución local | Todos | `docker-compose.yml`, README | `docker compose up`: ollama, backend (con seed al arrancar) y frontend healthy | Parcial |
| RNF-02 | Docker | Todos | `docker-compose.yml`, Dockerfiles, volúmenes `backend-data`, `ollama-models` y `whisper-models`; `docker-compose.gpu.yml` opcional (Ollama en GPU NVIDIA) | Healthchecks de `ollama` y `backend`; `ollama ps` muestra 100 % GPU con el override | Parcial |
| RNF-03 | Configuración por entorno | Base + A | `app/config.py`, `.env.example` (incluye `LLM_TIMEOUT_SECONDS`, `LLM_MAX_ATTEMPTS`), `.gitignore` | `test_health.py::test_settings_*`, `test_llm_retry.py::test_factory_*` | Completo |
| RNF-04 | Robustez | Todos | `DomainError` + handlers, `ToolRegistry.execute` nunca lanza, rollback del seed, CHECK de stock; en el agente: retry del LLM y de tools de lectura, stop conditions y fallback seguro (PR B) | `test_api_errors.py`, `test_tool_registry.py`, `test_seed.py`, `test_agent.py`, `App.test.tsx` | Parcial |
| RNF-05 | Testing | Todos | pytest + Vitest, CI (D-14), fixtures compartidas, `FakeLLM` | CI en cada PR: 76 tests backend, 7 frontend | Parcial |
| RNF-06 | Mantenibilidad | Todos | Capas y archivos por recorrido (`AGENTS.md`), `DECISIONES.md`, `mercanova-code-review` | Revisión cruzada de PRs | Parcial |
| RNF-07 | Reproducibilidad | Todos | `uv.lock`, `package-lock.json`, imágenes con versión fija, seed idempotente | Prueba desde un clone limpio (integración) | Parcial |

## Otros requisitos de la letra

| Sección | Requisito | Recorrido | Dónde | Estado |
|---|---|---|---|---|
| 5 | Frontend completo | Todos | Hecho: `Layout`, rutas y placeholders por recorrido. Falta cada pantalla | Parcial |
| 10 | `AGENTS.md` + al menos 2 Skills versionadas | Base | `AGENTS.md`, `.claude/skills/mercanova-*` (5 Skills) | Completo |
| 11.1 | Documento técnico PDF | Todos | `docs/` como insumo | Pendiente |
| 11.3 | Video de demostración (~5 min) | Todos | — | Pendiente |
