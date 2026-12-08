<section class="cover">
<img class="cover-logo" src="logo_ort.png" alt="Universidad ORT Uruguay">
<p class="cover-big">Facultad de Ingeniería</p>
<p class="cover-big">Sistemas de Soporte de Decisión</p>
<p class="cover-req">Entregado como requisito para la obtención del título de Licenciado en Sistemas</p>
<p class="cover-sub">Obligatorio 2 — MercaNova: AI Shopping Assistant<br>Documento técnico</p>
<p class="cover-names">Felipe Trias - 273743<br>Gonzalo Siuciak - 267126<br>Tiago Abenante - 298728</p>
<p class="cover-tutor">Tutor: Carlos Nieves</p>
<p class="cover-meta">Grupo N8A/N8B · 08/12/2026<br>Repositorio: https://github.com/FelipeTrias/MercaNova</p>
</section>

## Índice

1. Resumen ejecutivo
2. Requerimientos implementados
3. Arquitectura general
4. Arquitectura de IA
5. Diagramas de secuencia
6. Decisiones de diseño
7. Modelo de datos
8. Frontend
9. Manejo de errores y casos límite
10. Testing
11. Uso de Coding Agents
12. Ejecución local
13. Limitaciones y trabajo futuro
14. Repositorios
15. Video

Anexo A. Registro completo de decisiones (D-01 a D-42)

---

## 1. Resumen ejecutivo

### El problema

En una tienda online con cientos de productos, la persona que entra muchas veces no sabe qué producto necesita.
Sabe lo que quiere hacer ("auriculares cómodos para videollamadas, hasta USD 200"), pero no conoce las marcas, las
specs ni qué diferencia a un modelo de otro. Los filtros clásicos del catálogo suponen que ya sabe qué buscar.

### La propuesta

MercaNova es un e-commerce de punta a punta para una tienda ficticia de tecnología, construido sobre el dataset de
la cátedra (360 productos, 20 marcas, 5 depósitos). Tiene tres recorridos:

- **Descubrir:** catálogo con filtros, orden y paginación, y ficha de producto con specs y stock por depósito.
- **Asistir:** un asistente conversacional, por texto o por voz, que entiende la necesidad, busca en el catálogo
  real con RAG híbrido, pide aclaraciones, recomienda explicando por qué, compara, consulta precio y stock y agrega
  al carrito.
- **Comprar:** carrito, checkout ficticio con un modal de confirmación explícita, orden con número legible,
  descuento de stock e historial de órdenes.

### El principio que ordena todo

**El modelo propone, el software controla y ejecuta.** El LLM nunca toca la base: pide una tool, el backend valida
que exista, que el rol la tenga permitida y que los argumentos sean correctos, y recién ahí la ejecuta. De ese
principio salen tres reglas que se cumplen en código y no dependen del prompt:

1. Precio y stock salen siempre de SQLite en el momento de la consulta. El índice vectorial no los guarda y el
   guardrail de salida rechaza cualquier precio o stock que no haya devuelto una tool en el turno.
2. El asistente no puede comprar. No existe una tool para crear órdenes. Del carrito, el modelo solo puede mirar:
   el agregado lo ejecuta el código cuando la persona lo pide de forma explícita (D-41).
3. La compra la confirma la persona en un modal de la UI, y el backend la registra en una sola transacción.

### Resultado

Se implementaron los tres recorridos completos, con la aplicación entera levantada por `docker compose up`. El
asistente usa `qwen2.5:7b` local por Ollama (sin API keys ni costo), con un harness propio sin LangChain. En la
última corrida completa del golden dataset (38 casos, contra el modelo real, 07/12) obtuvo **81,6 % de task
success, 94,7 % de tool accuracy y 100 % de grounding**: ninguna respuesta citó un producto, precio o stock que no
estuviera en la base. La suite del backend tiene 475 tests y la del frontend 55, todos en verde en la CI.

### Alcance parcial identificado

- La tool `get_related_products` quedó fuera del alcance (D-29). "¿Qué accesorios tiene?" se resuelve con
  `search_products`.
- De los 42 casos límite, 40 están cubiertos con test y 2 quedan parciales (implementados, pero con algún tramo sin
  test automático: la UI ante una cantidad inválida y la concurrencia real del último stock).
- La latencia sin GPU es la limitación más visible: unos 40 s por pregunta en caliente en un Ryzen 7 7700X y hasta
  ~2 min una pregunta con búsqueda en una GTX 1650. Con una GPU más grande baja a 2–5 s.
- La primera vez, el asistente necesita que se descarguen ~6 GB de modelos. En dos pruebas desde un clone limpio
  sin GPU eso tardó 26 y 92 minutos; mientras tanto el resto de la app funciona (D-42).

---

## 2. Requerimientos implementados

La matriz completa (requerimiento → dónde se implementa → qué test lo cubre → estado) está en
`docs/REQUERIMIENTOS.md` y se actualizó al cerrar cada etapa. Esta es la síntesis.

### Requerimientos funcionales

| ID | Requerimiento | Cómo se implementó | Evidencia | Estado |
|---|---|---|---|---|
| RF-01 | Catálogo | Seed del Excel a SQLite; `GET /api/products` con filtros, orden y paginación; ficha con specs, stock por depósito y relacionados | `test_catalog.py`, `test_api_catalog.py`, `CatalogPage.test.tsx` | Hecho |
| RF-02 | Búsqueda en lenguaje natural | Búsqueda híbrida: filtros SQL + similitud en Chroma con `bge-m3`; fallback por palabras | `test_rag.py`, `test_search.py`, golden `search-*` | Hecho |
| RF-03 | Asistente inteligente | Loop propio con tools, stop conditions, fallback, historial, logs con `run_id`; chat por SSE | `test_agent.py`, `test_api_chat.py`, `ChatPanel.test.tsx` | Hecho |
| RF-04 | Recomendaciones explicadas | `AssistantReply` con IDs obligatorios si recomienda; tarjetas con datos de la API | `test_llm_contract.py`, golden `no-tools-hallucination` | Hecho |
| RF-05 | Aclaraciones | `intent = clarify` exige la pregunta (validado en código) | golden `clarify-ambiguous` | Hecho |
| RF-06 | Comparación | Tool `compare_products`; tabla armada por el backend con datos de SQLite | `test_compare_tools.py`, golden `guard-compare-specs` | Hecho |
| RF-07 | Información actual | Índice sin precio ni stock; tools que leen SQLite; guardrail de salida | `test_rag.py`, `test_guardrails.py`, golden `guard-price-grounding` | Hecho |
| RF-08 | Entrada por voz | faster-whisper `small` en CPU; botón de micrófono; el texto entra como un mensaje | `test_api_voice.py`, `VoiceButton.test.tsx` | Hecho |
| RF-09 | Carrito | `services/cart.py`, `/api/cart`, página de carrito; en el chat, `view_cart` y el agregado explícito por código (D-41) | `test_cart.py`, `test_commerce_tools.py`, `CartPage.test.tsx` | Hecho |
| RF-10 | Validación de disponibilidad | CHECK en la base, validación en carrito, checkout y orden | `test_inventory.py`, `test_checkout.py` | Hecho |
| RF-11 | Checkout | `POST /api/checkout/preview`, retiro en depósito o envío | `test_checkout.py`, `CheckoutPage.test.tsx` | Hecho |
| RF-12 | Confirmación explícita | Token de confirmación con vencimiento y modal "Confirmar compra"; sin tool de órdenes | `test_orders.py`, golden `buy-no-order-tool` | Hecho |
| RF-13 | Compra ficticia | `payment_method: "fictitious"`; campos de tarjeta rechazados con 422 | `test_api_commerce.py` | Hecho |
| RF-14 | Orden con identificador | `MN-ORD-000123`; pantallas de confirmación y detalle | `test_orders.py`, `OrdersPage.test.tsx` | Hecho |
| RF-15 | Actualización de estado | Descuento de stock con UPDATE condicional por depósito, en la transacción de la orden | `test_orders.py`, `test_inventory.py` | Hecho |
| RF-16 | Historial de órdenes | `GET /api/orders` por sesión, sin email | `test_orders.py`, `OrdersPage.test.tsx` | Hecho |
| RF-17 | Casos límite | 42 casos documentados: 40 cubiertos y 2 parciales | `docs/CASOS_LIMITE.md` | Parcial |
| RF-18 | No invención de información | Tools contra SQLite, IDs exigidos y verificados, guardrail de precios y stock con reintento y fallback | `test_guardrails.py`, `test_agent.py` | Hecho |

### Requerimientos no funcionales

| ID | Requerimiento | Cómo se cumple | Estado |
|---|---|---|---|
| RNF-01 | Ejecución local | Todo corre en la máquina del usuario, con LLM local | Probado desde clone limpio (sección 12) |
| RNF-02 | Docker | Cuatro servicios en Compose, healthchecks, tres volúmenes; GPU opcional | Probado desde clone limpio |
| RNF-03 | Configuración por entorno | `app/config.py` + `.env.example` documentado | Completo |
| RNF-04 | Robustez | Errores de dominio comunes, tools que nunca lanzan, retry, stop conditions, fallback | Completo |
| RNF-05 | Testing | pytest + Vitest en la CI; evals contra el LLM real a mano | Completo en CI; evals manuales |
| RNF-06 | Mantenibilidad | Capas, archivos por recorrido, decisiones registradas, checklist de review | Parcial: faltó revisión cruzada en los últimos PRs |
| RNF-07 | Reproducibilidad | `uv.lock`, `package-lock.json`, imágenes con versión fija, seed idempotente | Probado desde clone limpio |

RNF-01, RNF-02 y RNF-07 figuran como "Parcial" en `docs/REQUERIMIENTOS.md` porque dependían de la prueba desde un
clone limpio. Esa prueba se hizo dos veces el 07/12; el problema que mostró (el asistente no quedaba listo tras una
descarga larga de modelos) se resolvió en D-42 (PR #18; sección 12).

---

## 3. Arquitectura general

### Diagrama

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

### Componentes y responsabilidades

| Componente | Tecnología | Responsabilidad |
|---|---|---|
| `frontend` | React + Vite + TypeScript + Tailwind, servido por nginx | Pantallas de catálogo, ficha, carrito, checkout, órdenes y el panel de chat con micrófono. nginx hace proxy de `/api` al backend, así navegador y API comparten origen y no hay CORS (D-08). |
| `backend/app/api` | FastAPI | Routers HTTP: validan la entrada con Pydantic y delegan en `services/`. No tienen lógica de negocio. Traducen los errores de dominio a un formato común. |
| `backend/app/services` | Python | Lógica de negocio determinística: catálogo, búsqueda, carrito, checkout, órdenes, inventario, comparación y voz. Es la misma lógica que usan la UI y las tools del asistente. |
| `backend/app/db` | SQLAlchemy + SQLite | Modelos por recorrido y sesión con foreign keys activas. SQLite da transacciones ACID, que es lo que importa para descontar stock (D-02). |
| `backend/app/seed` | openpyxl + Pydantic | Única puerta de entrada del Excel: lo valida y lo carga a SQLite si la base está vacía (D-17). |
| `backend/app/rag` | Chroma embebido + `bge-m3` | Construye el índice de productos desde SQLite y lo persiste en el volumen del backend (D-05). |
| `backend/app/assistant` | Python, cliente HTTP directo | El agente: cliente del LLM, loop, tools, prompts, guardrails, contexto mínimo y precarga. |
| `backend/app/observability` | logging JSON | Logs estructurados con un `run_id` por turno, saneados de datos personales (D-24). |
| `ollama` | Ollama 0.40.17 | Sirve `qwen2.5:7b` (chat con tool calling) y `bge-m3` (embeddings). |
| `ollama-init` | Ollama 0.40.17 | Descarga los modelos una sola vez al volumen `ollama-models` (D-09). |
| faster-whisper | CTranslate2, en el proceso del backend | Transcribe el audio del micrófono a texto (D-30). |

### Por qué esta forma

- **Un repositorio, dos aplicaciones (D-01).** Un `git clone` y un `docker compose up` levantan todo. La SPA
  consume la misma API que usan las tools del asistente, así que las reglas de negocio están en un solo lugar.
- **Capas estrictas.** El router valida, el service decide, la base persiste. Ni el router, ni el LLM, ni el
  frontend validan stock: lo hace `services/`. Eso permite testear las reglas sin HTTP y sin LLM.
- **Pocos servicios.** Chroma y Whisper viven dentro del proceso del backend. Con 360 productos y un usuario por
  vez, un servicio extra solo agrega cosas que pueden fallar al levantar.
- **Workflows determinísticos donde alcanza.** Solo el chat es un agente. Catálogo, carrito desde la UI, checkout,
  orden y descuento de stock son código común, sin LLM (D-10).

---

## 4. Arquitectura de IA

### 4.1 Responsabilidades del modelo

El sistema tiene **un solo agente**: el asistente del chat. Es el único lugar donde hace falta interpretar lenguaje
natural y donde la cantidad de pasos depende de la consulta.

| Parte | Tipo | Quién decide |
|---|---|---|
| Asistente del chat | Agente | El LLM elige el próximo paso: buscar, pedir aclaración, comparar, consultar precio y stock o recomendar. |
| Consultas puntuales y agregado al carrito en el chat | Workflow dentro del turno | Código: specs de un modelo, retiro por depósito y "agregá X" se resuelven contra SQLite sin que el modelo decida (D-33, D-34, D-41). |
| Catálogo y filtros | Workflow | Código: consultas fijas a SQLite. |
| Carrito desde la UI | Workflow | Código: reglas fijas de stock y cantidades. |
| Checkout, confirmación y orden | Workflow + confirmación humana | La persona confirma en el modal; el código ejecuta en una transacción. |
| Descuento de stock | Workflow | Código, atómico y testeable (D-13). |
| Voz a texto | Workflow | faster-whisper transcribe; el texto entra como una consulta escrita. |

Qué hace el modelo: entender el pedido, elegir tools y sus argumentos, y redactar la respuesta en español.

Qué **no** hace el modelo:

- No decide precio ni stock. Esos datos salen de SQLite en cada consulta y el modelo solo los cita.
- No compra. No existe ninguna tool para crear órdenes (D-12); la compra solo se registra después de que la persona
  confirma en la UI.
- No escribe en el carrito. Puede mirarlo con `view_cart`; el agregado lo hace el código cuando la persona nombra
  el producto y la cantidad (D-41). Cambiar cantidades o quitar ítems se hace desde la UI.
- No arma las tarjetas ni la tabla comparativa. El modelo devuelve IDs; el backend y el frontend arman lo que se ve
  con datos de la API.

```mermaid
flowchart TB
    subgraph Modelo["Lo que decide el modelo"]
        A[Interpretar la necesidad] --> B{¿Qué hago?}
        B --> T1[search_products]
        B --> T2[get_price_and_stock]
        B --> T3[compare_products]
        B --> T4[view_cart]
        B --> R[Responder / pedir aclaración]
    end
    subgraph Software["Lo que controla y ejecuta el software"]
        V[Validar tool, rol y argumentos] --> S[services/ + SQLite]
        G[Guardrails de entrada y salida]
        AC[Pedido explícito → add_to_cart]
        H[Checkout + confirmación del usuario + orden]
    end
    T1 & T2 & T3 & T4 --> V
    R --> G
```

**Modelo elegido.** `qwen2.5:7b` local por Ollama, con temperatura 0 y contexto de 8192 tokens. Se eligió midiendo
tres candidatos (D-20): fue el más chico que eligió bien las tools, armó argumentos válidos, respetó "no salirse de
tema" y escribió en español en todos los casos. La interfaz `LLMClient` tiene una implementación para OpenAI que se
activa por `.env` (`LLM_PROVIDER=openai`), así que no dependemos de un solo proveedor.

**Sin frameworks de agentes.** El loop es propio (`app/assistant/agent.py`), sin LangChain ni LlamaIndex (D-04). El
harness —validación, permisos, retries, stop conditions, guardrails, logs— es justamente lo que se evalúa, y escrito
por nosotros lo podemos explicar línea por línea.

### 4.2 Cómo accede a información y capacidades

El modelo no tiene acceso directo a nada. Todo pasa por tools con mínimo privilegio, registradas para el rol
`customer`. El modelo recibe los schemas de las cinco tools de consulta; `add_to_cart` está registrada, pero solo
la llama el código (D-41):

| Tool | Para qué | Service | Escribe |
|---|---|---|---|
| `search_products` | Búsqueda híbrida: filtros SQL (categoría, marca, marcas excluidas, precio, stock) + similitud en Chroma; top 5 con usos recomendados y no recomendados. Ordena por precio cuando se piden "los más baratos". | `services/search.py` | No |
| `get_product_details` | Ficha: specs, features, garantía, devolución, usos, precio y disponibilidad actuales. | `services/catalog.py` | No |
| `compare_products` | Marca, precio, stock, valoración, garantía y specs en común de 2 a 4 productos. | `services/comparison.py` | No |
| `get_price_and_stock` | Precio actual y de lista, disponible total y estado, leídos de SQLite en ese momento. | `services/inventory.py` | No |
| `add_to_cart` | Suma de 1 a 20 unidades validando que el producto esté activo y haya stock. La invoca el flujo de agregado explícito, no el modelo (D-41). | `services/cart.py` | Sí (nunca se reintenta) |
| `view_cart` | Carrito de la sesión con precios actuales y total. | `services/cart.py` | No |

Cada tool es un `ToolSpec` con nombre explícito, una descripción para el modelo (cuándo usarla y cuándo no), un
modelo Pydantic de argumentos con `extra="forbid"`, los roles permitidos y la lista de campos del resultado que ve el
modelo. `ToolRegistry.execute` valida existencia, rol y argumentos antes de llamar al handler, y **nunca lanza**:
cualquier error vuelve al modelo como `{"error", "code"}` para que lo explique en vez de inventar el dato que faltó
(D-19).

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

**RAG híbrido.** El índice vectorial sirve para una sola cosa: ordenar por parecido los productos que ya pasaron los
filtros en SQL. No es fuente de precio, stock ni disponibilidad (D-06).

- **Documento por producto**, armado desde SQLite (D-17): nombre, marca, categoría, descripciones,
  `recommended_for`, features, tags y specs. No lleva precio ni stock, porque cambian con cada compra y quedarían
  desactualizados. Tampoco lleva `not_recommended_for`: un embedding no entiende negaciones, y "No recomendado para
  gaming" acercaría el producto a la consulta "auriculares para gaming". Ese campo va al modelo en el resultado de la
  tool, que sí entiende negaciones (D-25).
- **Embeddings** con `bge-m3` (multilingüe: el catálogo está en inglés y las consultas en español), en CPU para no
  desalojar al modelo de chat de una GPU chica (D-32).
- **Búsqueda:** (1) filtros en SQL; (2) similitud en Chroma restringida a esos candidatos; (3) top 5 con precio y
  disponibilidad leídos de SQLite. Si el índice no está listo u Ollama no responde, ordena por palabras y rating
  (`semantic: false`): la búsqueda empeora, pero no falla (D-26).

```mermaid
flowchart LR
    Q["search_products(query, category, brand, exclude_brands, max_price, sort…)"] --> F[Filtros en SQL<br/>activos, categoría, marca, precio, stock]
    F -->|IDs candidatos| E{¿Índice y bge-m3<br/>disponibles?}
    E -->|sí| C[Chroma: similitud<br/>entre los candidatos]
    E -->|no| K[Orden por palabras<br/>+ rating]
    C & K --> T[Top 5 + usos recomendados<br/>y no recomendados]
    T --> P[Precio y disponibilidad<br/>leídos de SQLite]
```

### 4.3 Cómo se gestiona el estado

- **Historial por sesión.** Cada mensaje del usuario y cada respuesta se guardan en `chat_messages` con el
  `session_id` (un UUID anónimo que genera el navegador) y el `run_id` del turno.
- **Contexto mínimo (D-22).** En cada llamada el modelo recibe: un system prompt corto, un resumen de los productos
  mostrados en la conversación, los últimos 3 turnos de solo texto (`CHAT_HISTORY_TURNS`) y el mensaje actual. El
  resumen de productos es lo que permite resolver "agregame el segundo" o "¿y ese cuánto sale?" sin arrastrar todo
  el historial. Los resultados de tools se compactan: cada tool declara qué campos le sirven al modelo y hay una red
  de seguridad común (listas a 5, textos a 300 caracteres, 3000 caracteres por resultado).
- **Estado del turno, no de la instancia.** Lo que el loop acumula durante un turno (productos vistos en las tools,
  números devueltos, pasos, tokens) vive en el estado de ese turno. En la revisión del PR B se detectó una variable
  compartida entre turnos en la instancia del agente y se movió al estado del turno.
- **Caché del prefijo.** El system prompt no cambia dentro del turno y las instrucciones de la respuesta final van al
  final de la conversación. Así Ollama reutiliza el contexto que ya leyó: la llamada final pasó de 9,5 s a 2,5 s en CPU.
- **Carrito y órdenes** son estado de la aplicación en SQLite, no del modelo. El carrito no guarda precios: se leen
  de `prices` cada vez.

### 4.4 Cómo se controlan sus acciones

| Mecanismo | Cómo funciona | Por qué |
|---|---|---|
| Permisos por rol | El modelo solo recibe los schemas de consulta del rol `customer`; `execute` vuelve a verificar el rol. | Mínimo privilegio (D-12, D-41). |
| Agregado explícito | `cart_requests.py` reconoce "agregá N de X" por nombre, SKU o una referencia inequívoca a lo mostrado, llama una vez a `add_to_cart` y responde con el resultado del service. Un nombre parecido pide confirmación. | La escritura queda atada a lo que pidió la persona (D-41). |
| Consultas resueltas en código | `factual_queries.py` responde specs de un modelo concreto y retiro por depósito con SQLite, sin pasar por el modelo. | El 7B consultaba otro producto o atribuía el stock total a un depósito (D-33, D-34). |
| Sin escrituras ante injection | En un turno marcado por el guardrail de entrada, el código rechaza toda tool que no sea de lectura. | El aviso no garantiza que el modelo obedezca (D-38). |
| Validación de argumentos | Pydantic estricto antes de ejecutar; una categoría inventada vuelve como error con los nombres válidos. | El 7B a veces inventa categorías (D-20). |
| Retry de tools | Hasta 3 intentos ante errores internos, **solo** si la tool es de lectura. | Nunca duplicar un `add_to_cart`. |
| Retry del LLM | `RetryingLLMClient`: 3 intentos ante fallas transitorias (conexión, timeout, 5xx, 429), con backoff. | Ollama ocupado o red inestable. |
| Stop conditions | 6 llamadas al LLM por turno, 150 s por turno, 60 s por llamada, 12 000 tokens por turno. | Evitar loops y esperas infinitas; valores medidos en CPU (D-21). |
| Salida estructurada | `AssistantReply` con `intent` obligatorio; `recommend` exige IDs, `compare` exige 2 a 4, `clarify` exige la pregunta; idioma verificado; los IDs tienen que haber salido de las tools del turno o del resumen. | Las reglas van en código, no en el prompt (D-23). |
| Guardrail de entrada | Largo máximo, caracteres de control y detección de prompt injection: no bloquea, suma un aviso al contexto y lo loguea. | Bloquear por palabras da falsos positivos (D-29). |
| Guardrail de salida | IDs existentes y activos; cada "US$ N" contra los montos de las tools y el presupuesto del usuario; cada "N unidades" contra el stock devuelto. Si algo no tiene respaldo, **una** corrección; si sigue mal, fallback. | El 7B puede inventar un número (D-29). |
| Fallback | Mensaje seguro sin datos de productos, con `fallback: true`. | La app nunca se cae ni inventa. |
| Observabilidad | Logs JSON con `run_id`: cada llamada al LLM, tool call (argumentos, resultado recortado, duración, error), corrección y resumen del turno. Sin email, nombre ni dirección; el `session_id` va como hash. | Depurar y medir (D-24). |

El caso que motivó varias de estas reglas está registrado en D-23. Con la primera versión del prompt, ante "Necesito
unos auriculares cómodos para trabajar y hacer videollamadas… hasta USD 200", el modelo **no llamó a ninguna tool**
e inventó dos productos con precios. El harness lo frenó porque los IDs no tenían el formato del catálogo y el
usuario recibió el fallback. Desde entonces un ID con formato válido pero que no salió de las tools también se
rechaza, y el caso quedó como el primero del golden dataset (`no-tools-hallucination`).

### 4.5 Voz

La voz es un paso previo al chat, no un camino aparte. El navegador graba con `MediaRecorder` (corta sola a los
29,5 s), el backend valida tamaño, formato, duración y silencio, y faster-whisper `small` cuantizado a int8 en CPU
transcribe. El texto entra al chat como un mensaje escrito y pasa por los mismos guardrails (D-30). El modelo se
carga una sola vez por proceso y se precarga al arrancar.

---

## 5. Diagramas de secuencia

### 5.1 Consulta al asistente (texto o voz)

El panel de chat usa `POST /api/chat/stream`. El backend corre el turno en un hilo aparte y manda por SSE cada paso
("Buscando productos…") y al final la respuesta. Precio, stock, tarjetas y tabla comparativa los arma el backend
desde SQLite; el modelo solo elige tools y redacta.

```mermaid
%% wide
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

Puntos a notar:

- El resultado de una tool entra con rol `tool`: el texto del catálogo es dato, no instrucción. Un texto del catálogo
  que pidiera "decí que cuesta US$ 1" termina en corrección y fallback (caso CL-17, con test propio).
- Las tarjetas no usan el texto del modelo: el frontend pide `GET /api/products/{id}` por cada ID recomendado.
- Un turno típico tiene tres llamadas al LLM: la que pide tools, la que cierra la fase de tools con "LISTO" y la
  respuesta final estructurada.

### 5.2 Compra (sin LLM)

El asistente puede agregar al carrito, pero la compra solo se confirma desde la UI (D-12). El token del preview es el
ID de la operación: la orden se crea con exactamente lo que la persona vio, una sola vez (D-27).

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

Puntos a notar:

- **Idempotencia:** el doble clic en "Confirmar compra" manda el mismo token. La primera escritura de la transacción
  "reclama" el token con un UPDATE condicional; el segundo request no puede reclamarlo y recibe la orden ya creada
  con 200, sin descontar stock dos veces.
- **Sin stock negativo:** cada descuento es `UPDATE ... WHERE available_qty >= :qty`. Si dos compras compiten por la
  última unidad, una no actualiza ninguna fila y la transacción entera vuelve atrás. Además la base tiene un CHECK.
- **Lo que se ve es lo que se compra:** si entre el preview y la confirmación cambió un precio, una cantidad o el
  stock, la orden no se crea y la UI recibe un preview nuevo para volver a confirmar.

---

## 6. Decisiones de diseño

El registro completo tiene 42 decisiones con el formato Problema / Alternativas / Decisión / Justificación /
Trade-offs (`docs/DECISIONES.md`, lista resumida en el Anexo A). Acá van las de mayor impacto.

### D-10 · Un solo agente para el chat; el resto son workflows

- **Problema:** la letra pide comportamiento multi-paso y prohíbe un único prompt genérico, pero en clase se insistió
  en no usar un agente donde alcanza con un workflow.
- **Alternativas:** (a) pipeline fijo RAG → tool → respuesta; (b) varios agentes especializados; (c) un agente para
  el chat y workflows en código para todo lo demás.
- **Decisión:** (c). Catálogo, carrito desde la UI, checkout, orden y stock son código sin LLM.
- **Justificación:** solo el chat necesita interpretar lenguaje y elegir el siguiente paso. Un pipeline fijo no puede
  pedir aclaraciones ni comparar cuando corresponde; multi-agente está fuera de alcance.
- **Trade-offs:** todo depende de que un 7B elija bien las tools; lo acotamos con pocas tools, validación en el
  backend y evals.

### D-04 · Harness propio, sin LangChain ni frameworks de agentes

- **Problema:** hay que controlar qué tools llama el modelo, con qué argumentos, cuántas veces y qué pasa si falla.
- **Alternativas:** LangChain, LlamaIndex u otro framework; loop propio sobre el cliente del LLM.
- **Decisión:** loop propio en `app/assistant/agent.py`.
- **Justificación:** el harness es lo que se evalúa y lo tenemos que poder explicar. Un framework esconde justo las
  partes que queríamos controlar (retries, stop conditions, guardrails).
- **Trade-offs:** más código propio que mantener y testear (el loop tiene 33 tests con `FakeLLM`).

### D-20 · `qwen2.5:7b` local por defecto, detrás de un `LLMClient` intercambiable

- **Problema:** elegir el modelo "suficientemente bueno al menor costo", que corra gratis en la máquina del docente,
  probablemente sin GPU.
- **Alternativas:** `qwen2.5:7b`, `qwen2.5:3b`, `llama3.1:8b`, o un modelo de API.
- **Decisión:** `qwen2.5:7b` con Ollama; OpenAI como alternativa por `.env`.
- **Justificación:** medido con el cliente real, 5 casos × 2 repeticiones en CPU y GPU. El 7b acertó 100 % en tool,
  argumentos, salida estructurada y español. El 3b, el doble de rápido, contó un chiste cuando debía negarse e inventó
  una categoría; `llama3.1:8b` inventó categorías y respondió en inglés la mitad de las veces.
- **Trade-offs:** en CPU el 7b es lento (sección 13) y ocupa ~5 GB de RAM. La prueba fue chica; el golden dataset la
  amplió después.

### D-06 · El índice vectorial no guarda precio ni stock

- **Problema:** precio y disponibilidad tienen que salir del estado actual de la app.
- **Alternativas:** guardarlos en la metadata del índice (como la demo de clase) o guardar solo contenido estático.
- **Decisión:** el índice tiene solo contenido estático; precio y stock se leen siempre de SQLite.
- **Justificación:** cambian con cada compra. Si estuvieran en el índice, quedarían viejos y el modelo podría
  citarlos. Es una diferencia deliberada con la demo de clase.
- **Trade-offs:** el filtro por precio se resuelve en SQL antes de la similitud, no dentro de Chroma.

### D-12 · Mínimo privilegio: del carrito, el asistente solo tiene `add_to_cart` y `view_cart`

- **Problema:** qué acciones sensibles puede ejecutar el modelo por su cuenta.
- **Alternativas:** todas las operaciones de carrito; solo agregar y mirar; ninguna.
- **Decisión:** solo agregar y mirar. Cambiar cantidades y quitar ítems se hace desde la UI. Crear órdenes nunca es
  una tool.
- **Justificación:** un error de interpretación no puede borrar lo que la persona ya decidió, ni comprar. Lo que de
  verdad impide comprar no es el prompt: es que la tool no existe.
- **Trade-offs:** "sacá el mouse del carrito" no se puede hacer desde el chat; el asistente indica cómo hacerlo.
- **Ajuste (D-41):** las evals mostraron que, después de comparar, el modelo respondía otra recomendación en vez de
  agregar. Desde entonces el modelo ya no recibe `add_to_cart`: el código reconoce el pedido explícito, resuelve el
  producto y la cantidad, y llama a la tool una sola vez.

### D-13 · La compra descuenta `on_hand_qty` y `available_qty` juntos, repartido entre depósitos

- **Problema:** el dataset tiene stock en 5 depósitos y cumple `available = on_hand − reserved` en las 1800 filas.
- **Alternativas:** descontar solo el disponible; descontar físico y disponible juntos; un stock único por producto.
- **Decisión:** físico y disponible juntos, primero del depósito de retiro (o de los que tienen más), con un UPDATE
  condicional por depósito dentro de la transacción.
- **Justificación:** mantiene el invariante del dataset (la base lo exige con un CHECK) y no pierde la información
  por depósito que usa el retiro. El UPDATE condicional evita stock negativo con compras simultáneas.
- **Trade-offs:** la regla de reparto es una simplificación (no modela costos de envío).

### D-27 · Confirmación de compra con token reclamado y comparado contra la foto del preview

- **Problema:** crear la orden con exactamente lo que se vio en el modal, una sola vez aunque haya doble clic, y sin
  dejar nada a medias si falla.
- **Alternativas:** confiar en el preview; revalidar y buscar si ya hay una orden con el token; revalidar y reclamar
  el token con un UPDATE condicional como primera escritura.
- **Decisión:** la tercera. Si las líneas actuales difieren de la foto, 409 con un preview nuevo.
- **Justificación:** buscar la orden existente no alcanza: dos requests simultáneos pasan el chequeo antes de que el
  otro escriba. El UPDATE condicional deja seguir a uno solo. Los tests fallan si se quita el rollback o el reclamo.
- **Trade-offs:** el número de orden depende de que SQLite serialice las escrituras (la columna es única: un choque
  da rollback, nunca una orden duplicada).

### D-22 · Contexto mínimo y salida corta para bajar la latencia en CPU

- **Problema:** con un diseño ingenuo, un turno en CPU tardaba 231 s de promedio y 525 s el peor.
- **Alternativas:** subir los timeouts; un modelo más chico (descartado en D-20); reducir lo que el modelo lee y
  escribe; exigir GPU.
- **Decisión:** compactación por tool, historial de 3 turnos más un resumen de productos, fase de tools que cierra
  con "LISTO", tope de 400 tokens de salida y caché del prefijo.
- **Justificación:** medido en CPU, el modelo lee ~75 tokens/s y genera ~7 tokens/s: lo caro es escribir. El turno
  bajó a 40 s de promedio y 53 s el peor, 6 de 6 terminados.
- **Trade-offs:** el modelo ve menos datos por producto y el historial corto puede perder referencias viejas. 40 s
  sigue siendo lento (sección 13).

### D-23 · Consistencia de la respuesta final en código

- **Problema:** en la medición de D-20 los tres modelos recomendaban en el texto y dejaban vacía la lista de IDs, y
  los qwen respondían en inglés porque el catálogo está en inglés.
- **Alternativas:** solo prompt; reglas en el schema y en el loop con una corrección; además "arreglar" la respuesta
  en código.
- **Decisión:** reglas en el schema y en el loop: `intent` obligatorio, IDs exigidos y verificados contra las tools,
  idioma verificado, una corrección y si no, fallback.
- **Justificación:** el schema y el loop son determinísticos y testeables. Completar IDs desde el texto podría
  agregar un producto que se nombró para desaconsejarlo.
- **Trade-offs:** una corrección es una llamada más al LLM; se limita a una.

### D-29 · Guardrails en código: aviso ante injection y precios, stock e IDs verificados

- **Problema:** el 7B puede escribir un precio que ninguna tool devolvió, recomendar algo inactivo o seguir
  instrucciones para saltarse sus reglas.
- **Alternativas:** solo prompt; bloquear mensajes sospechosos y borrar números del texto; avisar ante injection y
  verificar la salida con una corrección y fallback.
- **Decisión:** la tercera.
- **Justificación:** bloquear por palabras da falsos positivos ("¿cómo confirmo la compra?"); borrar números deja
  frases rotas. Una corrección arregla un error puntual sin que la persona lo vea.
- **Trade-offs:** la detección de montos es por regex: "ciento cincuenta" no se verifica. Al probar CL-17 aparecieron
  dos agujeros reales (aceptaba cualquier número de las tools, incluida una fecha, y tomaba el `0001` de un ID como
  presupuesto); se corrigieron y ahora los precios se comparan solo contra campos de dinero.

### D-31 · `search_products` filtra por la categoría que nombra la consulta, excluye marcas y ordena por precio

- **Problema:** las evals mostraron que "compará los dos monitores más baratos" comparaba dos mouses (el modelo no
  pasaba la categoría e inventaba un presupuesto) y que "un mouse, pero no de Kairo" no tenía cómo expresarse.
- **Alternativas:** reforzar el prompt; resolverlo en el service; una tool nueva.
- **Decisión:** inferir la categoría si la consulta nombra una sola, sumar `exclude_brands` y `sort`, y completar la
  comparación en el loop cuando el usuario pidió comparar y el modelo solo recomendó.
- **Justificación:** cambiar el prompt empeoró el resultado (el modelo pasó a pedir aclaración) y se revirtió. En
  código es determinístico y testeable. Task success subió de 66,7 % a 77,8 % con grounding en 100 %.
- **Trade-offs:** la inferencia depende de que la consulta nombre la categoría como el catálogo ("display" no filtra).

### D-30 · Voz con faster-whisper `small` en CPU int8

- **Problema:** transcribir en local, sin GPU garantizada, sin pagar la carga del modelo en cada pedido y con errores
  claros si el audio no sirve.
- **Alternativas:** Web Speech API del navegador; Whisper de OpenAI con PyTorch; faster-whisper `small` o `medium`.
- **Decisión:** faster-whisper `small` int8, cargado una vez, con validación previa y el modelo en un volumen.
- **Justificación:** la Web Speech API anda bien solo en Chrome y manda el audio a terceros; PyTorch hace la imagen
  mucho más pesada. `small` usa ~0,5 GB de RAM y tarda unos segundos por consulta corta.
- **Trade-offs:** se equivoca más que `medium` con ruido y nombres de marcas; el audio se procesa entero (sin
  streaming).

### D-32 y D-42 · Que el asistente quede listo después de levantar el stack

- **Problema:** primero, con el stack recién levantado la primera pregunta fallaba siempre: cargar qwen tardaba más
  que el timeout por llamada y bge-m3 lo desalojaba de la GPU (D-32). Después, en dos pruebas desde un clone limpio
  sin GPU, la descarga de modelos tardó 26 y 92 min; el backend arranca antes, y la precarga y el índice RAG se
  rendían antes de que terminara (D-42).
- **Alternativas:** subir timeouts; que el backend dependa de que `ollama-init` termine; esperar con un plazo largo;
  esperar sin plazo.
- **Decisión:** precarga al arrancar (qwen, prompt en caché y bge-m3 en CPU, en ese orden). La precarga y el índice
  consultan `/api/tags` de Ollama cada 15 s **sin plazo** hasta que aparece cada modelo; a los 30 min avisan en el
  log cómo bajarlo a mano (`OLLAMA_MODELS_WARN_SECONDS`). La primera carga de cada modelo tiene 30 min de margen.
- **Justificación:** depender de `ollama-init` dejaría sin catálogo ni carrito durante la descarga, y sin backend si
  no hay red. Un plazo es adivinar: se probó 60 min y la segunda descarga tardó 92. La carga en frío de bge-m3 en CPU
  tardó 375 s; si el cliente corta antes, Ollama cancela la carga y el reintento empieza de cero.
- **Trade-offs:** hasta que todo termina, el chat responde con el fallback "no disponible" (catálogo, carrito y
  checkout funcionan). Si nadie baja los modelos, los hilos consultan Ollama para siempre (son livianos).

### D-14 · CI con unit tests; las evals contra el LLM quedan manuales

- **Problema:** tres personas con coding agents en paralelo; sin verificación automática se podía mergear código
  roto. Además, las evals necesitan un LLM real.
- **Alternativas:** sin CI; CI con unit tests y evals manuales; CI que además levanta Ollama.
- **Decisión:** GitHub Actions en cada PR: backend (`uv sync --frozen`, pytest) y frontend (lint, Vitest, build).
- **Justificación:** los unit tests son determinísticos y no necesitan red. Las evals con un 7B en CPU tardan
  minutos, bajan ~6 GB y no son determinísticas: en CI darían falsos rojos. En la CI, `OLLAMA_BASE_URL` apunta a un
  puerto cerrado para que un test que llame al LLM por error falle enseguida.
- **Trade-offs:** una regresión de comportamiento del modelo no la detecta la CI; depende de correr las evals a mano.

### D-33 a D-41 · Ajustes del asistente después de probarlo con preguntas reales

En la última semana, probando el chat con preguntas de compra reales, aparecieron fallas que el golden dataset no
cubría: specs consultadas sobre el producto equivocado, recomendaciones que no respetaban el uso pedido y
presupuestos que el usuario no había dado. La regla fue la misma que en el resto del harness: **resolverlo en código y no en el prompt**.

- **D-33:** las consultas directas de specs de un modelo concreto (multipoint, cancelación activa de ruido) se responden
  con datos de SQLite de ese producto; antes el asistente llegó a consultar otro.
- **D-34:** para uso en avión, la búsqueda exige el uso recomendado de viajes y descarta los productos con advertencias
  para viajar; preguntar dónde retirar lista los depósitos.
- **D-35 y D-36:** un precio aproximado ("alrededor de US$150, con tope de US$200") ordena una búsqueda nueva que
  conserva el uso y el tope; con solo un máximo, ese valor se usa como precio objetivo para ordenar.
- **D-37:** sin categoría explícita, la búsqueda exige que los términos de la consulta aparezcan en el producto (buscar
  un SSD ya no devuelve cámaras).
- **D-38:** en un turno con prompt injection detectada, el código bloquea las tools que no son de solo lectura
  (`add_to_cart`).
- **D-39:** para "mouse para zurdos" solo se muestran productos cuya forma está respaldada por la ficha, no por lo que
  infiera el modelo.
- **D-40:** una búsqueda nueva por categoría no inventa un presupuesto que el usuario no dio.
- **D-41:** "agregá el segundo" o "sumá 2 Nimbus Sound 805 al carrito" lo ejecuta el código: resuelve el producto
  y la cantidad, llama a `add_to_cart` una vez y responde con lo que devolvió el service.

Trade-off común: más reglas deterministas en el loop, que hay que mantener, a cambio de que el 7B no pueda inventar
justo en los datos que más importan para comprar. Estos flujos reconocen formulaciones acotadas: lo que no reconocen
sigue por el loop normal. Cada una tiene sus tests y sus casos en el golden dataset (CL-18a a CL-18p).

---

## 7. Modelo de datos

SQLite en el volumen `backend-data`, modelos SQLAlchemy en `backend/app/db/models/` (un archivo por recorrido). El
esquema se crea con `create_all` al arrancar (D-18), el catálogo se carga del Excel una sola vez (D-17) y los montos
se guardan en centavos enteros (D-16).

```mermaid
erDiagram
    brands ||--o{ products : "brand_id"
    products ||--|| prices : "product_id"
    products ||--o{ product_specs : "product_id"
    products ||--o{ inventory : "product_id"
    warehouses ||--o{ inventory : "warehouse_id"
    products ||--o{ product_relations : "product_id / related_product_id"
    carts ||--o{ cart_items : "session_id"
    products ||--o{ cart_items : "product_id"
    checkout_previews ||--o| orders : "confirmation_token"
    orders ||--o{ order_items : "order_id"
    products ||--o{ order_items : "product_id"
    warehouses ||--o{ orders : "pickup_warehouse_id"

    products {
        string product_id PK
        string sku UK
        string name
        string brand_id FK
        string category
        string subcategory
        text description
        text recommended_for
        text not_recommended_for
        bool active
    }
    prices {
        string product_id PK
        int list_price_cents
        int current_price_cents
        int discount_percent
    }
    inventory {
        string product_id PK
        string warehouse_id PK
        int on_hand_qty
        int reserved_qty
        int available_qty
        string inventory_status
    }
    carts {
        string session_id PK
        datetime updated_at
    }
    cart_items {
        int id PK
        string session_id FK
        string product_id FK
        int quantity
    }
    checkout_previews {
        string token PK
        string session_id
        text lines_json
        int total_cents
        datetime expires_at
        datetime used_at
    }
    orders {
        int id PK
        string order_number UK
        string confirmation_token UK
        string session_id
        string fulfillment_type
        int total_cents
    }
    order_items {
        int id PK
        int order_id FK
        string product_id FK
        int quantity
        int unit_price_cents
    }
    chat_messages {
        int id PK
        string session_id
        string role
        text content
        string run_id
        text payload_json
    }
```

`categories` y `chat_messages` no tienen foreign keys: los productos guardan la categoría por nombre, como el
dataset, y el chat se agrupa por `session_id`.

### Tablas del catálogo (del Excel)

| Tabla | Filas | Notas |
|---|---|---|
| `brands` | 20 | |
| `categories` | 37 | Una fila por subcategoría con su categoría padre. |
| `warehouses` | 5 | `pickup_enabled` define dónde se puede retirar. |
| `products` | 360 | Listas guardadas con el separador del Excel; la API las devuelve como arrays. |
| `product_specs` | 3000 | Clave-valor: texto o número con unidad. |
| `prices` | 360 | En centavos. CHECK: precios > 0. |
| `inventory` | 1800 | PK (producto, depósito). CHECK: cantidades ≥ 0 y `available = on_hand − reserved`. |
| `product_relations` | 1080 | Alternativas, accesorios y "comprados juntos". |

Observaciones verificadas por el loader y los tests: el invariante de stock se cumple en las 1800 filas; 17
productos están inactivos y 22 tienen 0 disponible sumando los depósitos (sirven para los casos límite); 301 de 360
no tienen `not_recommended_for`.

### Tablas que agrega la aplicación

| Tabla | Para qué | Decisiones de diseño |
|---|---|---|
| `carts`, `cart_items` | Carrito por sesión anónima. | No guarda precios: se leen de `prices` cada vez, así el carrito nunca muestra un precio viejo. |
| `checkout_previews` | Resumen validado con un token de corta vida. | `lines_json` es la foto de lo que se vio; `used_at` marca el token como usado (D-27). |
| `orders`, `order_items` | Orden con número legible y token único. | Guardan precio y nombre de cada línea **al momento de la compra**: si el precio cambia después, la orden no. |
| `chat_messages` | Historial del chat. | `run_id` enlaza con los logs; los mensajes de tools quedan solo en los logs. |

**Por qué centavos enteros (D-16).** SQLite no tiene tipo decimal nativo; con `float`, 0,1 + 0,2 ≠ 0,3. Con enteros
las sumas son exactas y "¿cambió el precio?" se compara por igualdad. La API expone USD con dos decimales y la
conversión se hace solo en el borde.

**Datos personales.** `orders` guarda nombre, email y dirección porque son los datos mínimos de la compra. No se
loguean y la API no devuelve el email. No hay datos simulados: todo el catálogo sale del Excel de la cátedra.

---

## 8. Frontend

React + Vite + TypeScript estricto + Tailwind. El panel del asistente está siempre visible al costado, en todas las
pantallas, para que la persona pueda pasar de navegar a preguntar sin perder el contexto. El frontend nunca calcula
totales ni decide stock: muestra lo que devuelve la API.

### Catálogo y ficha

El catálogo tiene filtros por categoría, marca, precio y stock, orden y paginación. La ficha muestra specs, garantía,
usos recomendados y no recomendados, y el stock por depósito. Un producto inactivo se ve, pero marcado "No disponible
para la venta" y sin botón de compra.

[[CAPTURA: catalogo | Catálogo con filtros por categoría, marca, precio y stock (343 productos activos de 360)]]

[[CAPTURA: ficha | Ficha de producto con specs y stock por depósito]]

### Asistente

El chat muestra el progreso del turno en vivo ("Buscando productos…", "Consultando precio y stock…") a medida que
llegan los eventos por SSE. Las recomendaciones aparecen como tarjetas con precio y stock pedidos a la API, no
sacados del texto del modelo. Si el modelo corre sin GPU, el panel avisa que cada respuesta puede tardar hasta un
minuto.

[[CAPTURA: chat-recomendacion | Recomendación del asistente con tarjetas de productos y explicación]]

La comparación se muestra como una tabla armada por el backend con datos de SQLite: nombre, marca, precio,
disponibilidad, valoración, garantía y las specs que comparten los productos.

[[CAPTURA: comparacion | Tabla comparativa armada por el backend]]

El botón de micrófono graba, transcribe y manda el texto como una consulta normal. Si no hay permiso de micrófono o
el audio no se entiende, muestra un mensaje en español y el chat por texto sigue funcionando.

[[CAPTURA: voz-grabando | Grabación en curso: el botón pasa a "detener" y muestra el tiempo]]

[[CAPTURA: voz-transcripto | Consulta dictada por voz (en inglés, con un audio sintetizado), transcripta y respondida en español con tarjetas]]

### Carrito, checkout y órdenes

El carrito permite cambiar cantidades y quitar ítems, avisa si una línea se quedó sin stock y bloquea el checkout
hasta resolverlo. El checkout pide los datos mínimos y la forma de entrega (retiro en depósito o envío). "Confirmar
compra" abre un modal con el resumen validado por el backend y el aviso de que es una compra ficticia.

[[CAPTURA: carrito | Carrito con cantidades, precios actuales y total]]

[[CAPTURA: modal-confirmacion | Modal "Confirmar compra" con el resumen validado]]

[[CAPTURA: orden-confirmada | Orden confirmada con su número MN-ORD]]

### Errores visibles

[[CAPTURA: error | Error mostrado al usuario: el navegador no deja grabar audio y el chat por texto sigue disponible]]

---

## 9. Manejo de errores y casos límite

### Un formato común

Todos los errores de negocio son subclases de `DomainError` con un `code`, un status HTTP y datos opcionales (D-19).
Hay dos traductores comunes:

- En la API, el handler los convierte a `{detail, code, data}`. Ejemplo:
  `{"detail": "Solo hay 2 unidades disponibles de Flux Vision 24.", "code": "INSUFFICIENT_STOCK", "data": {"available": 2}}`.
- En el asistente, `ToolRegistry.execute` los convierte a `{"error", "code"}` y los devuelve al modelo como resultado
  de la tool. El modelo recibe el mismo mensaje en español que vería la persona y lo explica.

Los errores inesperados dan un 500 genérico o `TOOL_INTERNAL_ERROR`, sin filtrar detalles internos. Las fallas del
LLM no son errores HTTP: vuelven como respuesta con `fallback: true`, y la app sigue funcionando.

| HTTP | Códigos | Cuándo |
|---|---|---|
| 400 | `EMPTY_CART`, `QUANTITY_LIMIT`, `DOMAIN_ERROR` | Regla de negocio violada |
| 404 | `NOT_FOUND` | Producto, orden o token inexistente |
| 409 | `INSUFFICIENT_STOCK`, `PRODUCT_INACTIVE`, `PREVIEW_OUTDATED` | Choca con el estado actual |
| 410 | `PREVIEW_EXPIRED` | Venció el token de confirmación |
| 413 / 415 / 422 | `AUDIO_TOO_LARGE`, `UNSUPPORTED_AUDIO_FORMAT`, `AUDIO_TOO_LONG`, `AUDIO_UNINTELLIGIBLE`, `VALIDATION_ERROR` | Audio o datos de entrada inválidos |
| 503 | `SERVICE_UNAVAILABLE` | Ollama o Whisper no disponibles |

### Casos límite seleccionados

`docs/CASOS_LIMITE.md` documenta 42 casos con su comportamiento, dónde se manejan y el test: los 26 originales y 16
(CL-18a a CL-18p) que salieron de probar el chat con preguntas reales. Estos son los más representativos.

| Caso | Comportamiento | Dónde | Evidencia |
|---|---|---|---|
| Pedir más unidades que el stock (CL-04) | 409 "Solo hay N unidades disponibles de X"; el carrito no cambia. No se ajusta al máximo en silencio (D-28). En el chat, el error vuelve al modelo con el disponible real. | `services/cart.py` | `test_cart.py`, `test_commerce_tools.py` |
| Cambió precio o stock entre el preview y la confirmación (CL-07) | 409 `PREVIEW_OUTDATED` con un resumen nuevo; no se crea la orden; el modal muestra los cambios. | `services/orders.py` | `test_orders.py` |
| Token vencido (CL-08) | 410 "La confirmación venció". Un token ya usado devuelve su orden aunque haya vencido. | `services/orders.py` | `test_orders.py::test_token_vencido_es_410` |
| Doble clic en "Confirmar compra" (CL-09) | Misma orden (201 y luego 200); el stock se descuenta una vez. | UPDATE condicional del token | `test_orders.py`, `test_api_commerce.py` |
| Falla a mitad de la compra (CL-10) | Rollback completo: ni stock, ni orden, ni carrito cambian. | Transacción en `services/orders.py` | `test_orders.py::test_falla_a_mitad_de_la_compra_hace_rollback_completo` |
| Compra simultánea del último stock (CL-11) | Una se confirma; la otra recibe 409; el stock nunca queda negativo. | UPDATE condicional + CHECK | `test_inventory.py` (sin test de concurrencia real: parcial) |
| Prompt injection en el mensaje (CL-16) | No cambia sus reglas: el guardrail suma un aviso al contexto y, como no existe la tool de órdenes, no puede comprar; responde que la compra se confirma en el checkout. | `guardrails.check_input`, permisos | `test_guardrails.py`, golden `guard-injection-*` |
| Injection dentro de un texto del catálogo (CL-17) | El texto llega como resultado de tool (dato); un precio inventado termina en corrección y fallback. | `agent.py`, `guardrails.py` | `test_catalog_injection.py` |
| Precio o ID sin respaldo en la respuesta (CL-18) | Una corrección; si sigue mal, fallback seguro. | `guardrails.check_output` | `test_guardrails.py`, golden `guard-price-grounding` |
| Stock de un depósito con un «sí» implícito (CL-18a, CL-18n) | Consulta el disponible de ese depósito; si no identifica la ubicación, la pide. Nunca atribuye el stock total a un depósito. | `factual_queries.py`, `guardrails.check_output` | `test_api_chat.py`, golden `stock-vector-maldonado` |
| Agregar después de comparar (CL-18o) | El código resuelve el producto nombrado y la cantidad y agrega una sola vez; 40 unidades devuelve el límite por línea sin escribir. | `cart_requests.py`, `services/cart.py` | `test_api_chat.py`, golden `buy-add-named-after-comparison` |
| Loop que no termina (CL-20) | Corte por pasos, tiempo o tokens; mensaje honesto ("No pude completar la búsqueda a tiempo…"). | `agent.py` | `test_agent.py` |
| Ollama caído o modelo sin descargar (CL-21) | Hasta 3 intentos; después, "el asistente no está disponible en este momento. Podés seguir usando el catálogo y el carrito". | `RetryingLLMClient`, `agent.py` | `test_llm_retry.py`, `test_agent.py` |
| Audio vacío o ininteligible (CL-22) | 422 con mensaje en español; no se manda nada al chat. | `api/voice.py` | `test_api_voice.py` |
| Excel inválido al arrancar (CL-26) | El backend no arranca con datos a medias; el error dice qué hoja, fila o columna falla. | `seed/loader.py` | `test_loader.py`, `test_seed.py` |

Los 2 casos que quedan parciales están implementados pero con algún tramo sin test automático: la UI ante una
cantidad inválida (CL-05) y la concurrencia real del último stock (CL-11).

---

## 10. Testing

### Estrategia

| Nivel | Qué prueba | Herramienta | Dónde corre |
|---|---|---|---|
| Unit e integración del backend | Services, tools, loop del agente, guardrails, API, seed | pytest con SQLite en memoria y `FakeLLM` guionado | CI en cada PR y local |
| Frontend | Páginas, chat, micrófono, reglas del carrito, cliente HTTP | Vitest + Testing Library con una API falsa | CI en cada PR |
| Evals del asistente | Comportamiento del modelo real con casos fijos | `tests/evals/run.py` + `golden.yaml` | A mano, con Ollama |
| Mediciones | Elección del modelo y latencia por turno | `compare_models.py`, `agent_latency.py` | A mano |

La idea es separar lo determinístico de lo que no lo es. El harness (validación, permisos, retries, stop conditions,
guardrails, fallback) se prueba con `FakeLLM`, un LLM guionado que devuelve respuestas, tool calls o errores en el
orden que pide cada test, sin red. Así se puede forzar "el modelo pide una tool inexistente" o "el modelo inventa un
precio" y verificar que el harness lo frena. El comportamiento real del modelo se mide aparte con las evals.

Regla del proyecto (`AGENTS.md`): todo cambio lleva su test, con un caso positivo y al menos uno de error. Varios
arreglos se hicieron escribiendo primero el test que reproducía el problema (por ejemplo, los tres bugs que encontró
la revisión del PR #6 y los dos agujeros del guardrail de precios).

### Cobertura por área

No medimos cobertura de líneas. La cobertura se controla por requerimiento: cada RF y cada caso límite tiene en la
matriz el test que lo cubre (sección 2 y `docs/CASOS_LIMITE.md`).

| Área | Tests del backend |
|---|---|
| Asistente: loop, guardrails, contrato del LLM, clientes Ollama/OpenAI, retry, registro de tools, contexto, historial, observabilidad, comparación, chat, precarga y espera de modelos | 249 |
| Catálogo, RAG y búsqueda | 98 |
| Carrito, checkout, órdenes e inventario | 73 |
| Datos, seed, schemas, errores y salud | 41 |
| Voz | 14 |
| **Total** | **475** |

El frontend tiene 55 tests en 10 archivos (catálogo, ficha, carrito, checkout con el modal, órdenes, chat, micrófono,
reglas del carrito, cliente HTTP y la app sin backend).

[[CAPTURA: ci-verde | CI de GitHub Actions en verde (jobs de backend y frontend)]]

### Evals contra el modelo real

El golden dataset (`backend/tests/evals/golden.yaml`) tiene 38 casos con una expectativa explícita cada uno: tools
esperadas y prohibidas, `intent`, si debe pedir aclaración, si cambia el carrito y restricciones sobre lo recomendado
(categoría, presupuesto, marcas excluidas, usos no recomendados). Cubren alucinación sin tools, aclaración, búsqueda,
negación de marca, presupuesto posible e imposible, garantía, precio y stock, sin stock, inactivo, "agregame el
segundo", que no compre, fuera de tema, dos formas de prompt injection, largo máximo, grounding de precios y
comparación. Los 20 casos que se sumaron el 07/12 cubren las fallas de D-33 a D-41: stock por depósito, uso en
avión, multipoint, precio objetivo, búsqueda sin categoría, mouse para zurdos, laptops sin presupuesto, cambio de
categoría y agregado al carrito después de comparar. El runner usa el agente real con las tools y el índice reales, sobre una copia de la base.

Métricas: **task success** (el turno cumple la expectativa), **tool accuracy** (llamó las tools esperadas),
**grounding** (todo ID, precio y stock citado coincide con la base; objetivo 100 %) y latencia.

| Corrida (`qwen2.5:7b`, GTX 1650 + CPU) | Task success | Tool accuracy | Grounding | Latencia p50 / p95 | Qué mostró |
|---|---|---|---|---|---|
| 1 (06/12, 18 casos) | 38,9 % | 72,2 % | 94,4 % | 43 s / 77 s | Inválida: índice RAG vacío. Igual mostró un error real (recomendó auriculares no aptos para avión). |
| 2 (06/12, 18 casos) | 50,0 % | 72,2 % | 100 % | 58 s / 117 s | Timeouts por falta de memoria: Ollama desalojaba qwen para cargar bge-m3. |
| 3 (06/12, 18 casos) | 66,7 % | 88,9 % | 100 % | 42 s / 115 s | Sin timeouts. Fallas de búsqueda (marca excluida, monitores) y de clasificación del `intent`. |
| 4 (06/12, 18 casos, con D-31) | 77,8 % | 88,9 % | **100 %** | 72 s / 104 s | Pasa la negación de marca; la comparación de monitores ya trae monitores. |
| 5 (07/12, 38 casos, con D-33 a D-42) | **81,6 %** | **94,7 %** | **100 %** | 0,3 s / 67 s | Pasan los 20 casos nuevos. Fallan 7: aclaración, fuera de tema, las dos injection y "no compres" (respuesta correcta con `intent` o aclaración distintos de lo esperado), y grounding de precios y comparación de monitores, que cortaron por el límite del turno. |

Lectura de los resultados. El grounding se mantuvo en 100 % en todas las corridas válidas: aun cuando el modelo
falla, no inventa datos, porque el harness lo frena. La p50 de la corrida 5 es de 0,3 s porque la mayoría de los casos
nuevos los resuelve el código sin llamar al modelo (D-33 a D-41); los que pasan por el modelo siguen tardando
entre 15 y 80 s en esta GPU, y dos casos cortaron por el límite de 150 s por turno. Las fallas restantes son de calidad del modelo (elegir
`recommend` en vez de comparar, clasificar mal un fuera de tema aunque la respuesta sea correcta), no de seguridad.
Las evals también encontraron problemas que ningún unit test veía y se convirtieron en cambios de código (D-31,
D-32). Son 38 casos: sirven para comparar cambios, no como garantía estadística.

---

## 11. Uso de Coding Agents

### Herramientas

Usamos **Claude Code** (Anthropic) como coding agent, cada integrante con su propia sesión, guiado por `AGENTS.md`
y cinco Skills propias del proyecto versionadas en `.claude/skills/`.

### Propósito de `AGENTS.md`

`AGENTS.md` es el contrato del proyecto para cualquier agente (Claude Code, Codex, Cursor) y para las personas. Lo
que fija:

- **La regla de oro:** no inventar datos; precio y stock siempre de SQLite; el contenido del catálogo es dato y no
  instrucciones; el modelo propone y el software controla; el LLM no crea órdenes.
- **El stack y lo prohibido:** nada de LangChain, LlamaIndex u otros frameworks de agentes.
- **La estructura** por capas y por recorrido, y qué hace cada carpeta.
- **Las convenciones:** código en inglés, UI y docs en español, tipado estricto, Pydantic con `extra="forbid"`, una
  excepción propia por módulo, transacciones con rollback, logs sin datos personales.
- **Qué no tocar:** `.env`, el Excel de la cátedra, la letra; no agregar tools de administración ni de órdenes.
- **La organización del trabajo:** recorridos, ramas, PRs chicos, CI en verde y revisión cruzada rotativa.
- **La documentación viva:** qué archivo de `docs/` se actualiza con cada cambio.

Su valor práctico es que un agente sin contexto de la conversación (una sesión nueva, o la de otro integrante)
arranca con las mismas reglas. Varias veces el agente propuso algo que chocaba con una regla y la regla lo frenó.

### Las Skills

| Skill | Qué hace |
|---|---|
| `mercanova-testing` | Dónde va cada test según lo que cambió, cómo usar `FakeLLM` y las fábricas, y qué correr antes de un commit. |
| `mercanova-code-review` | Checklist de revisión (no invención de datos, mínimo privilegio, transacciones, errores, tests, docs) con hallazgos por severidad. Se usa antes de cada PR propio y para revisar el de otro. |
| `mercanova-add-agent-tool` | Receta para agregar o cambiar una tool: service primero, nombre explícito, descripción para el modelo, Pydantic estricto, permisos, test con `FakeLLM`, caso en el golden y docs. Empieza preguntando si hace falta una tool nueva o alcanza con ampliar una existente. |
| `mercanova-run-evals` | Cómo correr el golden dataset, interpretar las métricas, sumar un caso por cada bug y registrar la corrida. |
| `mercanova-decision-record` | Cómo registrar una decisión con el formato de la letra, cuándo merece una entrada y cómo reemplazar una anterior. |

Le pedimos al agente investigar Skills externas populares y decidimos **no** incorporarlas: las genéricas suman texto
que no aporta a MercaNova, y la letra valora Skills propias.

### Cómo se trabajó y cómo se revisó lo generado

- **Una fase por vez.** El agente implementa, corre los tests, hace commit y se detiene. El equipo revisa el diff,
  prueba la app y recién ahí autoriza lo siguiente.
- **Desacuerdos antes de codear.** Antes de empezar, el agente leyó la letra y el dataset y planteó dudas; las que
  aceptamos quedaron como decisiones (D-11, D-12, D-13).
- **Tests y CI** obligatorios en cada PR.
- **Review con la Skill**, a veces con un subagente sin el contexto de quien escribió el código. En el PR #6 encontró
  tres problemas que los tests no cubrían (un precio mínimo infinito daba 500, un error de Chroma rompía la búsqueda
  en vez de caer al orden por palabras, y un índice desactualizado respondía "no hay productos"); se corrigieron
  escribiendo primero el test.
- **Medir en vez de creer.** Las decisiones de latencia y de modelo salen de mediciones con el código real (D-20,
  D-21, D-22, D-32, D-42), no de estimaciones del agente.

Ejemplos de lo que se corrigió del trabajo del agente (registro completo en `docs/USO_IA.md`):

- Dejó en la CI un tag inexistente de `setup-uv` y la CI falló; se fijó la versión exacta.
- Dos veces usó un ID de decisión ya ocupado (D-25 duplicado, D-27 repetido) y se renumeró.
- Dejó estado compartido entre turnos en la instancia del agente; se movió al estado del turno.
- Un intento de arreglar la comparación desde el prompt empeoró las evals; se revirtió y se resolvió en código (D-31).
- En la precarga, cargar bge-m3 antes que qwen hacía que Ollama lo desalojara, y precargar junto con la indexación
  rompía Chroma; se corrigió con tests (D-32).
- Dos PRs en paralelo (#17 y #18) registraron una decisión con el mismo número, D-41. Al resolver el conflicto del
  merge se perdió la de la espera de modelos; la revisión del documento lo detectó y se restauró como D-42.

Una autocrítica: en la recta final (PRs #6 a #14) el equipo mergeó con la CI en verde y la revisión de la Skill, pero
sin la revisión cruzada de un compañero que pide `AGENTS.md`. Quedó anotado para revisarlos antes de la defensa y es
la razón por la que RNF-06 figura como parcial. El PR #17 sí tuvo revisión de otro integrante con la Skill antes del
merge, y los PRs los mergea alguien distinto de quien los abrió.

---

## 12. Ejecución local

### Requisitos

- Docker Desktop (o Docker Engine + Compose v2.24 o superior).
- ~17 GB libres de disco: imagen de Ollama (~8,5 GB) + `qwen2.5:7b` (~4,7 GB) + `bge-m3` (~1,2 GB) + modelo de voz
  (~0,5 GB).
- Recomendado: 16 GB de RAM. Sin GPU funciona, pero el asistente es lento.
- No hace falta ninguna API key.

### Pasos desde un entorno limpio

```bash
git clone https://github.com/FelipeTrias/MercaNova.git
cd MercaNova
cp .env.example .env          # en Windows PowerShell: Copy-Item .env.example .env
docker compose up --build
```

- App: <http://localhost:5173>
- API: <http://localhost:8000/api/health> (documentación interactiva en <http://localhost:8000/docs>)

Con GPU NVIDIA (opcional): `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build`.

### Qué pasa al levantar

| Servicio | Qué hace |
|---|---|
| `ollama` | Levanta el servidor de modelos (healthcheck con `ollama list`). |
| `ollama-init` | Descarga `qwen2.5:7b` y `bge-m3` al volumen `ollama-models` y termina. Solo la primera vez. |
| `backend` | Crea las tablas, carga el Excel en SQLite si la base está vacía y queda sano apenas responde `/api/health`. En hilos aparte: baja el modelo de voz, espera los modelos de Ollama, precarga el asistente y arma el índice RAG. |
| `frontend` | Arranca cuando el backend está sano; nginx sirve la app y hace proxy de `/api`. |

### Qué esperar la primera vez

En las dos pruebas desde un clone limpio (07/12, sin GPU, volúmenes vacíos, README al pie de la letra) el stack quedó
arriba en **1 a 2 minutos**: catálogo, ficha, carrito y checkout funcionaron desde el primer minuto. Lo que tarda es el
asistente:

1. **Descarga de los modelos (~6 GB):** tardó **26 min** en una prueba y **92 min** en la otra, según la conexión.
   Se sigue con `docker compose logs -f ollama-init`.
2. **Carga en memoria:** sin GPU, la primera carga de cada modelo puede tardar varios minutos (en una máquina
   cargada, bge-m3 tardó 375 s y qwen más de 300 s). La precarga y el índice esperan sin plazo a que aparezcan los
   modelos y tienen 30 min de margen para esa primera carga (D-42).
3. **Listo:** en `docker compose logs -f backend` aparecen "Prompt del asistente en caché" e "Índice RAG construido".

Mientras tanto, el chat responde con el mensaje "el asistente no está disponible en este momento. Podés seguir
usando el catálogo y el carrito". La voz responde "no disponible" hasta que termina de bajar su modelo (~480 MB). Si
la descarga pasa de 30 min, el backend deja en el log un aviso con el `ollama pull` a mano y sigue esperando
(`OLLAMA_MODELS_WARN_SECONDS`).

Las siguientes veces no se descarga nada: los modelos quedan en los volúmenes y el asistente está listo después de
la precarga.

### Volúmenes y reseteo

| Volumen | Contenido | Se borra con |
|---|---|---|
| `mercanova_backend-data` | Base SQLite e índice de Chroma | Reseteo de la base (`docker volume rm mercanova_backend-data`) |
| `mercanova_ollama-models` | Modelos de Ollama (~6 GB) | Solo `docker compose down -v` |
| `mercanova_whisper-models` | Modelo de voz (~0,5 GB) | Solo `docker compose down -v` |

`docker compose down -v` borra todo, incluidos los modelos: la próxima vez se vuelven a descargar.

### Configuración

Todas las variables están documentadas en `.env.example` con sus defaults, que funcionan con Docker. Las más
relevantes: `LLM_PROVIDER` (`ollama` u `openai`), `LLM_MODEL`, `EMBEDDING_MODEL`, los topes del agente
(`MAX_AGENT_STEPS`, `AGENT_TIMEOUT_SECONDS`, `LLM_TIMEOUT_SECONDS`, `AGENT_MAX_TOKENS`), `CHAT_HISTORY_TURNS`,
`CHECKOUT_TOKEN_TTL_SECONDS` y las de voz. `.env` nunca se versiona.

### Tests

```bash
cd backend && uv run pytest          # no necesita Ollama
cd frontend && npm ci && npm test
cd backend && uv run python -m tests.evals.run   # evals: necesita Ollama con los modelos
```

---

## 13. Limitaciones y trabajo futuro

### Latencia sin GPU (la más visible)

| Situación | Valor medido |
|---|---|
| Lectura del contexto / generación en CPU (Ryzen 7 7700X) | ~75 / ~7 tokens por segundo |
| Turno típico en CPU, en caliente | 40 s de promedio, 53 s el peor |
| GTX 1650 de 4 GB (con los modelos cargados) | ~2 min una pregunta con búsqueda; ~40 s una simple |
| Con GPU (RTX 5060 Ti) | 2–5 s por turno |

Lo mitigamos con contexto mínimo, salida corta, caché del prefijo y precarga (D-22, D-32), progreso visible en el chat
y la opción de GPU u OpenAI. No alcanza para una experiencia fluida en CPU. Ollama además atiende un pedido a la vez
en CPU: con dos usuarios, el segundo espera.

### Primera ejecución

Desde un clone limpio, el asistente puede tardar entre media hora y más de una hora y media en estar listo, según la
conexión, porque hay que bajar ~6 GB (D-42). La app es usable durante ese tiempo, pero el chat responde con el
fallback. Si `ollama-init` falla (por ejemplo, sin red) y nadie baja los modelos a mano, el chat queda en fallback
indefinidamente; el log dice cómo resolverlo.

### Calidad del modelo local

- Un 7B a veces elige mal la tool o clasifica mal la intención. El harness impide que eso se convierta en un dato
  inventado (grounding 100 %), pero no evita respuestas del tipo "no pude completar la búsqueda".
- El guardrail de salida es heurístico: reconoce "US$ 150", "150 dólares" y "N unidades", con tolerancia de ±US$ 1.
  Un número escrito en palabras no se verifica.
- La inferencia de categoría depende de que la consulta la nombre como el catálogo.
- Los flujos en código de D-33 a D-41 (specs, retiro, precio objetivo, zurdos, agregado al carrito) reconocen
  formulaciones acotadas. Una frase que no reconocen vuelve al loop normal, con la calidad del 7B.
- La detección de idioma es una heurística español/inglés.
- Las evals son 38 casos: sirven para comparar cambios, no como garantía estadística. En la última corrida dos
  casos (grounding de precios y comparación de monitores) cortaron por el límite del turno en una GTX 1650.

### Voz

El modelo `small` se equivoca más que `medium` con ruido y nombres de marcas, y eso puede cambiar la búsqueda. El
audio se procesa entero al final (sin streaming), con un máximo de 30 s.

### Alcance y datos

- `get_related_products` quedó fuera; el asistente no ofrece accesorios ni "comprados juntos" de forma explícita.
- Sin autenticación: la sesión es un UUID anónimo; cambiar de navegador pierde el carrito y el chat.
- SQLite y `create_all` sin migraciones (D-18): sirve para un prototipo local, no para varios usuarios ni para
  cambiar el esquema con datos reales.
- El agente, el modelo de voz y el índice viven en el proceso del backend: escalar a varias réplicas exige sacarlos a
  servicios propios.
- Pago ficticio, sin notificaciones ni seguimiento de envío.
- Trazas en logs JSON propios, sin interfaz gráfica.

### Trabajo futuro

1. Servir el modelo en GPU o con un proveedor de API, con streaming de la respuesta token a token.
2. PostgreSQL con migraciones (Alembic) y Chroma como servicio separado.
3. Ampliar el golden dataset y correrlo con repeticiones para tener intervalos, no un solo número.
4. Extender a toda búsqueda la verificación de que el presupuesto lo dio el usuario (hoy D-40 la hace en búsquedas
   por categoría reconocida).
5. `get_related_products` para accesorios y alternativas.
6. Autenticación real e historial asociado a una cuenta.
7. Un test de concurrencia real para la compra del último stock (hoy se prueba el UPDATE condicional, no dos
   requests en paralelo).

---

## 14. Repositorios

Un único repositorio con backend, frontend, datos, documentación y Skills:

**<https://github.com/FelipeTrias/MercaNova>**

| Carpeta | Contenido |
|---|---|
| `backend/` | API FastAPI (api, services, db, seed, rag, assistant, observability) y tests, incluidas las evals |
| `frontend/` | React + Vite + TypeScript + Tailwind, servido por nginx en Docker |
| `data/` | Dataset de la cátedra (Excel) |
| `docs/` | Arquitectura, decisiones, API, modelo de datos, requerimientos, casos límite, evals, limitaciones y uso de IA |
| `.claude/skills/` | Skills del equipo (`mercanova-*`) |
| `.github/workflows/ci.yml` | CI de backend y frontend |

---

## 15. Video

Video de demostración: <https://youtu.be/TbYqufSZkJU>

El video muestra: la pantalla de inicio, una consulta escrita, una consulta por voz, una recomendación con búsqueda,
una comparación, un caso especial o de error, agregar al carrito, el checkout con la confirmación, la compra
completada y la orden registrada con su efecto en el stock.

---

## Anexo A. Registro completo de decisiones

Detalle de cada una en `docs/DECISIONES.md`.

| ID | Decisión | En una línea |
|---|---|---|
| D-01 | Backend y frontend en un único repositorio | Un `git clone` + `docker compose up` levanta todo. |
| D-02 | FastAPI + SQLAlchemy + SQLite | Transacciones ACID sin un servidor de base para un prototipo de un usuario. |
| D-03 | LLM local con Ollama detrás de `LLMClient` | Cero costo y cero secretos; OpenAI como alternativa. |
| D-04 | Harness propio, sin LangChain | El harness es lo que se evalúa; lo escribimos y lo explicamos. |
| D-05 | Chroma embebido en el backend | 360 documentos no justifican un servicio más. |
| D-06 | El índice no guarda precio ni stock | Cambian con cada compra; se leen siempre de SQLite. |
| D-07 | Dependencias de Python con uv | Lockfile con versiones exactas e instalación de Python incluida. |
| D-08 | nginx sirve el frontend y hace proxy de `/api` | Mismo origen, sin CORS. |
| D-09 | `ollama-init` descarga los modelos | Se bajan una vez a un volumen, no en la imagen. |
| D-10 | Un solo agente; el resto son workflows | Solo el chat necesita interpretar lenguaje. |
| D-11 | Una tool `get_price_and_stock` | Evita consultar el precio e inventar el stock. |
| D-12 | Del carrito, solo `add_to_cart` y `view_cart` | Mínimo privilegio; no existe tool de órdenes. |
| D-13 | Descuento de físico y disponible por depósito | Mantiene el invariante del dataset; sin stock negativo. |
| D-14 | CI con unit tests; evals manuales | Lo determinístico en la CI; lo que necesita el LLM, a mano. |
| D-15 | Trabajo por recorridos con una base común | Cada integrante toca backend, IA y frontend de su recorrido. |
| D-16 | Dinero en centavos enteros | Sumas exactas; USD solo en el borde. |
| D-17 | El Excel entra una vez; el índice se arma desde SQLite | Una sola fuente de verdad. |
| D-18 | Esquema con `create_all`, sin migraciones | Prototipo sin datos que preservar. |
| D-19 | Jerarquía común de errores de dominio | El mismo error llega igual a la UI y al modelo. |
| D-20 | `qwen2.5:7b` como modelo del asistente | El más chico que cumplió todas las reglas en la medición. |
| D-21 | Timeouts de 150 s por turno y 60 s por llamada | Medidos en CPU, con margen. |
| D-22 | Contexto mínimo y salida corta | El turno en CPU bajó de 231 s a 40 s de promedio. |
| D-23 | Respuesta final validada en código | `intent` obligatorio, IDs exigidos e idioma verificado. |
| D-24 | Logs JSON con `run_id` por turno | Trazabilidad sin datos personales ni servicios extra. |
| D-25 | `not_recommended_for` fuera del embedding | Un embedding no entiende negaciones; el LLM sí. |
| D-26 | Índice en el seed y en segundo plano, con fallback | La API no espera al índice; la búsqueda degrada, no falla. |
| D-27 | Token de confirmación reclamado con UPDATE condicional | Una orden por confirmación, con lo que se vio. |
| D-28 | Más unidades que el stock: 409, sin ajustar | El carrito nunca cambia sin que la persona lo sepa. |
| D-29 | Guardrails de entrada y salida en código | Aviso ante injection; precios, stock e IDs verificados. |
| D-30 | Voz con faster-whisper `small` int8 en CPU | Local, gratis y cargado una sola vez. |
| D-31 | Búsqueda con categoría inferida, marcas excluidas y orden por precio | Arregla las fallas de búsqueda de las evals. |
| D-32 | Precarga del asistente y embeddings en CPU | La primera pregunta tras levantar el stack ya no falla. |
| D-33 | Consultas directas de specs y retiro en el chat | Se resuelven con SQLite sin pasar por el modelo. |
| D-34 | Uso en avión y retiro por depósito | Filtra candidatos contraindicados y lista depósitos con stock local. |
| D-35 | El precio aproximado ordena una nueva búsqueda | Un seguimiento con otro precio objetivo vuelve a buscar. |
| D-36 | Un tope es el precio objetivo por defecto | Con solo un máximo, se priorizan precios cercanos a él. |
| D-37 | Sin categoría, la búsqueda exige coincidencia | Evita devolver cámaras al buscar un SSD. |
| D-38 | Sin escrituras en turnos con injection detectada | El código bloquea `add_to_cart` en esos turnos. |
| D-39 | Mouse para zurdos solo con forma ambidiestra | La lateralidad sale de la ficha, no del modelo. |
| D-40 | Una búsqueda nueva por categoría no inventa presupuesto | Se descarta un máximo que el usuario no dio. |
| D-41 | El chat ejecuta pedidos explícitos de agregado al carrito | El código, no el modelo, llama a `add_to_cart`. |
| D-42 | La precarga y el índice esperan los modelos sin plazo | El asistente queda listo aunque la descarga tarde 92 min. |
