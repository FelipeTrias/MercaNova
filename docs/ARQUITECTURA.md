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

## Tools del asistente (planificado, fase 4)

Solo tools de cliente, con mínimo privilegio (D-11, D-12). **No hay tool para crear órdenes.**

| Tool | Para qué | Service |
|---|---|---|
| `search_products` | Búsqueda híbrida: filtros SQL (categoría, precio, activo, stock) + similitud en Chroma. | `services/search.py` |
| `get_product_details` | Ficha y specs de un producto. | `services/catalog.py` |
| `get_price_and_stock` | Precio y disponibilidad actuales desde SQLite. | `services/catalog.py`, `services/inventory.py` |
| `compare_products` | Specs comunes, precio y stock actuales de 2 a 4 productos. | `services/catalog.py` |
| `get_related_products` | Alternativas, accesorios y comprados juntos. | `services/catalog.py` |
| `add_to_cart` | Agregar un producto validando stock. | `services/cart.py` |
| `view_cart` | Ver el carrito actual con totales. | `services/cart.py` |

## Componentes y responsabilidades

| Componente | Responsabilidad | Estado |
|---|---|---|
| `frontend` | UI: catálogo, chat con micrófono, carrito, checkout, órdenes. Proxy de `/api`. | Fase 0: pantalla de estado |
| `backend/app/api` | Routers HTTP: validan entrada y delegan en services. | Fase 0: `/api/health` |
| `backend/app/services` | Lógica de negocio: catálogo, búsqueda, carrito, checkout, órdenes, inventario. | (planificado) |
| `backend/app/db` | Modelos SQLAlchemy y sesión. | (planificado) |
| `backend/app/seed` | Importa el Excel a SQLite si la base está vacía (idempotente). | (planificado) |
| `backend/app/rag` | loader, document_builder, embeddings, vector_store, ingest. | (planificado) |
| `backend/app/assistant` | Cliente LLM, tools, loop del agente, prompts, structured output, guardrails. | (planificado) |
| `backend/app/observability` | Logs JSON con `run_id` por turno. | (planificado) |
| `ollama` / `ollama-init` | Servidor de modelos locales y descarga inicial de modelos. | Fase 0 |

## Secuencias

Los diagramas de secuencia de una consulta al asistente y de una compra se agregan en las fases 2 y 4,
cuando esos flujos existan.
