# Decisiones de diseño

Una entrada por decisión con impacto real, con el formato de la letra (sección 12).
Las entradas se agregan a medida que avanzan las fases; si una decisión cambia, se actualiza acá con la fecha.

---

## D-01 · Backend y frontend separados en un único repositorio

- **Problema:** la letra exige frontend, backend, persistencia e IA integrados y reproducibles con Docker.
- **Alternativas:** (a) monolito con plantillas server-side; (b) dos repositorios; (c) un repositorio con
  `backend/` y `frontend/`.
- **Decisión:** (c).
- **Justificación:** un solo `git clone` + `docker compose up` levanta todo (RNF-07). El frontend es una SPA que
  consume la misma API que usan las tools del asistente, así que la lógica de negocio no se duplica.
- **Trade-offs:** dos toolchains (uv y npm) en el mismo repo; lo compensamos con instrucciones claras en el README.

## D-02 · FastAPI + SQLAlchemy + SQLite

- **Problema:** persistir catálogo, inventario, carrito y órdenes de forma consistente entre reinicios.
- **Alternativas:** PostgreSQL en otro contenedor; archivos JSON; SQLite.
- **Decisión:** SQLite (archivo en el volumen `backend-data`) con SQLAlchemy; FastAPI + Pydantic para la API.
- **Justificación:** un prototipo de un solo usuario no necesita un servidor de base; SQLite tiene transacciones
  ACID, que es lo que importa para descontar stock y crear órdenes de forma atómica. FastAPI valida con Pydantic,
  el mismo mecanismo que usamos para los argumentos de las tools.
- **Trade-offs:** SQLite serializa las escrituras; con muchos usuarios concurrentes habría que migrar a PostgreSQL
  (SQLAlchemy lo hace casi transparente).

## D-03 · LLM local con Ollama por defecto, detrás de una interfaz `LLMClient`

- **Problema:** el asistente necesita un modelo con tool calling que hable español, y el docente tiene que poder
  correrlo sin gastar en API keys.
- **Alternativas:** solo OpenAI; solo Ollama; interfaz con ambos.
- **Decisión:** `LLM_PROVIDER=ollama` con `qwen2.5:7b` por defecto, e implementación alternativa de OpenAI.
- **Justificación:** cero costo y cero secretos para correr la app; qwen2.5 soporta tool calling y es bueno en
  español. La interfaz permite comparar proveedores en las evals sin tocar el agente.
- **Trade-offs:** en CPU un 7B es lento (decenas de segundos por turno con varias tools) y elige tools peor que un
  modelo grande. Lo mitigamos con pocas tools bien descritas y validación estricta en código.

## D-04 · Harness del agente propio, sin LangChain ni frameworks de agentes

- **Problema:** hay que controlar qué tools llama el modelo, con qué argumentos, cuántas veces y qué pasa si falla.
- **Alternativas:** LangChain / LlamaIndex / frameworks de agentes; loop propio sobre el cliente del LLM.
- **Decisión:** loop propio en `app/assistant/agent.py`.
- **Justificación:** el harness (validación de tools, permisos, retry, fallback, stop conditions, logs) es justamente
  lo que se evalúa; escrito por nosotros lo podemos explicar línea por línea. Sigue la línea de la demo de clase.
- **Trade-offs:** más código propio a mantener y testear.

## D-05 · Chroma embebido dentro del backend

- **Problema:** dónde guardar los embeddings del catálogo para la búsqueda semántica.
- **Alternativas:** Chroma como servicio aparte; pgvector; Chroma embebido (`PersistentClient`).
- **Decisión:** Chroma embebido, persistido en el volumen `backend-data`.
- **Justificación:** 360 documentos no justifican un servicio más; es lo mismo que se usó en la demo de clase.
- **Trade-offs:** el índice queda acoplado al proceso del backend; para escalar habría que separarlo.

## D-06 · El índice vectorial no guarda precio ni stock

- **Problema:** RF-07 / RF-18 exigen que precio y disponibilidad salgan del estado actual de la app.
- **Alternativas:** guardar precio en la metadata del índice (como la demo de clase); guardar solo contenido estático.
- **Decisión:** el índice lleva solo contenido estático (nombre, categoría, marca, descripción, usos, features,
  specs). Precio y stock se consultan siempre por tool contra SQLite.
- **Justificación:** el precio y el stock cambian con cada compra; si estuvieran en el índice quedarían
  desactualizados y el modelo podría citarlos. Es una diferencia deliberada con la demo.
- **Trade-offs:** el filtro por precio de la búsqueda híbrida se resuelve en SQL y no dentro de Chroma.

## D-07 · Dependencias de Python con uv

- **Problema:** builds reproducibles del backend en Docker y en las máquinas del equipo.
- **Alternativas:** `pip` + `requirements.txt`; Poetry; uv.
- **Decisión:** uv con `pyproject.toml` + `uv.lock`.
- **Justificación:** el lockfile fija versiones exactas (RNF-07) y uv instala y gestiona Python 3.12 sin
  instalación previa.
- **Trade-offs:** una herramienta más para quien no la conoce; el README indica los comandos.

## D-08 · Frontend servido por nginx con proxy de `/api`

- **Problema:** servir la SPA y comunicarla con la API sin problemas de CORS.
- **Alternativas:** CORS abierto en FastAPI; servir el build desde FastAPI; nginx con proxy.
- **Decisión:** nginx sirve el build de Vite y hace proxy de `/api` al backend (en desarrollo, lo hace Vite).
- **Justificación:** mismo origen en el navegador, sin CORS; el frontend usa rutas relativas (`/api/...`).
- **Trade-offs:** un contenedor más.

## D-09 · `ollama-init` descarga los modelos; el backend solo espera a que Ollama esté vivo (fase 0)

- **Problema:** los modelos pesan ~6 GB y no conviene meterlos en una imagen ni descargarlos en cada arranque.
- **Alternativas:** imagen propia con los modelos; descarga desde el backend; servicio `ollama-init`.
- **Decisión:** `ollama-init` hace `ollama pull` contra el servicio `ollama`, y los modelos quedan en el volumen
  `ollama-models`. En la fase 0 el backend depende solo de que Ollama esté sano.
- **Justificación:** la descarga ocurre una sola vez y es visible en los logs. El esqueleto levanta sin esperar
  la descarga.
- **Trade-offs:** en la fase 4, cuando el backend construya el índice al arrancar, revisaremos si debe esperar a
  `ollama-init` (`service_completed_successfully`) o reintentar.
