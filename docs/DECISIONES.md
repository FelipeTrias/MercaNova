# Decisiones de diseño

Una entrada por decisión con impacto real, con el formato de la letra (sección 12).
Las entradas se agregan con la Skill `mercanova-decision-record`. Una decisión reemplazada no se borra: se marca
como "Reemplazada por D-NN" y la nueva explica qué cambió.

---

## D-01 · Backend y frontend separados en un único repositorio

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** la letra exige frontend, backend, persistencia e IA integrados y reproducibles con Docker.
- **Alternativas:** (a) monolito con plantillas server-side; (b) dos repositorios; (c) un repositorio con
  `backend/` y `frontend/`.
- **Decisión:** (c).
- **Justificación:** un solo `git clone` + `docker compose up` levanta todo (RNF-07). El frontend es una SPA que
  consume la misma API que usan las tools del asistente, así que la lógica de negocio no se duplica.
- **Trade-offs:** dos toolchains (uv y npm) en el mismo repo; lo compensamos con instrucciones claras en el README.

## D-02 · FastAPI + SQLAlchemy + SQLite

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** persistir catálogo, inventario, carrito y órdenes de forma consistente entre reinicios.
- **Alternativas:** PostgreSQL en otro contenedor; archivos JSON; SQLite.
- **Decisión:** SQLite (archivo en el volumen `backend-data`) con SQLAlchemy; FastAPI + Pydantic para la API.
- **Justificación:** un prototipo de un solo usuario no necesita un servidor de base; SQLite tiene transacciones
  ACID, que es lo que importa para descontar stock y crear órdenes de forma atómica. FastAPI valida con Pydantic,
  el mismo mecanismo que usamos para los argumentos de las tools.
- **Trade-offs:** SQLite serializa las escrituras; con muchos usuarios concurrentes habría que migrar a PostgreSQL
  (SQLAlchemy lo hace casi transparente).

## D-03 · LLM local con Ollama por defecto, detrás de una interfaz `LLMClient`

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** el asistente necesita un modelo con tool calling que hable español, y el docente tiene que poder
  correrlo sin gastar en API keys.
- **Alternativas:** solo OpenAI; solo Ollama; interfaz con ambos.
- **Decisión:** `LLM_PROVIDER=ollama` con `qwen2.5:7b` por defecto, e implementación alternativa de OpenAI.
- **Justificación:** cero costo y cero secretos para correr la app; qwen2.5 soporta tool calling y es bueno en
  español. La interfaz permite comparar proveedores en las evals sin tocar el agente.
- **Trade-offs:** en CPU un 7B es lento (decenas de segundos por turno con varias tools) y elige tools peor que un
  modelo grande. Lo mitigamos con pocas tools bien descritas y validación estricta en código.

## D-04 · Harness del agente propio, sin LangChain ni frameworks de agentes

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** hay que controlar qué tools llama el modelo, con qué argumentos, cuántas veces y qué pasa si falla.
- **Alternativas:** LangChain / LlamaIndex / frameworks de agentes; loop propio sobre el cliente del LLM.
- **Decisión:** loop propio en `app/assistant/agent.py`.
- **Justificación:** el harness (validación de tools, permisos, retry, fallback, stop conditions, logs) es justamente
  lo que se evalúa; escrito por nosotros lo podemos explicar línea por línea. Sigue la línea de la demo de clase.
- **Trade-offs:** más código propio a mantener y testear.

## D-05 · Chroma embebido dentro del backend

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** dónde guardar los embeddings del catálogo para la búsqueda semántica.
- **Alternativas:** Chroma como servicio aparte; pgvector; Chroma embebido (`PersistentClient`).
- **Decisión:** Chroma embebido, persistido en el volumen `backend-data`.
- **Justificación:** 360 documentos no justifican un servicio más; es lo mismo que se usó en la demo de clase.
- **Trade-offs:** el índice queda acoplado al proceso del backend; para escalar habría que separarlo.

## D-06 · El índice vectorial no guarda precio ni stock

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** RF-07 / RF-18 exigen que precio y disponibilidad salgan del estado actual de la app.
- **Alternativas:** guardar precio en la metadata del índice (como la demo de clase); guardar solo contenido estático.
- **Decisión:** el índice lleva solo contenido estático (nombre, categoría, marca, descripción, usos, features,
  specs). Precio y stock se consultan siempre por tool contra SQLite.
- **Justificación:** el precio y el stock cambian con cada compra; si estuvieran en el índice quedarían
  desactualizados y el modelo podría citarlos. Es una diferencia deliberada con la demo.
- **Trade-offs:** el filtro por precio de la búsqueda híbrida se resuelve en SQL y no dentro de Chroma.

## D-07 · Dependencias de Python con uv

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** builds reproducibles del backend en Docker y en las máquinas del equipo.
- **Alternativas:** `pip` + `requirements.txt`; Poetry; uv.
- **Decisión:** uv con `pyproject.toml` + `uv.lock`.
- **Justificación:** el lockfile fija versiones exactas (RNF-07) y uv instala y gestiona Python 3.12 sin
  instalación previa.
- **Trade-offs:** una herramienta más para quien no la conoce; el README indica los comandos.

## D-08 · Frontend servido por nginx con proxy de `/api`

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** servir la SPA y comunicarla con la API sin problemas de CORS.
- **Alternativas:** CORS abierto en FastAPI; servir el build desde FastAPI; nginx con proxy.
- **Decisión:** nginx sirve el build de Vite y hace proxy de `/api` al backend (en desarrollo, lo hace Vite).
- **Justificación:** mismo origen en el navegador, sin CORS; el frontend usa rutas relativas (`/api/...`).
- **Trade-offs:** un contenedor más.

## D-09 · `ollama-init` descarga los modelos; el backend solo espera a que Ollama esté vivo (fase 0)

- **Fecha:** 2026-11-25 · **Estado:** Vigente
- **Problema:** los modelos pesan ~6 GB y no conviene meterlos en una imagen ni descargarlos en cada arranque.
- **Alternativas:** imagen propia con los modelos; descarga desde el backend; servicio `ollama-init`.
- **Decisión:** `ollama-init` hace `ollama pull` contra el servicio `ollama`, y los modelos quedan en el volumen
  `ollama-models`. En la fase 0 el backend depende solo de que Ollama esté sano.
- **Justificación:** la descarga ocurre una sola vez y es visible en los logs. El esqueleto levanta sin esperar
  la descarga.
- **Trade-offs:** en la fase 4, cuando el backend construya el índice al arrancar, revisaremos si debe esperar a
  `ollama-init` (`service_completed_successfully`) o reintentar.

## D-10 · Un solo agente para el chat; el resto son workflows determinísticos

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RF-02 a RF-07, RF-12, `backend/app/assistant/`, `backend/app/services/`
- **Problema:** la letra pide comportamiento multi-paso y prohíbe "un único prompt genérico", pero en clase se
  insistió en no usar un agente donde alcanza con un workflow. Hay que decidir qué partes resuelve el modelo.
- **Alternativas:** (a) pipeline fijo RAG → tool → respuesta; (b) varios agentes especializados (búsqueda,
  carrito, checkout); (c) un único agente con tools para el chat y workflows en código para todo lo demás.
- **Decisión:** (c). El asistente del chat es el único agente: interpreta la necesidad y decide si buscar, pedir
  una aclaración, comparar, consultar precio y stock, recomendar o agregar al carrito. Catálogo, carrito desde la
  UI, checkout, confirmación, creación de la orden, descuento de stock e historial son workflows determinísticos
  en `services/`, sin LLM.
- **Justificación:** solo el chat necesita interpretar lenguaje natural y elegir el siguiente paso; el resto son
  reglas fijas que se testean con unit tests. Un pipeline fijo (a) no puede pedir aclaraciones ni comparar cuando
  corresponde; multi-agente (b) está fuera de alcance según la letra. Principio rector: "el modelo propone, el
  software controla y ejecuta".
- **Trade-offs:** el agente depende de que un modelo de 7B elija bien las tools; lo acotamos con pocas tools
  (D-11, D-12), validación en el backend y evals. Las tareas que no son del chat no aprovechan el LLM.

## D-11 · Una sola tool `get_price_and_stock` en lugar de `get_price` y `get_stock`

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RF-07, RF-18, `backend/app/assistant/tools.py`
- **Problema:** antes de afirmar precio o disponibilidad, el asistente tiene que leer el estado actual de la base.
  Con dos tools separadas, el modelo puede consultar una y afirmar la otra de memoria.
- **Alternativas:** (a) `get_price` y `get_stock` separadas; (b) una tool `get_price_and_stock(product_id)` que
  devuelve precio actual, precio de lista, descuento, disponible total y estado por depósito.
- **Decisión:** (b).
- **Justificación:** casi toda pregunta de compra necesita las dos cosas; una sola llamada elimina el caso "precio
  consultado, stock inventado", baja la cantidad de pasos del loop (latencia en CPU) y reduce las tools entre las
  que elige un modelo de 7B, lo que mejora la tool accuracy.
- **Trade-offs:** el resultado es un poco más largo (más tokens) cuando solo interesa uno de los dos datos.

## D-12 · Mínimo privilegio en el carrito: el asistente solo tiene `add_to_cart` y `view_cart`

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RF-09, RF-12, `backend/app/assistant/tools.py`
- **Problema:** qué acciones sobre el carrito puede ejecutar el modelo por su cuenta.
- **Alternativas:** (a) todas las operaciones (`add`, `update`, `remove`, `view`); (b) solo `add_to_cart` y
  `view_cart`; (c) ninguna, el carrito solo desde la UI.
- **Decisión:** (b). Modificar cantidades y quitar ítems se hace desde la UI del carrito. Crear órdenes nunca es
  una tool.
- **Justificación:** principio de mínimo privilegio: el asistente tiene lo necesario para ayudar a comprar
  ("agregalo al carrito") y nada que pueda borrar o cambiar lo que el usuario ya decidió por un error de
  interpretación. Además son dos tools menos para el modelo. (c) haría que el chat no pueda completar el flujo.
- **Trade-offs:** el usuario no puede decir "sacá el mouse del carrito" en el chat; el asistente le indica que lo
  haga desde el carrito.

## D-13 · La compra descuenta `on_hand_qty` y `available_qty` juntos, repartido entre depósitos

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RF-10, RF-15, `backend/app/services/inventory.py`, `docs/MODELO_DATOS.md`
- **Problema:** el dataset tiene stock en 5 depósitos por producto, y en las 1800 filas se cumple
  `available_qty = on_hand_qty - reserved_qty`. La compra tiene que dejar ese estado coherente.
- **Alternativas:** (a) descontar solo `available_qty`; (b) descontar `on_hand_qty` y `available_qty` juntos y
  dejar `reserved_qty` igual; (c) un stock único por producto, ignorando los depósitos.
- **Decisión:** (b). Si la orden es con retiro, se descuenta primero del depósito elegido y el resto de los demás;
  si es con envío, de los depósitos con más disponible primero. Cada descuento es un UPDATE condicional
  (`WHERE available_qty >= :qty`) dentro de la transacción de la orden. `inventory_status` se recalcula.
- **Justificación:** (a) rompe el invariante del dataset (quedaría más físico que disponible + reservado); (c)
  pierde información real del dataset que sirve para el retiro en depósito. El UPDATE condicional evita stock
  negativo aunque haya dos compras simultáneas.
- **Trade-offs:** la regla de reparto es una simplificación (no modela costos de envío ni cercanía); queda
  documentada y testeada.

## D-14 · CI con GitHub Actions para unit tests; los evals contra el LLM quedan manuales

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RNF-05, `.github/workflows/ci.yml`, Skills `mercanova-testing` y `mercanova-run-evals`
- **Problema:** somos 3 trabajando en paralelo con coding agents; sin verificación automática se puede mergear a
  `main` código con tests rotos. Además hay que decidir dónde corren los evals, que necesitan un LLM real.
- **Alternativas:** (a) sin CI, tests solo locales; (b) CI con unit tests (pytest con `FakeLLM`, Vitest, lint y
  build) y evals manuales; (c) CI que además levanta Ollama y corre el golden dataset.
- **Decisión:** (b). GitHub Actions corre en cada PR a `main` (y en cada push a `main`, para el badge) dos jobs:
  backend (`uv sync --frozen` + `uv run pytest`) y frontend (`npm ci`, lint, `npm test`, `npm run build`). Los
  evals se corren a mano con `mercanova-run-evals` y sus resultados se registran en
  `docs/EVALS_Y_OBSERVABILIDAD.md`.
- **Justificación:** los unit tests son determinísticos, rápidos y no necesitan red, así que son ideales para CI y
  dan evidencia de testing para la entrega. Los evals con un 7B en CPU tardan minutos, necesitan descargar ~6 GB
  de modelos y no son determinísticos: en CI serían lentos y darían falsos rojos. En el job de backend,
  `OLLAMA_BASE_URL` apunta a un puerto cerrado para que un test que llame al LLM por error falle enseguida.
- **Trade-offs:** una regresión de comportamiento del modelo no la detecta la CI; depende de que el equipo corra
  los evals después de tocar prompt, tools, loop, guardrails o modelo (lo pide la Skill y el checklist de review).
  Como el repo es privado, el badge solo lo ven quienes tienen acceso.
