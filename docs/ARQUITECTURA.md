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
