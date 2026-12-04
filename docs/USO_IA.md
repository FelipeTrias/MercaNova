# Uso de IA en el desarrollo

La letra pide citar las herramientas de IA utilizadas y el contexto de uso. Este registro se completa en cada fase.

## Herramientas

- **Claude Code** (Anthropic) como coding agent, guiado por `AGENTS.md` y las 5 Skills del equipo en
  `.claude/skills/mercanova-*`.

## Cómo lo usamos

- Le pasamos un prompt con la letra resumida, el stack decidido, los apuntes de clase y un plan en fases (0 a 6).
- Trabaja **una fase por vez**: implementa, corre los tests, hace commit y se detiene. El equipo revisa el diff,
  prueba la app y recién ahí autoriza la fase siguiente.
- Antes de empezar, el agente leyó la letra completa, inspeccionó el dataset y planteó dudas y desacuerdos. Las
  que aceptamos quedaron como decisiones en `docs/DECISIONES.md` (D-11, D-12 y D-13).
- Le pedimos investigar Skills externas populares (obra/superpowers, addyosmani/agent-skills, anthropics/skills).
  Decidimos **no** incorporarlas: la letra valora Skills propias del proyecto, y las genéricas suman texto que no
  aporta a MercaNova.

## Revisión y validación

- Revisión del diff de cada fase con la Skill `mercanova-code-review` y revisión de un compañero en el PR.
- Tests automáticos (`uv run pytest`, `npm test`) obligatorios en cada fase (Skill `mercanova-testing`).
- Prueba manual levantando la app con `docker compose up`.
- Trazabilidad de requerimientos y casos límite en `docs/REQUERIMIENTOS.md` y `docs/CASOS_LIMITE.md`.

## Registro por fase

| Fase | Qué generó el agente | Qué revisó / cambió el equipo |
|---|---|---|
| 0 — Esqueleto | Estructura de carpetas, AGENTS.md, CLAUDE.md, Docker Compose, `/api/health`, frontend base, docs iniciales. | Pidió renombrar las Skills con prefijo `mercanova-` y sumar `mercanova-run-evals` y `mercanova-decision-record`; aprobó D-11, D-12 y D-13; pidió agregar la matriz de trazabilidad y el documento de casos límite. Pidió la CI (D-14); el agente dejó un tag inexistente de `setup-uv` y la CI falló: se corrigió fijando la versión exacta. |
| Base común | Modelos SQLAlchemy (por recorrido), loader y seed del Excel, contrato de la API (`docs/API.md`, `app/schemas/`, `types.ts`), `DomainError`, interfaces `LLMClient` y `ToolRegistry`, `FakeLLM`, fábricas de test, estructura de rutas del frontend, decisiones D-15 a D-19. | El equipo reorganizó el trabajo por recorridos del usuario (D-15) y definió el reparto. _(completar: qué se revisó o cambió del contrato)_ |
| Asistir · PR A | `OllamaClient`, `OpenAIClient`, `RetryingLLMClient`, factory, `docker-compose.gpu.yml`, script de comparación de modelos y D-20. | Felipe definió los modelos a comparar (agregó `qwen2.5:3b` para ver si alcanza uno más chico), pidió medir en CPU y GPU y aprobó el cambio de contrato `latency_ms`. Al revisar las corridas se corrigieron métricas del script que daban falsos negativos (categoría opcional, argumentos sin validar, presupuesto tomado como precio). |
| Asistir · PR B | Loop del agente con stop conditions, fallback, historial, contexto mínimo por tool, logs JSON con `run_id`, eventos de progreso, `intent` + chequeo de IDs e idioma, medición antes/después en CPU, D-22 a D-24. | Felipe pidió resolver IDs e idioma en código (no solo en el prompt), contexto mínimo **por tool** (no una lista global de campos), medir antes/después en CPU, y la división B/D del progreso visible. La medición mostró que en CPU pesa la **salida** (~3 tokens/s): se agregó la fase "LISTO" y el tope de salida. En la revisión se detectó estado compartido entre turnos (`_last_candidate` en la instancia) y se movió al estado del turno. |
| Descubrir · PR #6 | `services/catalog.py` y endpoints del catálogo, módulo `rag/` (documentos desde SQLite, `bge-m3`, Chroma, indexación en segundo plano), búsqueda híbrida con fallback por palabras, tools `search_products` y `get_product_details`, 68 tests, D-25, D-26, sección RAG de ARQUITECTURA y 5 casos de Descubrir en `golden.yaml`. | Gonzalo dirigió el recorrido. El trabajo quedó partido en dos sesiones del agente (la primera se cortó por límite de uso) y Gonzalo retomó la segunda desde el resumen de la primera. El agente había marcado las dos decisiones nuevas con el mismo ID (D-25) y se separaron en D-25 y D-26. La revisión con `mercanova-code-review` (un subagente sin el contexto de quien escribió el código) encontró 3 problemas que los tests no cubrían: `min_price=inf` daba 500, los errores de Chroma rompían la búsqueda en vez de caer al orden por palabras, y un índice desactualizado respondía "no hay productos". Se corrigieron escribiendo primero el test que los reproducía. El tope de precio se puso en el service de Descubrir y no en `Money` (base común), para no cambiar el contrato fuera de un PR propio. Los casos del golden se escribieron con datos verificados contra el seed, no con ejemplos inventados. Gonzalo aprobó abrir el PR con los evals contra Ollama pendientes (no había Docker disponible) y pidió registrar este uso de IA. |
| Comprar · backend | Services `cart`, `checkout`, `orders`, `inventory`, router `api/commerce.py`, tools `get_price_and_stock`, `add_to_cart`, `view_cart`, 55 tests, D-27, D-28, secuencia de compra y 5 casos de Comprar en `golden.yaml`. | Gonzalo tomó Comprar porque nadie lo había empezado y lo delegó a una sesión del agente apilada sobre el PR #6 (que trae `default_tools()`). Se verificó que los tests de transacción fallan si se sacan el rollback o el reclamo del token. Los casos del golden usan IDs y precios verificados contra el seed. Las páginas de carrito y checkout van en un PR aparte; los evals contra Ollama quedaron pendientes (Ollama no corría en esa máquina). |
