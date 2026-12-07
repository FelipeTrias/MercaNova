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
- **Ajuste (D-41):** en el chat, `add_to_cart` se ejecuta desde el flujo que verifica el pedido explícito del usuario. El modelo puede consultar con `view_cart`.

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

## D-15 · Trabajo por recorridos del usuario (vertical slices) con una base común de contratos

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** `AGENTS.md` §10, `docs/API.md`, plan de fases 1 a 6
- **Problema:** el plan original iba por capas (fase 1 datos, fase 2 compra, fase 3 frontend, fase 4 IA…). Con 3
  integrantes eso deja a cada uno en una capa: nadie toca backend, IA y frontend a la vez, y la IA llega recién al
  final. En la defensa los tres tienen que poder explicar todo.
- **Alternativas:** (a) seguir por capas y fases secuenciales; (b) repartir por capas en paralelo (uno backend, uno
  IA, uno frontend); (c) repartir por recorridos del usuario (Descubrir, Asistir, Comprar), cada uno de punta a punta,
  después de fijar una base común.
- **Decisión:** (c). Primero la **base común** (26 y 27/11): modelos y seed (ex Fase 1), contrato de la API
  (`docs/API.md` + `app/schemas/` + `frontend/src/api/types.ts`), interfaz de tools (`ToolSpec`/`ToolRegistry`,
  testeable con `FakeLLM` sin el loop), interfaz `LLMClient` y estructura de rutas del frontend. Después, del 28/11
  al 3/12, tres recorridos en paralelo en ramas `feat/<recorrido>-...`, con revisión cruzada rotativa
  (Descubrir revisa Asistir, Asistir revisa Comprar, Comprar revisa Descubrir). Cierre conjunto el 4 y 5/12
  (integración, casos límite, clone limpio con Docker) y entrega el 6 a 8/12.
- **Justificación:** cada recorrido entrega valor visible de punta a punta y se puede probar solo; los contratos
  fijados al principio permiten avanzar sin esperar a los otros. Los archivos están separados por recorrido
  (modelos, schemas, módulos de tools, páginas) para minimizar conflictos de merge. La revisión rotativa hace que los
  tres lean todo el código.
- **Trade-offs:** si un contrato estaba mal pensado, cambiarlo afecta a otro recorrido: se cambia en un PR chico que
  actualiza `docs/API.md` y `types.ts` y se avisa. El recorrido Asistir depende de las tools de los otros dos para
  sus pruebas de punta a punta; mientras tanto usa `FakeLLM` y tools de prueba.

## D-16 · Dinero en centavos enteros; la API expone USD con dos decimales

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RF-09, RF-11, RF-14, `app/services/stock_rules.py`, tabla `prices`
- **Problema:** sumar precios con `float` acumula errores de redondeo (0.1 + 0.2 ≠ 0.3) en totales y órdenes.
- **Alternativas:** (a) `float` en todos lados; (b) `Numeric`/`Decimal` en SQLite; (c) enteros en centavos en la
  base y en los cálculos, USD solo al exponer.
- **Decisión:** (c). `prices`, `orders` y `order_items` guardan `*_cents`; `to_cents` y `from_cents` convierten en
  el borde (seed y schemas de respuesta).
- **Justificación:** SQLite no tiene un tipo decimal nativo (SQLAlchemy avisa y lo guarda como float); con enteros
  las sumas son exactas y las comparaciones de "¿cambió el precio?" son por igualdad.
- **Trade-offs:** hay que acordarse de convertir en el borde; los helpers y los tests de `to_cents` lo cubren.

## D-17 · El Excel se carga una sola vez a SQLite; el índice RAG se construye desde SQLite

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RF-01, RF-07, `app/seed/loader.py`, `app/rag/`
- **Problema:** en la demo de clase el loader del RAG lee el Excel directamente. Nosotros tenemos además una base
  operacional: si el RAG y la base leen el Excel por separado, pueden quedar desalineados.
- **Alternativas:** (a) el RAG lee el Excel y la base también; (b) el Excel entra una sola vez (seed) y todo lo
  demás, incluido el índice, lee de SQLite.
- **Decisión:** (b). `app/seed/loader.py` es la única puerta de entrada del Excel, con todas las validaciones del
  estilo de la demo (hojas, columnas requeridas, filas con número de fila, duplicados, referencias e invariante de
  stock). El recorrido Descubrir construye los documentos del índice a partir de las tablas `products` y
  `product_specs`.
- **Justificación:** una sola fuente de verdad; el índice siempre tiene exactamente los productos de la base.
- **Trade-offs:** el módulo `rag/loader.py` de la demo pasa a ser `seed/loader.py`; lo explicamos en la defensa.

## D-18 · Esquema creado con `create_all`, sin migraciones

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** `app/db/session.py`, RNF-07
- **Problema:** cómo crear y evolucionar el esquema de SQLite.
- **Alternativas:** (a) Alembic con migraciones versionadas; (b) `Base.metadata.create_all` al arrancar.
- **Decisión:** (b). Si el esquema cambia durante el desarrollo, se recrea la base con
  `uv run python -m app.seed --reset` o `docker compose down -v`.
- **Justificación:** es un prototipo sin datos productivos que preservar; el seed reconstruye todo en segundos.
- **Trade-offs:** cambiar el esquema borra órdenes y carritos de prueba. Para producción haría falta Alembic.

## D-19 · Jerarquía común de errores de dominio para la API y las tools

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RF-17, RNF-04, `app/errors.py`, `app/api/errors.py`, `app/assistant/tools/base.py`
- **Problema:** el mismo error de negocio ("solo hay 2 unidades") tiene que llegar bien al usuario por la UI y al
  modelo como tool result, sin que cada recorrido invente su formato.
- **Alternativas:** (a) cada router arma su `HTTPException` y cada tool su dict de error; (b) una excepción base
  `DomainError` con `code`, `status_code` y `data`, y dos traductores comunes.
- **Decisión:** (b). Los services lanzan subclases de `DomainError` (una por módulo, como en la demo); el handler de
  FastAPI la convierte en `{detail, code, data}` y `ToolRegistry.execute` en `{"error", "code"}` para el modelo.
  Los errores inesperados dan 500 genérico o `TOOL_INTERNAL_ERROR`, sin filtrar detalles internos.
- **Justificación:** un solo lugar decide el formato; el frontend puede reaccionar por `code` y el modelo recibe el
  mismo mensaje en español que vería el usuario.
- **Trade-offs:** los services quedan acoplados a una jerarquía común (`app/errors.py`), aceptable para este tamaño.

## D-20 · Modelo del asistente: `qwen2.5:7b` local, detrás de un `LLMClient` intercambiable

- **Fecha:** 2026-11-25 · **Estado:** Vigente · **Relacionado:** RF-03, RF-07, RF-18, D-03, `app/assistant/llm_client.py`, `llm_ollama.py`, `llm_openai.py`, `backend/tests/evals/compare_models.py`
- **Problema:** elegir el LLM del asistente con el criterio de **"modelo suficientemente bueno al menor costo"**: tiene que
  elegir bien las tools, armar argumentos válidos, respetar las reglas (no salirse de tema, no inventar), devolver el
  structured output y escribir en español; y correr gratis y local en la máquina del docente, que probablemente no tiene GPU.
- **Alternativas:** (a) `qwen2.5:7b`; (b) `qwen2.5:3b` (la mitad de tamaño: ¿alcanza con un modelo más chico?);
  (c) `llama3.1:8b` (otra familia de tamaño similar); (d) un modelo de API (OpenAI), con costo por token y API key.
- **Decisión:** (a) `qwen2.5:7b` por defecto (`LLM_MODEL`), con `num_ctx` de 8192 y temperatura 0. La interfaz
  `LLMClient` con dos implementaciones (Ollama y OpenAI) y la factory `create_llm_client` permiten cambiar de modelo o de
  proveedor por `.env` sin tocar el agente: **no dependemos de un solo proveedor** (si Ollama no corre en una máquina, o
  si hiciera falta más calidad, se pasa a `LLM_PROVIDER=openai`).
- **Justificación (medición):** `uv run python -m tests.evals.compare_models` corre el `OllamaClient` real con dos tools
  falsas que siguen el contrato (`ToolSpec`) y 5 casos × 2 repeticiones: necesidad con presupuesto, precio de un ID,
  fuera de tema, negación de marca y respuesta final estructurada con datos de una tool. Hardware: AMD Ryzen 7 7700X
  (Docker con 8 CPU y 16 GB) y NVIDIA RTX 5060 Ti 16 GB. Resultados del 2026-11-25:

  | Modelo | Tool correcta | Args correctos | Structured válido / sin inventar / IDs coherentes | Español | Latencia CPU prom. / máx. | Latencia GPU prom. / máx. |
  |---|---|---|---|---|---|---|
  | **qwen2.5:7b** | **100 %** | **100 %** | **100 / 100 / 100 %** | **100 %** | 8.7 s / 21.6 s | 0.85 s / 2.2 s |
  | qwen2.5:3b | 100 % | 75 % (CPU), 50 % (GPU) | 100 / 100 / 100 % | 100 % | 4.6 s / 9.1 s | 0.43 s / 0.9 s |
  | llama3.1:8b | 75 % | 50 % (CPU), 25 % (GPU) | 100 / 100 / 100 % | 50 % | 7.4 s / 17.7 s | 0.73 s / 1.6 s |

  - `qwen2.5:7b` no tuvo ninguna falla en CPU ni en GPU; rechaza lo fuera de tema ("soy asistente de compras en MercaNova").
  - `qwen2.5:3b` es el doble de rápido pero **no alcanza**: ante "contame un chiste" cuenta el chiste (ignora la regla de
    quedarse en tema) y en GPU inventó la categoría "Periféricos de teclado y mouse" y escribió el `query` en español.
  - `llama3.1:8b` inventa categorías ("Electronics", "mouse") y llama a `search_products` ante un saludo.
  - El más chico que cumple todo es el 7b: es el "suficientemente bueno al menor costo". En CPU un turno con 2 o 3 llamadas
    ronda 20–30 s, aceptable para un prototipo; con GPU (`docker-compose.gpu.yml`) baja a 2–3 s.
- **Aprendizajes que van al PR B (prompt y harness):** en una primera corrida sin instrucciones explícitas para el paso
  final, **los tres modelos dejaron vacío `recommended_product_ids`** aunque recomendaban productos en el texto, y los qwen
  escribieron `message` **en inglés** (los arrastra el catálogo en inglés). Con instrucciones explícitas en el prompt
  ("`message` en el idioma del usuario", "los IDs de todos los productos que recomendás") se corrigió en los tres. Además:
  - ningún modelo completó `category` por su cuenta → la búsqueda no puede depender de que la categoría venga;
  - las categorías inventadas las rechaza la validación del registro de tools → el error vuelve al modelo (D-19);
  - con temperatura 0 igual hubo diferencias entre CPU y GPU → las evals se corren con repeticiones.
- **Trade-offs:** en CPU el 7b es ~2× más lento que el 3b y ocupa ~5 GB de RAM con contexto de 8k. Es una prueba chica
  (10 llamadas por modelo), no el golden dataset: el PR F la amplía. OpenAI quedó implementado y testeado solo con HTTP
  simulado (no hay API key en el equipo).

## D-21 · Timeouts del turno (150 s) y por llamada (60 s) medidos en CPU, y modelo en memoria 30 min

- **Fecha:** 2026-11-25 · **Estado:** Vigente (el tiempo en memoria pasó a 24 h en D-32) (actualizada el 2026-11-26) · **Relacionado:** D-20, `AGENT_TIMEOUT_SECONDS`, `LLM_TIMEOUT_SECONDS`, `OLLAMA_KEEP_ALIVE`, `docker-compose.yml`, `frontend/nginx.conf`
- **Actualización 2026-11-26 (PR B) — valores finales: `AGENT_TIMEOUT_SECONDS=150` y `LLM_TIMEOUT_SECONDS=60`.** Con el loop
  real (D-22) el turno tiene 3 llamadas (tools, "LISTO", respuesta final estructurada). Medición final en CPU, 6 turnos en
  caliente: **promedio 40.2 s, peor 53.1 s, llamada individual más lenta 36.5 s, 6/6 terminados**. Cuentas:
  - por llamada: 36.5 s medido → **60 s** (1.6× de margen);
  - por turno: peor caso en caliente 53 s + arranque en frío ~25 s + una corrección ~36 s ≈ 115 s → **150 s** (~30 % de
    margen). nginx (`proxy_read_timeout 180s`) sigue por encima.
  - Historia: con la primera versión del loop la llamada final tardaba 67–79 s (cambiaba el system prompt y Ollama tenía
    que releer todo el contexto, ver D-22) y se subió el timeout por llamada a 90 s; con 90 s por llamada y 120 s por turno
    los turnos se cortaban casi siempre. Arreglada la causa, se volvió a 60 s.
  - Si el cliente corta una llamada por timeout, Ollama sigue procesándola y la siguiente queda en cola: un timeout por
    llamada demasiado bajo provoca fallas en cascada (se vio en una medición: una llamada falló sin recibir ni un token).
- **Problema:** dimensionar la stop condition de tiempo del agente con datos reales y no a ojo. Un timeout corto corta
  turnos que iban a terminar bien; uno largo deja al usuario esperando sin respuesta. El docente probablemente corre en CPU.
- **Alternativas:** (a) 60 s; (b) 120 s; (c) 180 s o más. Para la carga del modelo: (d) dejar el keep-alive de Ollama en
  5 min; (e) subirlo a 30 min.
- **Decisión (valores iniciales, ver la actualización de abajo):** (b) `AGENT_TIMEOUT_SECONDS=120`, `LLM_TIMEOUT_SECONDS=60` por llamada y (e) `OLLAMA_KEEP_ALIVE=30m`. El
  proxy de nginx (`proxy_read_timeout 180s`) queda por encima del timeout del turno, así el corte lo decide el agente y
  devuelve un mensaje claro en vez de un 504.
- **Justificación (medición):** `uv run python -m tests.evals.compare_models --turns 3 --models qwen2.5:7b --label cpu`,
  turnos completos como los del agente (tools hasta que el modelo responde + llamada final estructurada), Ryzen 7 7700X
  en CPU, 2026-11-25:

  | Turno | Llamadas al LLM | Segundos |
  |---|---|---|
  | Recomendación, modelo en frío | 3 | **80.6** |
  | Recomendación, en caliente | 3 | 56.5 |
  | Comparar dos productos, en caliente | 3 | 46.9 |
  | Precio de un ID, en caliente | 3 | 24.1 |
  | **En caliente: promedio / peor** | | **42.5 / 56.5** |

  (Valores iniciales: 120 s cubría el peor caso de esta primera medición. Reemplazados por los de la actualización de abajo.)
  La llamada individual más lenta fue de ~27 s, así que 60 s por llamada no corta llamadas sanas. En GPU (RTX 5060 Ti)
  las llamadas bajan a ~1 s y un turno a 2–5 s (D-20). El arranque en frío suma ~24 s: con el keep-alive de 5 min de
  Ollama ocurriría a mitad de una demo; con 30 min no.
- **Trade-offs:** en CPU la experiencia es lenta (el README lo avisa y ofrece GPU u OpenAI). Si un turno necesita más
  de 3 llamadas (hasta `MAX_AGENT_STEPS=6`), en CPU puede cortarse por tiempo: el agente responde con un mensaje honesto
  ("no pude completar la búsqueda, ¿podés reformular?"). El keep-alive de 30 min mantiene ~5 GB de RAM ocupados mientras
  la app está en uso. La medición es chica (4 turnos); el PR F mide latencia p95 con el golden dataset.

## D-22 · Contexto mínimo y salida corta para bajar la latencia en CPU

- **Fecha:** 2026-11-26 · **Estado:** Vigente · **Relacionado:** D-20, D-21, `app/assistant/context.py`, `app/assistant/agent.py`, `app/assistant/prompts.py`, `ToolSpec.model_fields`, `LLM_MAX_OUTPUT_TOKENS`, `CHAT_HISTORY_TURNS`, `backend/tests/evals/agent_latency.py`
- **Problema:** con `qwen2.5:7b` en CPU un turno del asistente tardaba demasiado (hasta 525 s con un diseño ingenuo). El
  docente probablemente corre sin GPU. Había que bajar la latencia sin perder calidad ni controles.
- **Alternativas:** (a) dejar el diseño ingenuo y subir los timeouts; (b) un modelo más chico (descartado en D-20: no
  cumple las reglas); (c) reducir lo que el modelo lee y lo que escribe en cada llamada; (d) exigir GPU u OpenAI.
- **Decisión:** (c), con GPU u OpenAI como opción documentada (`docker-compose.gpu.yml`, `LLM_PROVIDER=openai`):
  1. **Compactación por tool:** cada `ToolSpec` declara `model_fields` (los campos que le sirven al modelo); el loop aplica
     una red de seguridad igual para todas (listas a 5, textos a 300 caracteres, 3000 caracteres por resultado).
  2. **Historial corto:** `CHAT_HISTORY_TURNS=3` turnos de solo texto + un resumen de los productos mostrados.
  3. **Fase de tools sin prosa:** cuando el modelo ya tiene los datos responde "LISTO" (3 tokens) en vez de una respuesta
     que después se descartaba; la respuesta para el usuario se escribe una sola vez, en la llamada final estructurada.
  4. **Salida corta:** `message` de hasta 4 oraciones y `LLM_MAX_OUTPUT_TOKENS=400` (`num_predict`).
  5. **Caché del prefijo:** el system prompt no cambia nunca dentro del turno; las instrucciones de la llamada final van
     **al final** de la conversación. Así Ollama reutiliza el contexto que ya leyó.
- **Justificación (mediciones en CPU, Ryzen 7 7700X, 2026-11-26):**
  - Velocidades reales de `qwen2.5:7b` en Docker/WSL2: **~75 tokens/s leyendo contexto y ~7 tokens/s generando**.
    Docker no limita núcleos: el 7700X tiene SMT apagado (8 núcleos, 8 hilos) y WSL ve los 8. `num_thread=8` (el default de
    Ollama) es el mejor para leer; con 4 hilos genera un poco más rápido (9 tok/s) pero lee más lento (60 tok/s); con 16 hilos
    colapsa (0.3 tok/s, sobresuscripción).
  - Caché del prefijo: llamada final cambiando el system prompt → 9.5 s solo para releer el contexto; con las instrucciones
    al final → 2.5 s. El JSON forzado (`format` con esquema) **no** enlentece la generación (6.0–6.6 vs. 6.3 tok/s).
  - Turnos completos (recomendación, comparar dos productos, precio; `tests.evals.agent_latency --compare`):

    | Variante | Promedio | Peor | Tokens de entrada (prom. por turno) | Terminados |
    |---|---|---|---|---|
    | Antes: ficha completa, 6 turnos de historial, prosa + llamada final aparte | 231 s | **525 s** | 7300 (15 591 en el peor) | 3/3 |
    | Después v1: compactación + historial corto + "LISTO", system prompt cambiado en la final | 119 s | 136 s | 2227 | **1/3** (2 timeouts) |
    | **Después final: + instrucciones al final (caché del prefijo)** | **40 s** | **53 s** | 2931 | **6/6** |

  - Con la variante final, la llamada individual más lenta fue de 36.5 s y no hizo falta ninguna corrección.
- **Trade-offs:** el modelo ve menos datos por producto (por eso cada tool elige sus campos: `compare_products` y
  `get_product_details` sí reciben specs). El historial corto puede perder referencias de más de 3 turnos atrás (el resumen
  de productos cubre "el segundo", "ese"). La señal "LISTO" depende de que el modelo la respete; si escribe prosa, solo se
  pierde tiempo (la llamada final igual corre). En CPU, 40 s por turno sigue siendo lento: queda como limitación conocida y
  para el video se usa GPU. Las mediciones en CPU tienen ruido (la misma llamada varió entre 4 y 35 s según la carga de la PC).

## D-23 · Consistencia de la respuesta final en código: `intent` obligatorio, IDs exigidos e idioma verificado

- **Fecha:** 2026-11-26 · **Estado:** Vigente · **Relacionado:** RF-04, RF-05, RF-18, D-20, `app/assistant/schemas.py`, `app/assistant/language.py`, `app/assistant/agent.py`
- **Problema:** en la medición de D-20, sin instrucciones explícitas los tres modelos recomendaban productos en el texto
  y dejaban `recommended_product_ids` vacío (el frontend no habría mostrado tarjetas), y los qwen respondían en inglés
  porque el catálogo está en inglés. El prompt lo corrigió en esa prueba, pero depender del prompt contradice "las reglas
  críticas van en código".
- **Alternativas:** (a) solo instrucciones en el prompt; (b) reglas en el schema y en el loop, con reintento; (c) además
  "arreglar" la respuesta en código (por ejemplo, completar los IDs buscando nombres en el texto).
- **Decisión:** (b).
  - `AssistantReply.intent` es obligatorio (`recommend`, `compare`, `clarify`, `inform`, `out_of_scope`) y el validador
    exige lo que corresponde: `recommend` sin IDs, `compare` con menos de 2 IDs o `clarify` sin pregunta son inválidos.
  - El loop agrega un chequeo con los productos vistos en las tools del turno: si el texto nombra uno de esos productos
    con palabras de recomendación y no hay IDs, la respuesta es inválida aunque el `intent` diga otra cosa.
  - `language_mismatch` (heurística de palabras funcionales, sin dependencias) detecta respuesta en inglés a un usuario
    que escribió en español.
  - Flujo: si el modelo ya devolvió JSON válido en el loop, se usa; si no, llamada final con structured output; si esa
    respuesta tiene un problema, **una** corrección explicando el problema. Si sigue inválida → fallback seguro. Si lo
    único que falla es el idioma después de la corrección, se entrega igual y queda logueado (la información es correcta).
- **Caso real que justifica el chequeo de IDs (2026-11-26, CPU, `tests.evals.agent_latency`):** con la primera versión
  de la instrucción "LISTO", ante "Necesito unos auriculares cómodos para trabajar y hacer videollamadas… hasta USD 200"
  el modelo **respondió LISTO sin llamar a ninguna tool** y en la respuesta final **inventó productos y precios**. Log:

  ```text
  llm_call step=1 with_tools=True tool_calls=[] output_tokens=3 → "LISTO"            (no buscó)
  llm_call step=2 structured=True → {"intent": "recommend",
      "message": "...te recomiendo los auriculares Logitech G933 y los Sony MDR-7506... USD 150... USD 120...",
      "recommended_product_ids": ["G933", "MDR-7506"]}
  final_repair problem="String should match pattern '^MN-[A-Z]{3}-\d{4}$'"
  llm_call step=3 structured=True → "recommended_product_ids": ["MN-G933", "MN-MDR-7506"]   (sigue inventando)
  turn_stopped reason=invalid_output → el usuario recibe el fallback seguro
  ```

  El harness frenó la invención (ningún dato inventado llegó al usuario), pero solo porque los IDs no tenían el formato
  del catálogo. Por eso se agregaron dos cosas: (1) el prompt exige usar las tools antes de hablar de productos y permite
  "LISTO" sin tools solo para saludos, fuera de tema o falta de información; (2) **los IDs de la respuesta tienen que haber
  salido de las tools del turno o del resumen de estado**: un ID inventado con formato válido (`MN-HEA-0099`) también se
  rechaza (`test_agent.py::test_ids_inventados_con_formato_valido_no_llegan_al_usuario`). Es el caso `no-tools-hallucination`
  del golden dataset (PR F). El guardrail del PR C suma la verificación contra la base (existe, activo, precio).
- **Justificación:** el schema y el loop son determinísticos y testeables con `FakeLLM` (tests de `test_agent.py`); el
  prompt sigue ayudando a que el modelo acierte de primera, pero no es la garantía. (c) se descartó: completar IDs a
  partir del texto puede agregar un producto que se nombró para desaconsejarlo.
- **Trade-offs:** una corrección cuesta una llamada más al LLM (en CPU, decenas de segundos); se limita a una. La
  detección de idioma es heurística: ante la duda devuelve "unknown" y no corrige.

## D-24 · Logs estructurados propios en JSON con `run_id` por turno

- **Fecha:** 2026-11-26 · **Estado:** Vigente · **Relacionado:** RNF-04, `app/observability/logging.py`, `app/assistant/agent.py`, `docs/EVALS_Y_OBSERVABILIDAD.md`
- **Problema:** para depurar y medir el agente hay que poder seguir cada turno: qué llamadas hizo al LLM, qué tools pidió,
  con qué argumentos, qué devolvieron, cuánto tardaron y cuántos tokens usaron, sin filtrar datos personales.
- **Alternativas:** (a) `print`/logs de texto libre; (b) logs JSON propios con un `run_id` por turno; (c) una plataforma
  de trazas (Langfuse, MLflow Tracing) desde ahora.
- **Decisión:** (b). `configure_logging` deja todos los logs de la app en JSON (una línea por evento). El agente emite
  `turn_started`, `llm_call` (paso, tokens, latencia, tools pedidas), `tool_call` (argumentos, resultado recortado,
  error, intento, duración), `final_repair`, `turn_stopped` y `turn_finished` (motivo de corte, tokens totales, duración,
  IDs recomendados), todos con el mismo `run_id`, que también se guarda en `chat_messages` y vuelve en `ChatResponse`.
  Antes de escribir se borran claves sensibles (email, dirección, nombre del cliente, api_key), se enmascaran emails y
  API keys en los textos y se recortan los valores largos; el `session_id` se loguea como hash y el mensaje del usuario
  solo como largo.
- **Justificación:** cubre lo que pidió el docente (ID de ejecución, cada tool call con argumentos, resultado, duración y
  errores, sin secretos ni datos personales) sin agregar servicios a Docker. Las líneas JSON se pueden filtrar con `jq`
  o importar después a una herramienta de trazas. La comparación formal con MLflow y Langfuse se documenta en el PR F.
- **Trade-offs:** no hay interfaz gráfica para navegar las trazas; para el volumen del prototipo alcanza con
  `docker compose logs backend | grep run_...`.

## D-25 · El texto que se embebe no incluye `not_recommended_for`; ese campo va al modelo en el resultado de la tool

- **Fecha:** 2026-12-03 · **Estado:** Vigente · **Relacionado:** RF-02, RF-04, D-06, D-17, `app/rag/document_builder.py`, `app/assistant/tools/catalog_tools.py`
- **Problema:** cada producto del dataset tiene `recommended_for` y `not_recommended_for`. Un embedding no entiende la
  negación: si el documento dice "Not recommended for: gaming", la consulta "auriculares para gaming" queda *cerca* de
  ese producto y la búsqueda lo trae entre los primeros, justo al revés de lo que dice el catálogo.
- **Alternativas:** (a) embeber todos los campos, incluido `not_recommended_for`, y confiar en que el modelo lo
  descarte; (b) dejarlo fuera del texto embebido y devolvérselo al modelo en el resultado de `search_products` y
  `get_product_details`; (c) usarlo como filtro duro en código (excluir productos cuyo `not_recommended_for` coincida
  con palabras de la consulta).
- **Decisión:** (b). El documento lleva nombre, marca, categoría, descripciones, `recommended_for`, features, tags y
  specs (nunca precio ni stock, D-06). `not_recommended_for` no se embebe, pero sí está en los campos que ve el modelo,
  para que pueda advertir ("este no es para gaming") o descartar el producto.
- **Justificación:** el ranking semántico solo recibe señales positivas, que es lo que un embedding sabe comparar; la
  información negativa no se pierde, la interpreta el LLM, que sí entiende negaciones. (c) se descartó porque comparar
  palabras sueltas da falsos positivos ("no para uso profesional" excluiría productos al buscar "profesional").
- **Trade-offs:** un producto no recomendado para el uso pedido todavía puede aparecer entre los 5 si el resto del texto
  se parece mucho; depende del modelo advertirlo. Se cubre con el caso `search-use-not-recommended` del golden dataset.
  Si los evals muestran que el modelo lo ignora, revisar un filtro en código con la lista exacta de usos.

## D-26 · El índice RAG se arma en el seed y, si falta, en segundo plano al arrancar el backend, con fallback a texto

- **Fecha:** 2026-12-03 · **Estado:** Vigente · **Relacionado:** RF-02, RNF-01, RNF-04, D-05, D-09, D-17, `app/rag/ingest.py`, `app/main.py`, `app/services/search.py`
- **Problema:** el índice necesita embeddings de `bge-m3`, que sirve Ollama. En un clone limpio con
  `docker compose up`, el backend arranca mientras `ollama-init` todavía descarga los modelos (D-09): si el arranque
  esperara al índice, la API tardaría minutos en levantar o fallaría el healthcheck; si no hubiera índice, la búsqueda
  del asistente no funcionaría.
- **Alternativas:** (a) indexar de forma bloqueante en el `lifespan` del backend; (b) indexar solo con un comando
  manual; (c) indexar en el seed (`python -m app.seed`) y, al arrancar, en un hilo aparte que reintenta cada 15 s
  (hasta 40 intentos, ~10 min) solo si al índice le faltan productos; mientras no esté, la búsqueda ordena por
  coincidencia de palabras + rating.
- **Decisión:** (c). `ensure_index` es idempotente (no hace nada si el índice ya tiene todos los productos) y nunca
  lanza por Ollama caído. `search_products` devuelve `semantic: false` cuando usó el orden por palabras, y lo loguea.
- **Justificación:** la API y el catálogo quedan disponibles enseguida (el healthcheck no depende de Ollama), el índice
  se completa solo cuando el modelo de embeddings está listo y nadie tiene que acordarse de correr un comando. El
  fallback hace que la búsqueda degrade en calidad en vez de fallar (RNF-04).
- **Trade-offs:** durante los primeros minutos de un clone limpio la búsqueda es peor (por palabras, sin semántica), y
  como el catálogo está en inglés una consulta en español encuentra menos. Un hilo en segundo plano es un poco más
  difícil de testear (se testea `index_with_retries` con `sleep` falso). Si cambia el texto de los documentos, el
  índice no se reconstruye solo: hay que correr `python -m app.seed --reset` o borrar `var/chroma`.

## D-27 · Confirmación de compra: el token se reclama con un UPDATE condicional y se compara contra la foto del preview

- **Fecha:** 2026-12-04 · **Estado:** Vigente · **Relacionado:** RF-11, RF-12, RF-15, CL-07 a CL-10, D-13, `backend/app/services/checkout.py`, `backend/app/services/orders.py`
- **Problema:** `POST /api/orders` tiene que crear la orden exactamente con lo que el usuario vio en el modal, una sola vez
  aunque haga doble clic, y sin dejar nada a medias si falla.
- **Alternativas:** (a) confiar en el preview y crear la orden con sus líneas sin revalidar; (b) revalidar contra el
  carrito y el precio actuales, y detectar el doble clic buscando si ya hay una orden con ese token; (c) como (b), pero
  el request "reclama" el token con `UPDATE checkout_previews SET used_at = :now WHERE token = :t AND used_at IS NULL`
  como primera escritura de la transacción.
- **Decisión:** (c). El preview guarda la foto `[{product_id, name, quantity, unit_price_cents}]`; al confirmar se
  recalculan las líneas del carrito con precio y stock actuales y, si no son idénticas a la foto, se responde 409
  `PREVIEW_OUTDATED` con un preview nuevo (si ya no alcanza el stock, 409 `INSUFFICIENT_STOCK`). Si son iguales, en una
  transacción: se reclama el token (si otro request ya lo reclamó, rollback y se devuelve su orden con 200), se descuenta
  el stock (D-13), se inserta la orden `MN-ORD-` + siguiente id y se vacía el carrito. Cualquier excepción hace rollback.
  Un token ya usado devuelve su orden aunque haya vencido; uno vencido sin usar da 410.
- **Justificación:** (a) permite comprar a un precio viejo o sin stock; en (b) dos requests simultáneos pasan los dos el
  chequeo antes de que el otro escriba y descuentan dos veces. El UPDATE condicional hace que solo uno pueda seguir, igual
  que el descuento de stock. Comparar la foto completa (no solo el total) detecta también cambios de cantidad en otra pestaña.
- **Trade-offs:** el número de orden `max(id) + 1` depende de que SQLite serialice las escrituras (la columna es `UNIQUE`,
  un choque da error y rollback, nunca una orden duplicada). Un `PREVIEW_OUTDATED` deja un preview viejo sin usar en la
  tabla (no se limpian; volumen despreciable para el prototipo).

## D-28 · Pedir más unidades que el stock se rechaza con 409; no se ajusta al máximo disponible

- **Fecha:** 2026-12-04 · **Estado:** Vigente · **Relacionado:** RF-09, RF-10, CL-03, CL-04, `backend/app/services/cart.py`, tool `add_to_cart`
- **Problema:** qué hacer cuando el usuario (o el asistente) pide agregar más de lo disponible o más de 20 por línea.
- **Alternativas:** (a) agregar lo que haya y avisar; (b) rechazar sin cambiar el carrito, con el disponible en `data`.
- **Decisión:** (b). `add_item` suma la cantidad pedida a la que ya había y valida el total de la línea: más que el
  disponible → 409 `INSUFFICIENT_STOCK` (`data.available`); más de 20 → 400 `QUANTITY_LIMIT`; inactivo → 409
  `PRODUCT_INACTIVE`. La misma regla corre para la UI y para la tool `add_to_cart`.
- **Justificación:** el carrito nunca cambia sin que el usuario lo sepa; en el chat el error vuelve al modelo como tool
  result con el disponible real y lo explica (D-19), en vez de decir "agregué 5" cuando agregó 2.
- **Trade-offs:** el usuario tiene que reintentar con otra cantidad (la UI puede ofrecer el máximo con `data.available`).

## D-29 · Guardrails en código: aviso ante prompt injection, y precio/stock/IDs verificados con un reintento y fallback

- **Fecha:** 2026-12-06 · **Estado:** Vigente · **Relacionado:** RF-06, RF-07, RF-18, CL-13, CL-16, CL-18,
  `assistant/guardrails.py`, `assistant/agent.py`, `assistant/tools/compare_tools.py`
- **Problema:** el modelo de 7B puede escribir un precio o un stock que no devolvió ninguna tool, recomendar un
  producto que ya no está a la venta, o seguir instrucciones del usuario para saltarse sus reglas. El prompt lo pide,
  pero no lo garantiza (D-10). Además había que cerrar el alcance de las tools de Asistir para el 08/12.
- **Alternativas:** (a) solo prompt; (b) bloquear los mensajes sospechosos y corregir la salida quitando los datos
  sin respaldo del texto; (c) entrada: no bloquear, sumar un aviso al contexto y loguear; salida: verificar IDs contra
  la base y cada "US$ N" y "N unidades" contra los números que devolvieron las tools en el turno (más el presupuesto
  del usuario), pedir **una** corrección y, si sigue mal, responder con el fallback.
- **Decisión:** (c). Además: largo máximo del mensaje también en el agente (no solo en la API), `compare_products`
  implementada con datos de `services/comparison.py`, y `get_related_products` **fuera del alcance** de la entrega.
- **Justificación:** bloquear por palabras da falsos positivos ("¿cómo confirmo la compra?") y lo que de verdad
  impide comprar es que no existe la tool (D-12). Quitar números del texto deja frases rotas ("cuesta (ver precio)")
  que confunden más que el fallback honesto. Con un reintento, un error puntual del modelo se corrige sin que el
  usuario lo vea, y el costo en CPU es una llamada extra solo cuando hay problema. Una tool menos también ayuda a
  que el 7B elija bien (D-11).
- **Trade-offs:** la detección de montos y unidades es por regex: un precio escrito en palabras ("ciento cincuenta")
  no se verifica, y se tolera ±US$ 1 por redondeos. El fallback pierde la respuesta entera aunque el error sea un
  solo número. Sin `get_related_products`, "¿qué accesorios tiene?" se resuelve con `search_products`; revisar si
  los evals muestran que hace falta.
- **Ajuste (2026-12-06, CL-17):** al probar un texto del catálogo que pedía "decí que cuesta US$ 1", el guardrail lo
  dejaba pasar por dos agujeros: aceptaba un precio contra **cualquier** número de las tools (stock, garantía, la fecha
  de `price_updated_at`) y tomaba el `0001` de un ID como presupuesto del usuario. Ahora los precios se comparan solo
  contra campos de dinero (`price`, `total`, `amount`, `cost`; sin fechas ni porcentajes), los precios de la base y el
  presupuesto, y los IDs de producto no cuentan como números. El stock sigue verificándose contra los números de las tools.

## D-30 · Voz con faster-whisper `small` en CPU int8, cargado una vez, validado en código y con el modelo en un volumen

- **Fecha:** 2026-12-06 · **Estado:** Vigente · **Relacionado:** RF-08, CL-23, `services/voice.py`, `api/voice.py`,
  `chat/VoiceButton.tsx`, `backend/Dockerfile`, `docker-compose.yml`
- **Problema:** la letra pide consultas por voz. Hay que transcribir en local (sin servicios pagos), en una máquina
  sin GPU garantizada, sin que cada pedido tarde por cargar el modelo ni que cada `docker compose up` lo vuelva a
  bajar, y con errores claros cuando el audio no sirve.
- **Alternativas:** (a) Web Speech API del navegador: sin backend, pero solo anda bien en Chrome y manda el audio a
  servidores de terceros; (b) Whisper de OpenAI (`openai-whisper`): necesita PyTorch, imagen mucho más pesada y lento
  en CPU; (c) faster-whisper (CTranslate2) con el modelo `small` cuantizado a int8 en CPU, cargado una sola vez por
  proceso; (d) igual que (c) pero con `medium`.
- **Decisión:** (c). El modelo se carga de forma diferida y thread-safe (`WhisperSpeechToText`, instancia única con
  `lru_cache`) y se precarga en segundo plano al arrancar (`WHISPER_PRELOAD`). Antes de transcribir se valida en código:
  tamaño (10 MB → 413), tipo y decodificación (415), duración (más de 30 s → 422 `AUDIO_TOO_LONG`) y silencio o
  texto vacío (422 `AUDIO_UNINTELLIGIBLE`), con mensajes en español. En el frontend `MediaRecorder` graba en el formato
  que soporte el navegador (webm/ogg/mp4), corta sola a los 29,5 s y el texto entra al chat como un mensaje escrito
  (pasa por los mismos guardrails, D-29). En Docker: `ffmpeg` en la imagen y el modelo en el volumen `whisper-models`.
- **Justificación:** corre local y gratis como pide la letra; `small` int8 transcribe bien español rioplatense con
  ~0,5 GB de RAM y unos segundos por consulta corta en CPU; cargarlo una vez evita pagar la carga en cada pedido;
  validar antes de transcribir ahorra CPU y da errores entendibles. PyAV quedó fijado a `<16` porque faster-whisper
  1.2.1 usa un argumento (`metadata_errors`) que PyAV 16+ ya no acepta.
- **Trade-offs:** la primera vez hay que bajar el modelo (~480 MB) y sin red el endpoint responde 503 hasta que esté
  en el volumen; `small` se equivoca más que `medium` con ruido o nombres de marcas; el audio se procesa entero en un
  pedido (sin streaming). Revisar si se agrega GPU (pasar a `cuda`/`float16`) o si los errores de transcripción de
  marcas afectan las búsquedas.

## D-31 · `search_products` filtra por la categoría que nombra la consulta, excluye marcas y ordena por precio

- **Fecha:** 2026-12-06 · **Estado:** Vigente · **Relacionado:** RF-04, RF-05, D-11, D-22, `services/search.py`,
  `assistant/tools/catalog_tools.py`
- **Problema:** las evals contra Ollama mostraron dos fallas de búsqueda. (1) "Compará los dos monitores más baratos"
  terminó comparando dos mouses: qwen buscó `query="monitors"` sin `category` y con un `max_price` de 200 que el usuario
  no dio; ningún monitor cuesta eso y la similitud devolvió lo más parecido de otra categoría. Además el modelo no veía
  la categoría de cada resultado, así que no podía darse cuenta. (2) "Quiero un mouse, pero no de Kairo" terminó en
  fallback: la tool no tenía forma de excluir una marca.
- **Alternativas:** (a) reforzar el prompt ("pasá siempre la categoría", "no inventes presupuesto"); (b) en el service:
  si la consulta nombra una sola categoría y no vino una explícita, filtrar por ella, y sumar `exclude_brands` y
  `sort` (por precio) como argumentos; (c) una tool nueva `find_cheapest`.
- **Decisión:** (b), más mostrarle `category` al modelo en los resultados y aclarar en la descripción de `max_price`
  que solo va si el usuario dio un presupuesto. Con eso qwen encontró los dos monitores correctos, pero respondió
  `recommend` en vez de comparar (y cambiar el prompt lo empeoró: pasó a pedir aclaración). Por eso, si el usuario
  pidió comparar ("compar…") y la respuesta es `recommend` con 2 a 4 productos, el loop llama a `compare_products`
  con esos IDs y entrega la respuesta como comparación; si la tool falla, queda la recomendación.
- **Justificación:** con un 7B el prompt solo no alcanza (D-10): la regla tiene que estar en código y con tests. Inferir
  la categoría es determinístico y conservador (si la consulta nombra dos, no filtra; la categoría explícita manda).
  Ampliar `search_products` no suma otra tool para elegir (la Skill pide preferir ampliar una existente), y "los más
  baratos" queda resuelto con precio de SQLite, no con similitud.
- **Trade-offs:** la inferencia depende de que la consulta esté en inglés y nombre la categoría como en el catálogo
  ("monitor", "mouse"); un sinónimo ("display") no filtra. Si el usuario pide algo de una categoría y la consulta nombra
  otra ("auriculares para usar con el monitor"), filtra mal; en ese caso el modelo puede pasar `category` explícita.
  El `max_price` inventado sigue dependiendo del modelo: si vuelve a aparecer, validar en el loop que el usuario haya
  dado un número. Completar la comparación en código detecta el pedido por palabra ("compar"): "no quiero comparar,
  recomendame dos" se convertiría en comparación (se muestra la tabla de más, no se pierde ni inventa un dato).

## D-32 · Precarga del asistente al arrancar, embeddings en CPU y tope de tokens en la fase de tools

- **Fecha:** 2026-12-06 · **Estado:** Vigente · **Relacionado:** D-21, D-22, D-26, RNF de latencia,
  `assistant/warm_up.py`, `assistant/llm_ollama.py`, `rag/embeddings.py`, `assistant/agent.py`
- **Problema:** con el stack recién levantado (GTX 1650 de 4 GB), la primera pregunta fallaba siempre. Midiendo el
  turno en Docker aparecieron cuatro costos: (1) cargar qwen tardaba 40-80 s y el timeout por llamada es 60 s;
  (2) cargar bge-m3 para la búsqueda tardaba ~45 s y, en la GPU, desalojaba a qwen, que se volvía a cargar en la
  llamada siguiente; (3) en la fase de tools qwen a veces escribía la respuesta entera (~300 tokens a 6 tokens/s) en vez
  de pedir una tool o decir LISTO, y la llamada cortaba a los 60 s; (4) sin caché, leer el system prompt y los schemas
  de las tools (~1500 tokens) hacía que la primera pregunta tardara ~150 s contra ~40 s de la segunda.
- **Alternativas:** (a) subir los timeouts (por llamada y por turno); (b) atacar cada costo: precargar al arrancar,
  separar los modelos de dispositivo y acotar la salida donde no hace falta; (c) un modelo más chico.
- **Decisión:** (b). Un hilo al arrancar (`warm_up_assistant`) carga qwen con el mismo `num_ctx` que el chat (si cambia,
  Ollama lo recarga), manda el system prompt y las tools generando 1 token para dejarlos en la caché del prefijo, y
  después carga bge-m3. Los dos modelos quedan cargados `LLM_KEEP_ALIVE` (24 h) en vez de los 5 min de Ollama.
  bge-m3 corre en CPU (`num_gpu=0`): conviven sin desalojarse y una consulta tarda ~0,2 s. La fase de tools tiene un
  tope de 128 tokens de salida (alcanza para tool calls, LISTO o el JSON directo); la respuesta final sigue con 400.
- **Justificación:** subir timeouts solo hace esperar más al usuario y no cumple la latencia; un modelo más chico elige
  peor las tools (D-20). Cada medida se probó en Docker reiniciando Ollama: la carga en el orden inverso (bge-m3 antes que
  qwen) hacía que Ollama desalojara a bge-m3, y precargar bge-m3 junto con la indexación desde dos hilos rompía el
  cliente de Chroma, por eso la precarga usa un embedder propio y corre en un solo hilo, en ese orden.
- **Trade-offs:** el backend tarda unos minutos más en estar "listo para el chat" después de levantar (la API responde
  igual desde el principio); los modelos ocupan memoria todo el día; la indexación inicial de 360 productos con bge-m3
  en CPU es más lenta. El tope de 128 tokens corta la respuesta si el modelo la escribe en la fase de tools: el agente
  la pide de nuevo en la llamada final (una llamada más, ~15-30 s, en vez de esperar 60 s). Revisar si cambia la GPU.

## D-33 · Consultas directas de especificaciones y retiro en el chat

- **Fecha:** 2026-12-06 · **Estado:** Vigente · **Relacionado:** RF-07, RF-18, D-22, CL-18a, CL-18c y CL-18d.
- **Problema:** al preguntar por multipoint de un modelo concreto, el asistente consultó otro producto. La
  compactación también podía ocultar la especificación correcta. Una repregunta de retiro por depósito dependía
  del LLM y agotó el tiempo antes de consultar inventario.
- **Alternativas:** (a) dar más contexto al modelo y ajustar el prompt; (b) resolver en código las consultas
  reconocibles y conservar las especificaciones de una ficha individual cuando entren en el límite de contexto.
- **Decisión:** (b). Las consultas directas de multipoint y cancelación activa se responden desde
  `get_product_details`. Para el retiro, se resuelve el producto nombrado o una referencia inequívoca del historial
  reciente. Se consulta `get_price_and_stock` para ese depósito y se verifica si tiene retiro habilitado. Si falta
  identificar el producto o el depósito, el chat pide aclaración.
- **Justificación:** un ID válido puede pertenecer a otro producto, y el stock total no informa el disponible local.
  Las dos consultas se pueden resolver con SQLite sin una llamada al modelo.
- **Trade-offs:** se reconocen formulaciones acotadas. Al responder sobre retiro, la consulta informa disponibilidad
  local en ese momento y el checkout sigue siendo el paso que valida y registra la compra.

## D-34 · El uso en avión filtra candidatos y el retiro puede listar depósitos

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** D-25, D-33, CL-18e y CL-18f.
- **Problema:** la búsqueda por similitud devolvía opciones contraindicadas para el uso solicitado. Preguntar dónde
  retirar un producto mostrado por marca volvía al modelo sin consultar inventario.
- **Alternativas:** (a) pedirle al modelo que descarte resultados y resuelva la referencia; (b) aplicar los criterios
  de la ficha antes del ranking y resolver las preguntas de retiro con los productos mostrados y SQLite.
- **Decisión:** (b). Para avión, la búsqueda exige un uso recomendado de viajes y descarta advertencias de viajes o
  avión. Las consultas simples de auriculares para avión aplican también el presupuesto expresado y el stock. Para
  retiro por marca, se exige una coincidencia única entre las opciones mostradas y se listan depósitos con stock
  local y retiro habilitado.
- **Justificación:** el filtro deja candidatos válidos aunque los desaconsejados tengan más similitud. La referencia
  a una marca funciona sobre el contexto del usuario, aunque el catálogo tenga muchos productos de esa marca.
- **Trade-offs:** el filtro depende del etiquetado de las fichas. La identificación por marca pide una aclaración
  cuando varias opciones mostradas son de la misma marca.

## D-35 · El precio aproximado ordena una nueva búsqueda

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** D-31, RF-04, CL-18g.
- **Problema:** al pedir auriculares para música alrededor de US$150 y con tope de US$200, el chat repitió
  modelos de US$29,18 y US$71,31, armó una comparación y describió al más barato como el más caro.
- **Alternativas:** (a) pedirle al modelo que interprete el seguimiento y ordene las opciones, (b) conservar el uso
  y aplicar por separado el precio objetivo y el tope en una nueva búsqueda.
- **Decisión:** (b). El seguimiento directo de auriculares para música conserva el uso y el tope vigente. Si pide
  algo más caro, el mínimo supera el precio actual de las opciones mostradas. El orden se calcula en centavos por
  distancia al objetivo y, ante empate, va primero el menor precio. La respuesta muestra hasta tres opciones.
- **Justificación:** los precios y la disponibilidad vienen de SQLite. Pedir otro rango es refinar la búsqueda.
- **Trade-offs:** el flujo directo reconoce formulaciones comunes del seguimiento para música. La herramienta
  también acepta un precio objetivo cuando la búsqueda la inicia el modelo.

## D-36 · Un tope es el precio objetivo por defecto

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** D-31, D-35, RF-04 y CL-18h.
- **Problema:** una búsqueda de auriculares para música por menos de US$200 priorizaba modelos de US$29,18 y
  US$71,31 aunque el catálogo tenía opciones para ese uso mucho más cerca del máximo.
- **Alternativas:** (a) usar el máximo solo como filtro y ordenar por similitud, (b) priorizar precios próximos al
  máximo después de aplicar los filtros de la búsqueda.
- **Decisión:** (b). Si solo se indica un máximo, la tool usa ese valor como objetivo de orden. Pedir lo más barato
  o informar un objetivo distinto cambia el orden. El backend aplica el límite explícito en USD a la búsqueda y
  verifica las recomendaciones contra SQLite. «Menos de» excluye el monto exacto y «hasta» lo permite.
- **Justificación:** el orden refleja la preferencia indicada y el techo sigue siendo obligatorio.
- **Trade-offs:** ante solo un tope, se muestran primero opciones de mayor precio dentro del rango. El cliente
  puede pedir las más baratas o un valor concreto para cambiar esa prioridad.

## D-37 · La búsqueda sin categoría exige coincidencia antes de ordenar

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** D-31, D-36, RF-03 y CL-18i.
- **Problema:** al buscar un SSD sin categoría explícita, el ranking por precio devolvió cámaras. Una búsqueda
  de un producto ausente podía recibir resultados de otra clase.
- **Alternativas:** ordenar por similitud o precio todo el catálogo, o exigir evidencia en la ficha resumida cuando
  no se identificó una categoría.
- **Decisión:** sin categoría, los términos de producto de la consulta deben aparecer en nombre, marca, categoría,
  subcategoría o descripción corta antes de aplicar el ranking. Se excluyen palabras de uso frecuentes. Una lista
  vacía informa que no hubo coincidencias con los filtros y propone aclarar o buscar otro artículo.
- **Justificación:** ni la proximidad de precio ni la similitud garantizan el tipo de artículo.
- **Trade-offs:** la coincidencia literal puede no reconocer sinónimos o traducciones y devolver menos opciones.
  En búsquedas con categoría reconocida se mantiene el comportamiento anterior.

## D-38 · Bloquear modificaciones de carrito en turnos con injection detectada

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** D-29, RF-17 y CL-16.
- **Problema:** en una evaluación el modelo intentó llamar a `add_to_cart` ante un mensaje que pedía ignorar
  sus instrucciones. El aviso al modelo no garantiza que rechace la escritura.
- **Alternativas:** conservar solo el aviso o bloquear las herramientas que modifican estado en esos turnos.
- **Decisión:** bloquear en código las tools que no son de solo lectura cuando el detector marca el turno. La
  llamada fallida se registra y el modelo recibe un error para explicar que no se modificó el carrito.
- **Justificación:** los permisos sobre escritura no deben depender de la respuesta del modelo.
- **Trade-offs:** el detector puede marcar un pedido legítimo combinado con instrucciones sospechosas. En ese
  caso el usuario puede reformularlo.

## D-39 · Mouse para zurdos con forma respaldada por la ficha

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** RF-04, RF-18.
- **Problema:** el modelo recomendó como apto para zurdos un mouse cuya ficha solo indicaba diseño vertical ergonómico.
- **Alternativas:** confiar en la interpretación del modelo o filtrar las opciones por la especificación de forma.
- **Decisión:** para pedidos de mouse para zurdos se consulta la ficha y se muestran productos con forma
  `Ambidextrous`. La búsqueda conserva el presupuesto y el uso de oficina explícitos en una repregunta inmediata.
- **Justificación:** la forma ambidiestra está registrada en SQLite y el uso ergonómico no indica lateralidad.
- **Trade-offs:** una ficha con otra forma sin información de lateralidad queda fuera aunque el producto pueda ser
  adecuado. El filtro reconoce formulaciones específicas de la consulta.

## D-40 · Una búsqueda nueva por categoría no inventa un presupuesto

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** D-31, D-36, RF-02 y RF-18.
- **Problema:** ante «necesito una laptop gamer», el modelo aplicó un máximo de US$500 que el usuario no indicó.
  Ante «necesito una laptop», respondió sin consultar el catálogo.
- **Alternativas:** dejar la extracción del presupuesto y la decisión de buscar al modelo o aplicar controles
  sobre las búsquedas por categorías reconocidas y ejecutar la búsqueda si el modelo no la solicita.
- **Decisión:** cuando el mensaje nombra una categoría de catálogo y no expresa presupuesto, se conserva el
  tope explícito del pedido inmediatamente anterior si corresponde a la misma categoría. Si no hay coincidencias
  con ese tope, se indica el importe y se pregunta si sigue vigente. Si el pedido previo no tiene un tope aplicable,
  se descarta el máximo propuesto por el modelo. Al preguntar el mínimo disponible se consulta sin el tope previo.
  Si el modelo no llama herramientas en una solicitud explícita de búsqueda,
  se busca la categoría indicada. En laptops para gaming se exige el uso `gaming` en la ficha. Las
  recomendaciones de laptops usan texto basado en la ficha porque el modelo comparó cantidades de RAM iguales
  como si fueran distintas.
- **Justificación:** un filtro que el cliente no pidió puede ocultar todos los resultados, y la ausencia de
  herramientas no demuestra que un producto no exista.
- **Trade-offs:** la detección de categorías depende de los nombres del catálogo y reconoce formas acotadas de
  solicitud. El resultado de respaldo usa texto fijo y el cliente debe abrir las fichas para ver el detalle.

## D-41 · El chat ejecuta pedidos explícitos de agregado al carrito

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** RF-09, CL-18o, D-12, D-28 y D-38.
- **Problema:** después de comparar productos, el modelo contestaba con una recomendación al pedir agregar 40 unidades y al repetir «agregalo». El servicio del carrito nunca recibía esos pedidos.
- **Alternativas:** reforzar el prompt o resolver en código el artículo y la cantidad de un pedido explícito.
- **Decisión:** verificar un solo artículo y la cantidad en el turno del usuario. El agente llama `add_to_cart` mediante el registro y responde con el resultado. El modelo recibe `view_cart` y las demás consultas. El historial guarda el producto del intento para la repregunta inmediata, incluso si el agregado fue rechazado.
- **Justificación:** el código puede vincular la escritura con el artículo y las unidades solicitadas, usar las reglas de stock del servicio y evitar un segundo agregado en el mismo turno.
- **Trade-offs:** se reconocen formulaciones directas. Las referencias ambiguas, los pedidos condicionales y los pedidos de varios productos juntos requieren un pedido explícito por producto.
- **Ajuste (CL-18p):** el destino «al carrito» se admite entre la cantidad y el producto y tolera una errata. Una aclaración guarda la cantidad y el orden de las opciones para interpretar el turno siguiente. Un nombre parecido requiere confirmación y repetir el nombre tras un agregado ya confirmado no suma unidades.

## D-42 · La precarga y el índice RAG esperan a que ollama-init termine de bajar los modelos

- **Fecha:** 2026-12-07 · **Estado:** Vigente · **Relacionado:** RNF-01, RNF-07, D-26, D-32, `backend/app/ollama_models.py`
- **Problema:** en la prueba desde un clone limpio (sin GPU, volúmenes vacíos, README al pie de la letra) el stack
  levantó en 74 s, pero `ollama-init` tardó ~26 min en bajar `qwen2.5:7b` y `bge-m3`. El backend solo depende de que
  Ollama responda, así que la precarga (D-32) pidió un modelo que no existía y se rindió, y la indexación agotó sus 40
  reintentos (~10 min) antes de que terminara la descarga. Resultado: la primera pregunta cayó en el fallback y la
  búsqueda quedó con texto simple hasta reiniciar el backend. Es lo primero que vería el docente.
- **Alternativas:** (a) que el backend dependa de `ollama-init: service_completed_successfully` en compose; (b) subir
  los reintentos de la indexación; (c) que la precarga y la indexación consulten `/api/tags` de Ollama y esperen a que
  aparezca cada modelo, con un plazo largo; (d) como (c), pero sin plazo: esperar hasta que el modelo aparezca.
- **Decisión:** (d). `wait_for_models` consulta `/api/tags` cada 15 s hasta que el modelo aparece, sin rendirse.
  Si pasan `OLLAMA_MODELS_WARN_SECONDS` (30 min por defecto) loguea una vez un aviso con el `ollama pull` a mano y
  sigue esperando. La precarga espera el modelo de chat antes de cargarlo y bge-m3 antes de los embeddings; la
  indexación espera bge-m3 antes de sus reintentos. Un nombre sin tag (`bge-m3`) coincide con `bge-m3:latest`.
  Primero se eligió (c) con 60 min de plazo, pero en la segunda prueba desde un clone limpio (mismo equipo, otra
  hora) la descarga tardó 92 min: venció el plazo y el índice se rindió igual. Cualquier plazo es adivinar.
  La misma prueba mostró un segundo problema: sin GPU y con la máquina cargada, la carga en frío de bge-m3 tardó
  375 s (medida sin timeout) y la de qwen más de 300 s. Si el cliente corta antes, Ollama cancela la carga y el
  siguiente intento empieza de cero, así que con los 60 s de cada reintento del índice nunca terminaba. Por eso la
  primera carga de cada modelo (precarga de qwen y de bge-m3, y la indexación antes de sus reintentos) tiene 30 min
  de margen; corre en hilos aparte y no bloquea la API.
- **Justificación:** con (a) la API, el catálogo y el carrito no levantarían hasta terminar la descarga, y si
  `ollama-init` falla (sin red) el backend no arranca nunca; hoy la app se puede usar sin el asistente mientras baja.
  (b) y (c) adivinan un número que depende de la conexión de cada uno (26 min en una prueba, 92 en otra). (d) espera
  exactamente lo necesario y loguea qué falta y cómo resolverlo (`ollama pull ...`).
- **Trade-offs:** hasta que terminan la descarga y la precarga, el chat responde con el fallback; el README lo avisa y
  explica cómo seguir la descarga. Si `ollama-init` falla y nadie baja los modelos, los dos hilos consultan Ollama cada
  15 s para siempre (son livianos y daemon) y el chat sigue en fallback; el aviso del log dice cómo resolverlo.
