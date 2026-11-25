# Matriz de trazabilidad de requerimientos

Cada requerimiento de la letra → dónde está implementado → qué test lo cubre → estado.
**Se actualiza al cerrar cada fase** (regla de `AGENTS.md`).

Estados: **Completo** (implementado y con test) · **Parcial** (implementado en parte o sin test) · **Pendiente**.

Última actualización: **Fase 0** — 2026-11-25.

## Requerimientos funcionales

| ID | Requerimiento | Dónde se implementa | Test que lo cubre | Fase | Estado |
|---|---|---|---|---|---|
| RF-01 | Catálogo de productos | `app/seed/`, `app/services/catalog.py`, `GET /api/products`, página Catálogo | `test_seed.py`, `test_api_products.py` | 1, 3 | Pendiente |
| RF-02 | Búsqueda en lenguaje natural | `app/rag/`, `app/services/search.py`, tool `search_products` | `test_search.py`, golden dataset | 4 | Pendiente |
| RF-03 | Asistente inteligente | `app/assistant/agent.py`, `POST /api/chat`, panel de chat | `test_agent.py` (FakeLLM), golden dataset | 4 | Pendiente |
| RF-04 | Recomendaciones explicadas | `app/assistant/schemas.py` (`recommended_product_ids`), `prompts.py`, tarjetas en el chat | `test_agent.py`, golden dataset | 4 | Pendiente |
| RF-05 | Aclaraciones | Structured output (`needs_clarification`), `prompts.py` | golden dataset (casos ambiguos) | 4 | Pendiente |
| RF-06 | Comparación | tool `compare_products`, vista de comparación en el chat | `test_assistant_tools.py`, golden dataset | 4 | Pendiente |
| RF-07 | Información actual (precio, stock) | tool `get_price_and_stock` (D-11), índice sin precio ni stock (D-06), guardrail de salida | `test_guardrails.py`, golden dataset (grounding) | 4 | Pendiente |
| RF-08 | Entrada por voz | `POST /api/voice/transcribe` (faster-whisper), botón de micrófono | `test_api_voice.py` | 5 | Pendiente |
| RF-09 | Carrito | `app/services/cart.py`, `/api/cart`, página Carrito | `test_cart.py` | 2, 3 | Pendiente |
| RF-10 | Validación de disponibilidad | `app/services/cart.py`, `app/services/inventory.py` | `test_cart.py`, `test_checkout.py` | 2 | Pendiente |
| RF-11 | Checkout | `app/services/checkout.py`, `POST /api/checkout/preview`, página Checkout | `test_checkout.py` | 2, 3 | Pendiente |
| RF-12 | Confirmación explícita | `confirmation_token`, modal "Confirmar compra", sin tool de órdenes (D-12) | `test_checkout.py`, `test_assistant_tools.py` | 2, 3 | Pendiente |
| RF-13 | Compra ficticia | `POST /api/orders` con método de pago ficticio, sin datos de tarjeta | `test_orders.py` | 2 | Pendiente |
| RF-14 | Orden con identificador | `app/services/orders.py` (`MN-ORD-000123`), pantalla de confirmación | `test_orders.py` | 2, 3 | Pendiente |
| RF-15 | Actualización de estado | Descuento atómico de stock en la transacción de la orden (D-13) | `test_orders.py`, `test_inventory.py` | 2 | Pendiente |
| RF-16 | Historial de órdenes | `GET /api/orders`, página Órdenes | `test_orders.py` | 2, 3 | Pendiente |
| RF-17 | Casos límite | Ver [`CASOS_LIMITE.md`](CASOS_LIMITE.md) | Ver `CASOS_LIMITE.md` | 1 a 6 | Parcial |
| RF-18 | No invención de información | Tools contra SQLite, guardrails (`app/assistant/guardrails.py`), tarjetas con datos de la API | `test_guardrails.py`, golden dataset (grounding) | 4 | Pendiente |

## Requerimientos no funcionales

| ID | Requerimiento | Dónde se implementa | Test / evidencia | Fase | Estado |
|---|---|---|---|---|---|
| RNF-01 | Ejecución local | `docker-compose.yml`, README | `docker compose up` levanta ollama, backend y frontend (verificado en Fase 0) | 0, 6 | Parcial |
| RNF-02 | Docker | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile` | Healthchecks de `ollama` y `backend` | 0 | Parcial |
| RNF-03 | Configuración por entorno | `app/config.py` (Settings), `.env.example`, `.gitignore` | `test_health.py::test_settings_*` | 0 | Completo |
| RNF-04 | Robustez | Excepciones por módulo, transacciones con rollback, fallback del LLM | `frontend/src/App.test.tsx` (backend caído), tests de rollback y fallback | 2, 4, 6 | Parcial |
| RNF-05 | Testing | pytest + Vitest, CI con GitHub Actions (D-14), Skill `mercanova-testing`, golden dataset manual | `uv run pytest`, `npm test`, CI en cada PR | todas | Parcial |
| RNF-06 | Mantenibilidad | Capas de `AGENTS.md`, `docs/DECISIONES.md`, Skill `mercanova-code-review` | Revisión de PRs | todas | Parcial |
| RNF-07 | Reproducibilidad | `uv.lock`, `package-lock.json`, imágenes con versión fija, README | Prueba desde un clone limpio | 6 | Parcial |

## Otros requisitos de la letra

| Sección | Requisito | Dónde | Estado |
|---|---|---|---|
| 5 | Frontend completo (texto, voz, productos, recomendaciones, carrito, checkout, confirmación, órdenes) | `frontend/` | Pendiente (Fase 0: pantalla de estado) |
| 10 | `AGENTS.md` + al menos 2 Skills versionadas | `AGENTS.md`, `.claude/skills/mercanova-*` (5 Skills) | Completo |
| 11.1 | Documento técnico PDF | `docs/` como insumo | Pendiente |
| 11.3 | Video de demostración (~5 min) | — | Pendiente |
