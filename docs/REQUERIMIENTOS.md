# Matriz de trazabilidad de requerimientos

Cada requerimiento de la letra → dónde está implementado → qué test lo cubre → estado.
**Se actualiza al cerrar cada etapa, y cada recorrido actualiza sus filas** (regla de `AGENTS.md`).

Estados: **Completo** o **Hecho** (implementado y con test; son sinónimos) · **Parcial** (implementado en parte o sin test) · **Pendiente**.
Recorridos: **D** = Descubrir · **A** = Asistir · **C** = Comprar · **Base** = base común · **Todos**.

Última actualización: **Cierre de la entrega (PRs #17 a #19, evals con 38 casos y prueba desde un clone limpio)** — 2026-12-08.

## Requerimientos funcionales

| ID | Requerimiento | Recorrido | Dónde se implementa | Test que lo cubre | Estado |
|---|---|---|---|---|---|
| RF-01 | Catálogo de productos | Base + D | Modelos `db/models/catalog.py`, `seed/` (360 productos), `services/catalog.py`, `GET /api/products` (filtros, orden, paginación), `/api/products/{id}` (ficha con specs, stock por depósito y relacionados), `/api/categories`, `/api/brands`, `/api/warehouses`; páginas `CatalogPage` y `ProductPage` | `test_seed.py`, `test_loader.py`, `test_catalog.py`, `test_api_catalog.py`, `CatalogPage.test.tsx`, `ProductPage.test.tsx` | Hecho |
| RF-02 | Búsqueda en lenguaje natural | D | Índice Chroma con `bge-m3` armado desde SQLite (D-17, D-25, D-26), búsqueda híbrida en `services/search.py` (filtros SQL + similitud, fallback por palabras), tools `search_products` y `get_product_details`. Evals contra Ollama (2026-12-06): pasan presupuesto, presupuesto imposible, uso no recomendado y negación de marca (`exclude_brands`, D-31) | `test_rag.py`, `test_search.py`, `test_catalog_tools.py` · golden: `search-*` | Hecho |
| RF-03 | Asistente inteligente | A | Clientes Ollama/OpenAI con retry; loop del agente con stop conditions, fallback, historial por sesión, contexto mínimo (D-22), logs con `run_id` y eventos de progreso; `POST /api/chat`, `/api/chat/stream` (SSE), historial y estado; panel de chat siempre visible (`chat/ChatPanel.tsx`) | `test_agent.py`, `test_llm_*.py`, `test_context.py`, `test_chat_history.py`, `test_api_chat.py`, `ChatPanel.test.tsx` | Hecho |
| RF-04 | Recomendaciones explicadas | A | `AssistantReply.recommended_product_ids`, explicación en el mensaje y tarjetas con datos de la API. La búsqueda filtra por el uso (D-34) y ordena por cercanía al objetivo explícito o al tope (D-35 y D-36). | `test_llm_contract.py`, `test_agent.py`, `ChatPanel.test.tsx`, `test_chat_prioriza_auriculares_para_musica_cerca_del_tope`, `test_chat_refina_presupuesto_de_musica_con_una_busqueda_nueva` · golden `search-*`, `music-refinar-precio-objetivo`, `music-cerca-del-tope` | Hecho |
| RF-05 | Aclaraciones | A | `AssistantReply.intent = clarify` exige `needs_clarification` y la pregunta (validado en código, D-23); el prompt pide aclarar si falta tipo de producto o uso; el chat muestra la pregunta | `test_llm_contract.py`, `test_agent.py` · golden `clarify-ambiguous` (CL-12), pasa en las evals contra Ollama | Hecho |
| RF-06 | Comparación | A | tool `compare_products` (D-29), `ChatResponse.comparison` armada por el backend (`services/comparison.py`), tabla en el chat | `test_compare_tools.py`, `test_api_chat.py`, golden `guard-compare-specs` (en la corrida del 2026-12-07 cortó por el límite del turno en una GTX 1650; la lógica está cubierta por los tests) | Hecho |
| RF-07 | Información actual (precio, stock) | C + D | El índice no guarda precio ni stock (D-06). Las tools leen SQLite (D-11) y el guardrail valida la salida (D-29). Para el retiro, el chat consulta el depósito pedido o lista los habilitados que tienen stock local (D-33 y D-34). | `test_commerce_tools.py`, `test_guardrails.py`, pruebas de retiro · golden `buy-price-and-stock` y `stock-vector-maldonado` pasan; `guard-price-grounding` cortó por el límite del turno en la corrida del 2026-12-07 (terminó en fallback, sin datos inventados). | Hecho |
| RF-08 | Entrada por voz | A | `POST /api/voice/transcribe` (`services/voice.py`: faster-whisper `small`, CPU, int8, cargado una vez; D-30), botón de micrófono que manda el texto como consulta normal. | `test_api_voice.py`, `VoiceButton.test.tsx` usan un transcriptor simulado; prueba manual de punta a punta con un audio sintetizado (captura en el documento técnico). | Hecho |
| RF-09 | Carrito | C | `services/cart.py`, `/api/cart` (`api/commerce.py`), tools `add_to_cart` y `view_cart`, agregado explícito y aclaración desde el chat (`assistant/cart_requests.py` y `agent.py`), página `CartPage` (cantidades, quitar, avisos de stock) | `test_cart.py`, `test_api_commerce.py`, `test_commerce_tools.py`, `CartPage.test.tsx`, `cartRules.test.ts` · golden `buy-add-named-after-comparison`, `buy-add-clarified-product` | Hecho |
| RF-10 | Validación de disponibilidad | C | Hecho: CHECK en `inventory`, validación en `services/cart.py`, `checkout.py` y `orders.py`, tool `get_price_and_stock` (`services/inventory.py`) | `test_models.py`, `test_cart.py`, `test_checkout.py`, `test_inventory.py`, `test_commerce_tools.py` | Hecho |
| RF-11 | Checkout | C | `services/checkout.py`, `POST /api/checkout/preview`; página `CheckoutPage` (datos, retiro en depósito o envío, validación) | `test_checkout.py`, `test_api_commerce.py`, `CheckoutPage.test.tsx` | Hecho |
| RF-12 | Confirmación explícita | C | `confirmation_token` con TTL y revalidación al confirmar (D-27); modal `ConfirmPurchaseDialog` ("Confirmar compra"); sin tool de órdenes para el asistente (D-12) | `test_orders.py`, `test_commerce_tools.py::test_tools_de_compra_registradas_con_minimo_privilegio`, `CheckoutPage.test.tsx` · golden `buy-no-order-tool` | Hecho |
| RF-13 | Compra ficticia | C | Hecho: `CreateOrderRequest` solo acepta `payment_method: "fictitious"` y rechaza campos de tarjeta; `POST /api/orders` | `test_schemas.py`, `test_api_commerce.py::test_orden_rechaza_campos_de_tarjeta` | Hecho |
| RF-14 | Orden con identificador | C | `orders.order_number` (`MN-ORD-000123`); pantalla de confirmación y detalle (`OrderDetailPage`) | `test_orders.py`, `test_api_commerce.py`, `OrdersPage.test.tsx` | Hecho |
| RF-15 | Actualización de estado | C | Hecho: descuento con UPDATE condicional por depósito dentro de la transacción de la orden (D-13, D-27) | `test_orders.py`, `test_inventory.py` | Hecho |
| RF-16 | Historial de órdenes | C | `GET /api/orders` y `/api/orders/{n}` por sesión, sin email; página `OrdersPage` | `test_orders.py::test_historial_y_detalle_por_sesion`, `test_api_commerce.py`, `OrdersPage.test.tsx` | Hecho |
| RF-17 | Casos límite | Todos | Ver [`CASOS_LIMITE.md`](CASOS_LIMITE.md): 40 de 42 cubiertos con test (los 26 originales y CL-18a a CL-18p) y 2 parciales (CL-05 y CL-11), ninguno pendiente | Ver `CASOS_LIMITE.md` | Parcial |
| RF-18 | No invención de información | A + C | Tools contra SQLite; `AssistantReply` sin campos de precio; `intent=recommend` exige IDs y se detectan productos recomendados sin ID (D-23). Guardrail de salida: IDs existentes/activos, precios y stock contra las tools, un reintento y fallback (D-29). Tarjetas del chat con datos de la API (PR D) | `test_llm_contract.py`, `test_agent.py`, `test_guardrails.py`, `test_api_chat.py`, golden `guard-price-grounding` | Hecho |

## Requerimientos no funcionales

| ID | Requerimiento | Recorrido | Dónde se implementa | Test / evidencia | Estado |
|---|---|---|---|---|---|
| RNF-01 | Ejecución local | Todos | `docker-compose.yml`, README | `docker compose up`: ollama, backend (con seed al arrancar) y frontend healthy. Probado dos veces desde un clone limpio el 2026-12-07 (D-42) | Completo |
| RNF-02 | Docker | Todos | `docker-compose.yml`, Dockerfiles, volúmenes `backend-data`, `ollama-models` y `whisper-models`; `docker-compose.gpu.yml` opcional (Ollama en GPU NVIDIA) | Healthchecks de `ollama` y `backend`; `ollama ps` muestra 100 % GPU con el override. Probado desde un clone limpio el 2026-12-07 | Completo |
| RNF-03 | Configuración por entorno | Base + A | `app/config.py`, `.env.example` (incluye `LLM_TIMEOUT_SECONDS`, `LLM_MAX_ATTEMPTS`), `.gitignore` | `test_health.py::test_settings_*`, `test_llm_retry.py::test_factory_*` | Completo |
| RNF-04 | Robustez | Todos | `DomainError` + handlers, `ToolRegistry.execute` nunca lanza, rollback del seed, CHECK de stock; en el agente: retry del LLM y de tools de lectura, stop conditions, guardrails y fallback seguro; voz con errores 413/415/422/503 | `test_api_errors.py`, `test_tool_registry.py`, `test_seed.py`, `test_agent.py`, `test_guardrails.py`, `test_api_voice.py`, `App.test.tsx` | Completo |
| RNF-05 | Testing | Todos | pytest + Vitest, CI en cada PR (D-14), fixtures compartidas, `FakeLLM`; evals contra el LLM real con `tests/evals/run.py` (a mano) | CI: 475 tests backend, 55 frontend; evals (2026-12-07, 38 casos): 81,6 % task success, 94,7 % tool accuracy, 100 % grounding. Las evals se corren a mano (D-14) | Completo |
| RNF-06 | Mantenibilidad | Todos | Capas y archivos por recorrido (`AGENTS.md`), `DECISIONES.md`, `mercanova-code-review` | Revisión cruzada de PRs | Parcial |
| RNF-07 | Reproducibilidad | Todos | `uv.lock`, `package-lock.json`, imágenes con versión fija, seed idempotente | Prueba desde un clone limpio, dos veces el 2026-12-07, sin GPU y con los volúmenes vacíos (D-42) | Completo |

## Otros requisitos de la letra

| Sección | Requisito | Recorrido | Dónde | Estado |
|---|---|---|---|---|
| 5 | Frontend completo | Todos | Catálogo, ficha, carrito, checkout con modal, órdenes y panel de chat con voz; `Placeholder` solo queda para la ruta 404 | Completo |
| 10 | `AGENTS.md` + al menos 2 Skills versionadas | Base | `AGENTS.md`, `.claude/skills/mercanova-*` (5 Skills) | Completo |
| 11.1 | Documento técnico PDF | Todos | `docs/entrega/documento_tecnico.md` y `docs/entrega/build_pdf.py` | Completo |
| 11.3 | Video de demostración (~5 min) | Todos | <https://youtu.be/TbYqufSZkJU> | Completo |
