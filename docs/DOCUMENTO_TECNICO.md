# Documento técnico — esqueleto del PDF (letra, sección 11.1)

> Borrador de trabajo para armar el PDF de la entrega (08/12, 21:00). Cada sección dice **de dónde sale** el
> contenido (los `docs/` ya escritos) y **qué falta** (`[ ]`). La letra pide que no sea un README exportado: hay que
> explicar la solución, justificar decisiones y mostrar evidencia. Los diagramas y capturas tienen que ser de lo
> realmente implementado. El PDF es el documento principal y lleva los links al repositorio y al video.

## 1. Portada

- Proyecto: **MercaNova — AI Shopping Assistant**. Materia: Sistemas de Soporte de Decisión (Lic. en Sistemas, ORT).
  Grupo N8A/N8B. Fecha: 08/12/2026.
- [ ] Integrantes (nombre y número de estudiante).

## 2. Resumen ejecutivo

Qué problema resuelve (buscar y comparar sin saber de antemano qué producto se necesita) y la propuesta: e-commerce
con catálogo, carrito y compra ficticia, más un asistente que busca, compara y agrega al carrito por texto o voz, con
precio y stock siempre desde la base y la compra siempre confirmada por la persona.

- Fuente: `README.md`, `docs/ARQUITECTURA.md` (Vista general).
- [x] Síntesis (para adaptar al PDF): se implementaron los tres recorridos (Descubrir, Asistir, Comprar). El asistente
  busca con RAG híbrido, compara, consulta precio y stock y agrega al carrito, por texto o por voz; nunca compra.
  Grounding del 100 % en las evals (77,8 % de task success con `qwen2.5:7b` local). Alcance parcial:
  `get_related_products` quedó fuera (D-29); 2 de los 26 casos límite están cubiertos en parte (CL-05 y CL-11); la latencia en
  hardware modesto (~40 s una pregunta simple, ~2 min una con búsqueda en una GTX 1650) es la limitación más visible
  (`docs/LIMITACIONES.md`).

## 3. Requerimientos implementados

- Fuente: `docs/REQUERIMIENTOS.md` (matriz RF/RNF → dónde → test → estado). Pegar la tabla resumida.
- [x] Después de las evals: RF-02 y RF-05 quedaron **Hecho**; siguen **Parcial** RF-17 (10 casos límite parciales) y
  RNF-06 (falta la revisión cruzada de los PRs). RNF-01, RNF-02 y RNF-07 dependen de la prueba desde un clone limpio.

## 4. Arquitectura general

- Fuente: `docs/ARQUITECTURA.md` (Vista general; Componentes y responsabilidades). Decisiones D-01, D-02, D-05, D-08.
- Componentes: frontend React (nginx con proxy de `/api`), backend FastAPI (api → services → db), SQLite, Chroma
  embebido, Ollama (`qwen2.5:7b` y `bge-m3`), faster-whisper en el backend. Todo con Docker Compose.
- [ ] Diagrama de arquitectura real (exportar el de `ARQUITECTURA.md` a imagen).

## 5. Arquitectura de IA

- Fuente: `docs/ARQUITECTURA.md` (Dónde va la IA y dónde no; Contratos del asistente; Harness del agente; Tools; RAG).
- Responsabilidades del modelo: entender el pedido, elegir tools y redactar la respuesta. **No** decide precio, stock
  ni compra (D-10, D-11, D-12).
- Acceso a información: tools con mínimo privilegio y RAG híbrido (filtros SQL + similitud; el índice no guarda precio
  ni stock, D-06, D-17, D-25, D-26).
- Estado: historial por sesión, últimos 3 turnos y resumen de productos mostrados (D-22).
- Control: stop conditions y timeouts (D-21), salida estructurada validada (D-23), guardrails de entrada y salida con
  un reintento y fallback (D-29), logs JSON con `run_id` (D-24).
- Voz: faster-whisper `small` en CPU int8 (D-30).

## 6. Diagramas de secuencia

- Fuente: `docs/ARQUITECTURA.md` → Secuencias: "Consulta al asistente con tools" y "Compra (recorrido Comprar, sin LLM)".
- [x] Secuencia del asistente actualizada: `/api/chat/stream` (SSE), guardrails y voz.
- [ ] Exportar los dos diagramas a imagen.

## 7. Decisiones de diseño

- Fuente: `docs/DECISIONES.md`. Cada entrada ya tiene Problema / Alternativas / Decisión / Justificación / Trade-offs.
- Selección sugerida (impacto real, cubre las áreas de la sección 12 de la letra):
  - Arquitectura: D-01, D-15.
  - Persistencia y datos: D-02, D-16, D-17.
  - LLM: D-03, D-04, D-20.
  - Búsqueda: D-05, D-06, D-26.
  - Control del agente: D-10, D-21, D-22, D-23, D-29, D-31 (búsqueda y comparación corregidas con las evals),
    D-32 (precarga y arranque en frío).
  - Compra: D-12, D-13, D-27.
  - Testing: D-14.
  - Docker: D-09.
  - Voz: D-30.
- [ ] Decidir si va completo o resumido (el resto en un anexo).

## 8. Modelo de datos

- Fuente: `docs/MODELO_DATOS.md` (diagrama ER; tablas del catálogo y las que agrega la app; datos simulados; datos
  personales).
- [ ] Exportar el diagrama ER a imagen.

## 9. Frontend

- Pantallas: catálogo con filtros, ficha, carrito, checkout con el modal "Confirmar compra", órdenes y detalle, y
  panel del asistente siempre visible (tarjetas, tabla comparativa, progreso en vivo y micrófono).
- [ ] Capturas de: catálogo, ficha, chat con recomendación, comparación, voz (grabando y transcripto), carrito, modal
  de confirmación, orden confirmada y un error (sin stock o permiso de micrófono denegado).

## 10. Manejo de errores y casos límite

- Fuente: `docs/CASOS_LIMITE.md` (26 casos con comportamiento esperado, dónde y test) y la tabla de códigos de
  error de `docs/API.md`. Decisiones D-19 y D-28.
- [ ] Elegir 6–8 casos para el cuerpo del PDF (sin stock, token vencido, compra simultánea, prompt injection, precio
  inventado → reintento y fallback, Ollama caído, audio sin voz).

## 11. Testing

- Estrategia: unit e integración con pytest (`FakeLLM`, sin Ollama), Vitest para el frontend, CI en cada PR (D-14).
  Evals contra el LLM real con el golden dataset (`backend/tests/evals/golden.yaml` + `run.py`).
- Evidencia: 387 tests backend y 55 frontend en la CI (PR #14). Evals: tabla de corridas en
  `docs/EVALS_Y_OBSERVABILIDAD.md` (última completa: 77,8 % task success, 88,9 % tool accuracy, 100 % grounding).
- [ ] Captura de la CI en verde.

## 12. Uso de Coding Agents

- Fuente: `docs/USO_IA.md`, `AGENTS.md` y `.claude/skills/mercanova-*` (5 Skills).
- Explicar: herramientas usadas, para qué sirve `AGENTS.md`, qué hace cada Skill (code review, decision record,
  testing, evals, agregar tool) y cómo se revisó lo generado (tests, CI, review con checklist).
- [x] "Registro por fase" de `USO_IA.md` completo hasta el PR #14.
- [ ] Completar la fila "Base común" de `USO_IA.md` (qué revisó o cambió el equipo del contrato).

## 13. Ejecución local

- Fuente: `README.md` → "Levantar todo (desde cero)", volúmenes, GPU opcional y variables (`.env.example`).
- [ ] Verificarlo desde un clone limpio antes de entregar. Primera prueba (2026-12-07, sin GPU, volúmenes vacíos):
  stack arriba en 74 s, catálogo y frontend bien; la descarga de modelos tardó ~26 min y la precarga y el índice RAG
  se rindieron antes de que terminara, así que la primera pregunta cayó en fallback. Falta el arreglo y repetirla.

## 14. Limitaciones y trabajo futuro

- Fuente: `docs/LIMITACIONES.md` (latencia en CPU, un pedido por vez en Ollama, calidad del modelo local, alcance).
- [x] Ya están en `LIMITACIONES.md`: voz (D-30), sin autenticación real, SQLite y `create_all` sin migraciones
  (D-18). CL-17 quedó resuelto (D-29, ajuste del 2026-12-06).

## 15. Repositorios y video

- Repositorio: <https://github.com/FelipeTrias/MercaNova> ([ ] confirmar que los docentes tienen acceso).
- [x] Video: <https://youtu.be/TbYqufSZkJU>. Tiene que mostrar: inicio, consulta escrita, consulta por voz, búsqueda o
  recomendación, comparación o consulta específica, un caso especial o error, agregar al carrito, checkout y
  confirmación, compra completada, y la orden registrada con su efecto en el stock.
