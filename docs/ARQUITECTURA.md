# Arquitectura

> Documento vivo. Cada fase actualiza lo que realmente está implementado. Lo que todavía no existe se marca
> como **(planificado)**.

## Vista general

```mermaid
flowchart LR
    U[Usuario / navegador] -->|HTTP :5173| FE[frontend<br/>React + Vite<br/>servido por nginx]
    FE -->|/api proxy| BE[backend<br/>FastAPI]
    BE --> DB[(SQLite<br/>catálogo + operación)]
    BE --> CH[(Chroma embebido<br/>índice de productos)]
    BE -->|chat + embeddings| OL[ollama<br/>qwen2.5:7b · bge-m3]
    BE --> WH[faster-whisper<br/>voz a texto]
    INIT[ollama-init] -->|ollama pull| OL
```

## Dónde va la IA y dónde no (agente vs. workflow)

Principio rector: **el modelo propone, el software controla y ejecuta.** El modelo nunca toca la base: pide una
tool, el backend valida y ejecuta. Las reglas críticas viven en `services/`, no en el system prompt (D-10).

| Parte | Tipo | Quién decide | Por qué |
|---|---|---|---|
| Asistente del chat | **Agente** (único) | El LLM elige el próximo paso: buscar, pedir aclaración, comparar, consultar precio y stock, recomendar, agregar al carrito. | Hay que interpretar lenguaje natural y la cantidad de pasos depende de la consulta. |
| Catálogo y filtros | Workflow | Código | Consultas fijas a SQLite. |
| Carrito desde la UI | Workflow | Código | Reglas fijas de stock y cantidades. |
| Checkout, confirmación y orden | Workflow + HITL | Código + el usuario confirma en el modal | Acción sensible: la decide la persona, la ejecuta el código en una transacción. |
| Descuento de stock e historial | Workflow | Código | Tiene que ser atómico y testeable (D-13). |
| Voz a texto | Workflow | faster-whisper | Transcribe; el texto entra al chat como una consulta normal. |

```mermaid
flowchart TB
    subgraph Modelo["Lo que decide el modelo"]
        A[Interpretar la necesidad] --> B{¿Qué hago?}
        B --> T1[search_products]
        B --> T2[get_price_and_stock]
        B --> T3[compare_products]
        B --> T4[add_to_cart]
        B --> R[Responder / pedir aclaración]
    end
    subgraph Software["Lo que controla y ejecuta el software"]
        V[Validar tool, rol y argumentos] --> S[services/ + SQLite]
        G[Guardrails de entrada y salida]
        H[Checkout + confirmación del usuario + orden]
    end
    T1 & T2 & T3 & T4 --> V
    R --> G
```

## Contratos del asistente (base común, implementados)

| Contrato | Archivo | Resumen |
|---|---|---|
| `LLMClient` | `app/assistant/llm_client.py` | `chat(messages, tools=, response_schema=, timeout_seconds=) -> LLMResponse` (contenido, tool calls, tokens y `latency_ms`). Implementaciones: `OllamaClient` (`llm_ollama.py`, default) y `OpenAIClient` (`llm_openai.py`). Toda falla del proveedor es `LLMError(retryable)`. `RetryingLLMClient` envuelve a cualquiera de los dos y reintenta solo las transitorias (conexión, timeout, 5xx, 429) con backoff 0.5 s → 1 s, hasta `LLM_MAX_ATTEMPTS` (3) intentos; el loop recibe un `LLMError` solo cuando se agotaron y ahí usa el fallback. `create_llm_client(settings)` arma la combinación. Sincrónico. |
| Tools | `app/assistant/tools/base.py` | `ToolSpec` (nombre explícito, descripción ≥ 30 caracteres, `args_model` Pydantic con `extra="forbid"`, handler, roles). `ToolRegistry.schemas_for(role)` devuelve solo lo que el rol puede ver; `execute()` valida existencia, rol y argumentos y **nunca lanza**: todo error vuelve como `ToolResult` con `error`. |
| Structured output | `app/assistant/schemas.py` | `AssistantReply`: el modelo solo devuelve texto e IDs; no hay campos de precio o stock. |
| Errores | `app/errors.py` | `DomainError` → HTTP `{detail, code, data}` o tool result `{"error", "code"}` (D-19). |
| Fakes | `tests/fakes.py` | `FakeLLM` guionado (respuestas, tool calls o `LLMError`) para probar el loop sin red. |

```mermaid
sequenceDiagram
    participant M as LLM
    participant L as Loop (agent.py)
    participant R as ToolRegistry
    participant S as services/ + SQLite
    M->>L: tool_call(name, args)
    L->>R: execute(name, args, ctx{role=customer})
    alt tool inexistente / rol sin permiso / args inválidos
        R-->>L: ToolResult(ok=false, error)
    else válida
        R->>S: handler → service
        S-->>R: datos reales o DomainError
        R-->>L: ToolResult(ok, data | error)
    end
    L->>M: mensaje de tool con {"result"} o {"error"}
```

## Harness del agente (implementado en el PR B de Asistir)

`app/assistant/agent.py` (`ShoppingAgent.run_turn`). El modelo propone; el software valida, ejecuta y corta (D-10).

| Mecanismo | Cómo | Dónde | Por qué |
|---|---|---|---|
| Contexto mínimo | System prompt corto + resumen de los productos mostrados + últimos `CHAT_HISTORY_TURNS` (3) turnos, solo texto + mensaje actual. Resultados compactados según `ToolSpec.model_fields` (listas a 5, textos a 300, 3000 caracteres). La ficha individual conserva más especificaciones si entran en el tope total. | `context.py`, `chat_history.py` | D-22, D-33 |
| Permisos por rol | El modelo recibe los schemas de consulta del rol `customer`. El registro comprueba el rol en cada ejecución. | `tools/base.py`, `tools/__init__.py` | Mínimo privilegio (D-12, D-41) |
| Agregado al carrito | El agente resuelve un pedido explícito por nombre, SKU o referencia inequívoca, llama una vez a `add_to_cart` y confirma el resultado. La aclaración inmediata conserva la cantidad y el orden de las opciones. Los nombres aproximados requieren confirmación. | `cart_requests.py`, `agent.py` | Vincula la escritura con el pedido del cliente (D-41) |
| Validación de argumentos | Pydantic estricto (`extra="forbid"`) antes de ejecutar | `tools/base.py` | El modelo inventa categorías o tipos (D-20) |
| Errores de tools | Vuelven al modelo como `{"error", "code"}` para que los explique | `tools/base.py`, `agent.py` | No inventar el dato que faltó (D-19) |
| Retry de tools | Hasta 3 intentos ante `TOOL_INTERNAL_ERROR`/`SERVICE_UNAVAILABLE`, **solo** si `read_only=True` | `agent.py` | Nunca duplicar un `add_to_cart` |
| Retry del LLM | `RetryingLLMClient`: 3 intentos ante fallas transitorias, dentro del presupuesto de tiempo de la llamada | `llm_client.py` | Fallas de red u Ollama ocupado |
| Stop: pasos | `MAX_AGENT_STEPS` (6) llamadas al LLM por turno, contando la final y la corrección | `agent.py` | Evitar loops de tools |
| Stop: tiempo | `AGENT_TIMEOUT_SECONDS` (150); cada llamada recibe `min(LLM_TIMEOUT_SECONDS (60), tiempo restante)` | `agent.py` | Medido en CPU (D-21) |
| Stop: tokens | `AGENT_MAX_TOKENS` (12000) de entrada + salida por turno | `agent.py` | Tope de costo |
| Tope de salida | `LLM_MAX_OUTPUT_TOKENS` (400) por llamada; la fase de tools cierra con "LISTO" | `llm_ollama.py`, `prompts.py` | En CPU se generan ~7 tokens/s (D-22) |
| Caché del prefijo | El system prompt no cambia en el turno; las instrucciones de la respuesta final y de la corrección van al final | `agent.py` | Ollama no relee el contexto: 9.5 s → 2.5 s (D-22) |
| Respuesta final | Structured output `AssistantReply` con `intent` obligatorio; IDs exigidos si hay recomendación; idioma verificado; **una** corrección y si no, fallback | `schemas.py`, `language.py`, `agent.py` | Reglas en código, no en el prompt (D-23) |
| Fallback | Si el LLM falla tras los reintentos o se alcanza una stop condition: mensaje seguro, sin datos de productos; `fallback: true` | `prompts.py`, `agent.py` | La app nunca se cae ni inventa |
| Observabilidad | `run_id` por turno; logs JSON de cada llamada al LLM, tool call, corrección y resumen del turno, sin datos personales | `observability/logging.py` | Depurar y medir (D-24) |
| Progreso | Eventos `thinking`, `tool_started`, `tool_finished`, `final` con textos en español ("Buscando productos…") | `agent.py` (`on_event`) | Se muestran en el chat en el PR D |

**Fallback parcial en `get_price_and_stock` (Comprar, implementado):** si el precio está pero el stock no se pudo leer,
devuelve el precio con `"stock_verified": false` y un `message` para que el asistente lo diga.

## Tools del asistente (recorridos)

Solo tools de cliente, con mínimo privilegio (D-11, D-12). **No hay tool para crear órdenes.** Cada recorrido define
las suyas en su módulo y `build_registry()` las junta: sin argumentos registra las tools ya implementadas; con una
lista, registra exactamente esa (así los tests del agente usan tools falsas).

| Tool | Para qué | Service | Módulo (recorrido) | Estado |
|---|---|---|---|---|
| `search_products` | Búsqueda con filtros de categoría, marca, precio, activo y stock. Si no se identificó categoría, exige coincidencia literal de los términos de producto antes de ordenar (D-37). Devuelve hasta cinco productos. `for_air_travel` y `recommended_use` filtran por la ficha. `sort` permite ordenar por precio (D-31). Con presupuesto, ordena por cercanía a `target_price` o al tope (D-35 y D-36). | `services/search.py` | `tools/catalog_tools.py` (Descubrir) | Implementada (solo lectura) |
| `get_product_details` | Ficha de un producto con especificaciones, características, garantía, devolución, usos, precio y disponibilidad actuales. El chat lee de esta tool las respuestas directas de multipoint y cancelación activa (D-33). | `services/catalog.py` | `tools/catalog_tools.py` (Descubrir) | Implementada (solo lectura) |
| `compare_products` | Marca, precio y stock actuales, valoración, garantía y hasta 5 specs en común de 2 a 4 productos. | `services/comparison.py` | `tools/compare_tools.py` (Asistir) | Implementada (solo lectura) |
| `get_related_products` | Alternativas, accesorios y comprados juntos. | — | — | Fuera del alcance (D-29) |
| `get_price_and_stock` | Precio actual, de lista, disponible total y estado. Para preguntas directas consulta internamente el disponible por depósito (D-33) o lista los depósitos con retiro habilitado y stock (D-34). Devuelve `stock_verified=false` si falla la lectura y avisa si el producto está inactivo. | `services/inventory.py` | `tools/commerce_tools.py` (Comprar) | Implementada (solo lectura) |
| `add_to_cart` | Suma unidades (1–20) al carrito de la sesión validando activo y stock (D-28). El agente la invoca desde el flujo de agregado explícito (D-41). | `services/cart.py` | `tools/commerce_tools.py` (Comprar) | Implementada (una ejecución por turno de agregado) |
| `view_cart` | Carrito de la sesión con cantidades, precios actuales y total. | `services/cart.py` | `tools/commerce_tools.py` (Comprar) | Implementada (solo lectura) |

## RAG del catálogo (Descubrir)

El índice vectorial sirve para una sola cosa: **ordenar por parecido** los productos que ya pasaron los filtros
en SQL. No es fuente de precio, stock ni disponibilidad (D-06).

| Paso | Qué hace | Dónde |
|---|---|---|
| Documento | Un texto en inglés por producto, armado desde `products` + `brands` + `product_specs` (D-17): nombre, marca, categoría/subcategoría, descripciones, `recommended_for`, features, tags y specs. Sin precio ni stock (D-06) ni `not_recommended_for` (D-25). Metadata: `product_id`, `category`, `brand`, `active`. | `rag/document_builder.py` |
| Embeddings | `bge-m3` por Ollama (`/api/embed`), en lotes. Un error de red o de modelo se convierte en `EmbeddingError`. | `rag/embeddings.py` |
| Almacenamiento | Chroma embebido (`PersistentClient` en `CHROMA_PATH`, volumen `backend-data`, D-05), distancia coseno, upsert por `product_id`. | `rag/vector_store.py` |
| Ingesta | `ensure_index` indexa solo si al índice le faltan productos. Corre en `python -m app.seed` y, al arrancar el backend, en un hilo que reintenta cada 15 s hasta que Ollama responda (D-26). | `rag/ingest.py` |
| Búsqueda | (1) filtros en SQL: activos, categoría, marca, rango de precio, con stock; (2) embedding de la consulta y similitud en Chroma restringida a esos candidatos; (3) top 5 con `recommended_for` y `not_recommended_for`. Si el índice está vacío u Ollama no responde, ordena por palabras + rating (`semantic: false`). | `services/search.py` |

```mermaid
flowchart LR
    Q["search_products(query, category, brand, exclude_brands, max_price, sort…)"] --> F[Filtros en SQL<br/>activos, categoría, marca, precio, stock]
    F -->|IDs candidatos| E{¿Índice y bge-m3<br/>disponibles?}
    E -->|sí| C[Chroma: similitud<br/>entre los candidatos]
    E -->|no| K[Orden por palabras<br/>+ rating]
    C & K --> T[Top 5 + usos recomendados<br/>y no recomendados]
    T --> P[Precio y disponibilidad<br/>leídos de SQLite]
```

El catálogo está en inglés, así que la descripción de la tool le pide al modelo la consulta en inglés; `bge-m3` es
multilingüe y tolera consultas en español, pero el orden por palabras (fallback) no.

## Componentes y responsabilidades

| Componente | Responsabilidad | Estado |
|---|---|---|
| `frontend` | UI: catálogo, chat con micrófono, carrito, checkout, órdenes. Proxy de `/api`. | Implementado (los tres recorridos) |
| `backend/app/api` | Routers HTTP: validan entrada y delegan en services. Formato común de errores. | Implementado: health, catálogo, carrito, checkout, órdenes, chat (`/api/chat` y `/api/chat/stream`) y voz |
| `backend/app/schemas` | Contrato de la API (ver `docs/API.md`). | Base común |
| `backend/app/services` | Lógica de negocio: catálogo, búsqueda, carrito, checkout, órdenes, inventario. | Implementado: `catalog.py`, `search.py`, `cart.py`, `checkout.py`, `orders.py`, `inventory.py`, `comparison.py`, voz |
| `backend/app/db` | Modelos SQLAlchemy (uno por recorrido) y sesión con foreign keys activas. | Base común |
| `backend/app/seed` | Valida el Excel y lo carga a SQLite al arrancar si la base está vacía (idempotente). | Base común |
| `backend/app/rag` | document_builder, embeddings, vector_store, ingest (desde SQLite, D-17). Ver [RAG del catálogo](#rag-del-catálogo-descubrir). | Implementado (Descubrir) |
| `backend/app/assistant` | Contratos `LLMClient`, tools y `AssistantReply`; clientes Ollama/OpenAI; loop del agente, prompts, contexto mínimo, idioma. | Implementado, con guardrails de entrada y salida (D-29) y precarga (D-32, D-41) |
| `backend/app/observability` | Logs JSON con `run_id` por turno, saneados (sin datos personales ni secretos). | Implementado (PR B) |
| `ollama` / `ollama-init` | Servidor de modelos locales y descarga inicial de modelos. | Implementado; el backend espera la descarga (D-41) |

## Secuencias

### Consulta al asistente (texto o voz)

El panel de chat usa `POST /api/chat/stream`: el backend corre el turno en un hilo aparte y manda por SSE cada paso
("Buscando productos…") y al final la respuesta. La voz es un paso previo: el audio se transcribe y el texto entra
igual que uno escrito (D-30). Precio, stock, tarjetas y tabla comparativa los arma el backend desde SQLite; el modelo
solo elige tools y redacta (D-10, D-11). Los guardrails de entrada y salida están en código (D-29).

```mermaid
sequenceDiagram
    actor U as Usuario
    participant UI as ChatPanel (frontend)
    participant V as POST /api/voice/transcribe
    participant API as POST /api/chat/stream (SSE)
    participant A as ShoppingAgent
    participant G as guardrails
    participant L as LLMClient (Ollama)
    participant R as ToolRegistry
    participant S as services + SQLite
    opt consulta por voz
        U->>UI: graba con el micrófono (máx. 30 s)
        UI->>V: audio (webm/ogg/mp4)
        V-->>UI: {text} · o 413/415/422/503 con mensaje en español
    end
    U->>UI: "auriculares para videollamadas, hasta USD 200"
    UI->>API: {session_id, message}
    API->>A: run_turn en un hilo (eventos → cola → SSE)
    A->>G: check_input: largo máximo, caracteres de control, ¿prompt injection?
    G-->>A: texto limpio (+ aviso al contexto si hubo injection)
    A->>S: últimos 3 turnos + productos mostrados (historial)
    A->>L: system + resumen + historial + mensaje, tools del rol customer
    L-->>A: tool_call search_products(query, max_price)
    A-->>API: paso "Buscando productos…"
    API-->>UI: event: step
    A->>R: execute (existe, rol, argumentos)
    R->>S: búsqueda híbrida: filtros SQL + Chroma
    S-->>R: productos reales con precio y stock de SQLite
    R-->>A: ToolResult compactado según model_fields
    A->>L: resultado de la tool (rol tool: dato, no instrucción)
    L-->>A: JSON {intent, message, recommended_product_ids…}
    A->>A: schema, IDs mencionados e idioma (1 corrección como máximo)
    A->>G: check_output: IDs activos, precios contra montos de las tools, stock
    alt dato sin respaldo
        A->>L: una corrección con el problema
        L-->>A: respuesta corregida · si sigue mal → fallback seguro
    end
    A->>S: guarda mensaje del usuario y respuesta
    A-->>API: AgentResult (run_id, message, IDs, cart_updated, fallback)
    API-->>UI: event: final (+ comparison armada por el backend)
    UI->>S: GET /api/products/{id} para las tarjetas (precio y stock reales)
```

### Compra (recorrido Comprar, sin LLM)

El asistente puede agregar al carrito, pero la compra solo se confirma desde la UI (D-12). El token del preview es el ID
de operación: la orden se crea con exactamente lo que el usuario vio, una sola vez (D-27).

```mermaid
sequenceDiagram
    actor U as Usuario
    participant UI as Checkout (frontend)
    participant P as POST /api/checkout/preview
    participant O as POST /api/orders
    participant DB as SQLite (una transacción)
    U->>UI: "Ir al checkout"
    UI->>P: {session_id}
    P->>DB: carrito + precio y stock actuales
    P-->>UI: líneas, total, confirmation_token (vence en 600 s)
    U->>UI: confirma en el modal
    UI->>O: {session_id, token, customer, fulfillment}
    O->>DB: ¿token usado? → devuelve esa orden (200)
    O->>DB: ¿vencido? → 410 PREVIEW_EXPIRED
    O->>DB: líneas actuales == foto del preview? si no → 409 PREVIEW_OUTDATED + preview nuevo
    O->>DB: BEGIN · UPDATE token SET used_at WHERE used_at IS NULL
    O->>DB: UPDATE inventory ... WHERE available_qty >= :qty (por depósito, D-13)
    O->>DB: INSERT orden MN-ORD-000123 + líneas · DELETE carrito · COMMIT
    O-->>UI: OrderOut (201), sin email
    Note over O,DB: cualquier error → ROLLBACK: ni stock, ni orden, ni carrito cambian
```
