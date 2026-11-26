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

## Harness del agente: pendientes acordados para el PR B

- **Retry en tools:** reintento con límite ante errores transitorios solo en tools de **solo lectura**
  (`search_products`, `get_product_details`, `get_price_and_stock`, `compare_products`, `get_related_products`).
  **Nunca** en tools que modifican estado (`add_to_cart`), para no duplicar el efecto.
- **Fallback parcial:** si `get_price_and_stock` obtiene el precio pero no el stock, devuelve el precio igual con el stock
  marcado como no verificado, y el asistente lo dice ("no pude verificar el stock, el precio es X").
- **IDs e idioma resueltos en código, no solo en el prompt** (pedido del equipo a partir de D-20):
  - el structured output exige IDs cuando hay recomendación: si `message` recomienda productos, `recommended_product_ids`
    no puede venir vacío (validación del schema); si no valida, se reintenta una vez pidiendo el formato y después fallback;
  - un guardrail detecta la respuesta en inglés cuando el usuario escribió en español y reintenta una vez;
  - se registra como decisión con `mercanova-decision-record`.
- **Deadline del turno:** el loop pasa a cada llamada `timeout_seconds = min(LLM_TIMEOUT_SECONDS, tiempo restante del turno)`,
  para que los reintentos del `RetryingLLMClient` no superen `AGENT_TIMEOUT_SECONDS`.

## Tools del asistente (planificado, recorridos)

Solo tools de cliente, con mínimo privilegio (D-11, D-12). **No hay tool para crear órdenes.** Cada recorrido define
las suyas en su módulo y `build_registry()` las junta.

| Tool | Para qué | Service | Módulo (recorrido) |
|---|---|---|---|
| `search_products` | Búsqueda híbrida: filtros SQL (categoría, precio, activo, stock) + similitud en Chroma. | `services/search.py` | `tools/catalog_tools.py` (Descubrir) |
| `get_product_details` | Ficha y specs de un producto. | `services/catalog.py` | `tools/catalog_tools.py` (Descubrir) |
| `compare_products` | Specs comunes, precio y stock actuales de 2 a 4 productos. | `services/catalog.py` | `tools/compare_tools.py` (Asistir) |
| `get_related_products` | Alternativas, accesorios y comprados juntos. | `services/catalog.py` | `tools/compare_tools.py` (Asistir) |
| `get_price_and_stock` | Precio y disponibilidad actuales desde SQLite. | `services/inventory.py` | `tools/commerce_tools.py` (Comprar) |
| `add_to_cart` | Agregar un producto validando stock. | `services/cart.py` | `tools/commerce_tools.py` (Comprar) |
| `view_cart` | Ver el carrito actual con totales. | `services/cart.py` | `tools/commerce_tools.py` (Comprar) |

## Componentes y responsabilidades

| Componente | Responsabilidad | Estado |
|---|---|---|
| `frontend` | UI: catálogo, chat con micrófono, carrito, checkout, órdenes. Proxy de `/api`. | Base común: `Layout`, rutas, `types.ts`, `session.ts`; pantallas (planificado) |
| `backend/app/api` | Routers HTTP: validan entrada y delegan en services. Formato común de errores. | Base común: `/api/health`, `errors.py`; routers (planificado) |
| `backend/app/schemas` | Contrato de la API (ver `docs/API.md`). | Base común |
| `backend/app/services` | Lógica de negocio: catálogo, búsqueda, carrito, checkout, órdenes, inventario. | `stock_rules.py`; resto (planificado) |
| `backend/app/db` | Modelos SQLAlchemy (uno por recorrido) y sesión con foreign keys activas. | Base común |
| `backend/app/seed` | Valida el Excel y lo carga a SQLite al arrancar si la base está vacía (idempotente). | Base común |
| `backend/app/rag` | document_builder, embeddings, vector_store, ingest (desde SQLite, D-17). | (planificado, Descubrir) |
| `backend/app/assistant` | Contratos `LLMClient`, tools y `AssistantReply`; loop, prompts y guardrails. | Contratos: base común; resto (planificado) |
| `backend/app/observability` | Logs JSON con `run_id` por turno. | (planificado, Asistir) |
| `ollama` / `ollama-init` | Servidor de modelos locales y descarga inicial de modelos. | Fase 0 |

## Secuencias

Los diagramas de secuencia de una consulta al asistente y de una compra se agregan en las fases 2 y 4,
cuando esos flujos existan.
