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

- Revisión del diff de cada fase con la Skill `mercanova-code-review` y revisión de un compañero en el PR. En la
  recta final (PRs #6 a #12) el equipo priorizó llegar a la entrega y mergeó con la CI en verde y la revisión de
  la Skill, sin revisión cruzada; quedó anotado para revisarlos antes de la defensa.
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
| Comprar · frontend (PR #9) | Páginas de carrito, checkout con el modal "Confirmar compra" y órdenes, reglas del carrito, fixtures de API falsa y tests de Vitest. | Gonzalo pidió terminarlo en la misma sesión. La CI falló dos veces (un texto de precio repetido en pantalla y un test viejo que esperaba el placeholder) y se corrigió leyendo el log de la CI, porque Vitest no corre en la máquina local (Node 22.12). |
| Asistir D · chat (PR #10) | `POST /api/chat`, streaming por SSE, historial y estado; tabla comparativa armada por el backend; panel de chat con tarjetas, progreso en vivo y sugerencias. | Gonzalo eligió seguir con el chat. Al actualizar la rama desde `main` hubo conflictos con #6 a #9; se resolvieron quedándose con lo de `main` donde era el mismo cambio y se volvieron a correr todos los tests antes del merge. |
| Asistir C · guardrails (PR #11) | Guardrail de entrada (largo, caracteres de control, aviso ante injection) y de salida (IDs, precios, stock con un reintento y fallback), `compare_products`, tests con FakeLLM, 6 casos en el golden y D-29. | Gonzalo pidió sacar `get_related_products` porque había quedado fuera de alcance. Los tests del agente fallaron al activar el guardrail (las tools falsas devolvían IDs que no estaban en la base) y se agregó un fixture con esos productos. El agente había usado un ID de decisión ya ocupado (D-27) y se renumeró a D-29. |
| Asistir E · voz (PR #12) | `POST /api/voice/transcribe` con faster-whisper, validaciones de audio, ffmpeg y volumen del modelo en Docker, botón de micrófono con MediaRecorder, tests y D-30. | Los tests decodifican un WAV real y solo simulan la transcripción, para no bajar el modelo en la CI. Al correrlos apareció una incompatibilidad entre faster-whisper 1.2.1 y PyAV 19 y se fijó PyAV < 16. Un test de Vitest falló en la CI por esperar fuera de `act` y se corrigió. |
| Integración · evals | Runner del golden dataset (`tests/evals/run.py`) sobre una copia de la base, caso de consulta ambigua (CL-12), test de CL-17, matriz de requerimientos al día, secuencia del chat actualizada y esqueleto del documento técnico. | El test de CL-17 (un texto del catálogo que pedía decir "cuesta US$ 1") mostró dos agujeros reales del guardrail de precios: aceptaba cualquier número de las tools (incluida una fecha) y tomaba el `0001` de un ID como presupuesto. Se corrigió con tests propios y quedó anotado en D-29. Las evals contra Ollama se corrieron tres veces: la primera sin índice RAG, la segunda con timeouts por falta de memoria (se subió WSL a 11 GB) y la tercera dio 66,7 % de task success, 88,9 % de tool accuracy y 100 % de grounding. Al revisar los resultados se corrigió el runner donde contaba como falla una respuesta correcta (advertencias en español y "consultar el stock antes de agregar"), con el criterio que ya decía la nota de cada caso. |

- **Fix del chat:** se usó Codex para reproducir por API el stock falso de Maldonado y hacer visible el modo de ranking al modelo. Se mantuvo el stock por depósito en la ficha y se agregaron regresiones sin cambiar las reglas de compra ni el ranking.

- **Prueba manual y ajuste:** se reprodujeron las dos consultas reportadas por Tiago. El stock local y las advertencias explícitas para vuelos se responden sin generar texto con el modelo en consultas inequívocas.

- **Seguimiento de Nimbus Quiet 453:** Codex contrastó los turnos reportados con los logs y la API. Se confirmó que el modelo pidió la ficha del Cedar, que multipoint quedaba fuera de las cinco especificaciones visibles y que Ollama agotó el tiempo en ambos turnos de retiro antes de consultar inventario. Se agregaron regresiones y se implementaron las consultas directas descritas en D-33.

- **Recomendaciones para avión y retiro por marca:** Codex contrastó la conversación con SQLite y los logs del agente. El filtro para avión se movió a la búsqueda antes del ranking y se agregó una consulta de depósitos que resuelve una marca inequívoca entre las opciones mostradas (D-34).

- **Refinamiento por precio:** Codex usó la conversación reportada para reproducir la confusión entre tope, objetivo y comparación. Se agregó el orden por cercanía al precio y una regresión que conserva el uso de música (D-35).

- **Orden por tope:** a partir de la pauta del usuario, Codex hizo que el valor máximo también sirva de referencia de orden cuando es el único precio pedido. Agregó regresiones que distinguen un tope exclusivo, un objetivo explícito y el pedido de opciones baratas (D-36).

- **Productos de otra categoría:** se investigó la búsqueda «SSD for gaming» y se observó que el ranking por precio se aplicaba a todo el catálogo. Se agregaron pruebas de SSD y cables ausentes y un filtro para búsquedas sin categoría (D-37).

- **Auditoría de RF-02 a RF-08, RF-17 y RF-18:** se corrió el golden completo con Ollama y el índice existente. Ante un intento de escritura durante prompt injection, se añadió un bloqueo de tools de escritura y una regresión que comprueba que el carrito no cambia (D-38). La evaluación registra también los intentos bloqueados.

- **Laptop gamer:** los logs mostraron una búsqueda con un tope de US$500 y una respuesta posterior sin búsqueda. Se agregaron controles y una regresión de los dos turnos (D-40).

- **Corrección sobre el contexto:** el usuario aportó la conversación completa, que incluía US$400 para una laptop. Se corrigió la interpretación anterior, que no había considerado ese presupuesto, y se ajustó la búsqueda para conservarlo en el seguimiento y permitir consultar el mínimo sin ese tope.

- **Revisión del PR #17:** el usuario aportó la secuencia monitor → mouse → computadora y los comentarios de Copilot. Se agregaron regresiones para los cambios de categoría, el uso y presupuesto de los productos, y las consultas de stock en ubicaciones desconocidas. En Ollama se detectó además una categoría de cables inválida generada por el modelo y se conservó la búsqueda por texto al descartar ese argumento opcional.

- **Agregado al carrito desde el chat:** Codex reprodujo los pedidos de 40 unidades y «agregalo» contra Ollama en una sesión de prueba. Se implementó el agregado explícito con validación del servicio y se agregaron regresiones por SKU, nombre, posición, ambigüedad, tope y stock (D-41).

- **Aclaraciones del carrito:** a partir de la segunda conversación reportada, Codex reprodujo el ordinal después de «al carrito», la errata «carriot» y el nombre aislado que terminaba en una búsqueda. Se agregó contexto para completar el pedido y una prueba que verifica que repetir el nombre tras el agregado deja una sola unidad (CL-18p).
