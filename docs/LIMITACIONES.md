# Limitaciones conocidas y trabajo futuro

Insumo para la sección "Limitaciones y trabajo futuro" del PDF (letra, sección 11.1). Cada recorrido agrega acá lo
que sepa de su parte. Última actualización: **Asistir PR B (cierre)** — 2026-11-26.

## Asistente

### Latencia en CPU (la limitación más visible)

Sin GPU, el asistente con `qwen2.5:7b` es lento. Mediciones en un AMD Ryzen 7 7700X (Docker con 8 CPU), ver D-21 y D-22:

| Situación | Valor medido |
|---|---|
| Lectura del contexto (prompt) | ~75 tokens/s |
| Generación de la respuesta | ~7 tokens/s |
| Turno típico (3 llamadas: tools, "LISTO", respuesta final) | **promedio 40 s, peor 53 s** (6 turnos) |
| Primer turno después de 30 min sin uso (el modelo se vuelve a cargar) | +~25 s |
| Tope del turno (`AGENT_TIMEOUT_SECONDS`) | 150 s; si se alcanza, mensaje honesto y botón de reintentar |
| Con GPU NVIDIA (RTX 5060 Ti) | 2–5 s por turno |

Qué hicimos para mitigarlo (D-22): resultados de tools compactados según los campos que declara cada tool, historial de
3 turnos + resumen de productos, fase de tools que cierra con "LISTO" en lugar de prosa, respuesta breve con tope de 400
tokens, y **caché del prefijo** (el system prompt no cambia dentro del turno y las instrucciones de la respuesta final van
al final, así Ollama no relee el contexto: 9.5 s → 2.5 s). Con eso el turno bajó de 231 s de promedio (525 s el peor) a 40 s.
Además: modelo en memoria 30 min (`OLLAMA_KEEP_ALIVE`), progreso visible y aviso de demora en el chat (PR D), y la opción
de GPU (`docker-compose.gpu.yml`) u OpenAI (`LLM_PROVIDER=openai`). **Para el video de la entrega usamos GPU.**

Docker no limita núcleos (el 7700X tiene SMT apagado y WSL ve los 8) y `num_thread=8` es el óptimo; con más hilos que
núcleos el rendimiento colapsa.

### Un pedido por vez en Ollama

En CPU, Ollama atiende un pedido a la vez: si dos usuarios preguntan al mismo tiempo, el segundo espera al primero. Y si
el backend corta una llamada por timeout, Ollama sigue procesándola hasta terminar, así que la siguiente queda en cola
(por eso el timeout por llamada no puede ser demasiado bajo, D-21). Para varios usuarios haría falta GPU, más réplicas o
un proveedor de API.

Qué haría falta en producción: servir el modelo en GPU (o un proveedor de API), streaming de la respuesta token a token
y caché de respuestas frecuentes.

### Calidad del modelo local

- Un modelo de 7B a veces elige mal la tool, inventa una categoría o responde en inglés (D-20). El harness lo contiene
  (validación de argumentos, errores devueltos al modelo, corrección de la respuesta final), pero no lo elimina: una
  consulta puede terminar en una respuesta de "no pude completar la búsqueda".
- La detección de idioma es una heurística de español/inglés; otros idiomas no se verifican (D-23).
- Las evals son chicas (10 a 15 casos, PR F): sirven para comparar cambios, no como garantía estadística.

### Alcance

- Un solo agente, sin multi-agente ni MCP (fuera de alcance según la letra).
- Sin autenticación: la sesión es un UUID anónimo en el navegador; cambiar de navegador pierde el carrito y el chat.
- Las trazas son logs JSON propios (D-24), sin interfaz gráfica de trazas.
