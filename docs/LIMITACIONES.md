# Limitaciones conocidas y trabajo futuro

Insumo para la sección "Limitaciones y trabajo futuro" del PDF (letra, sección 11.1). Cada recorrido agrega acá lo
que sepa de su parte. Última actualización: **Asistir PR B** — 2026-11-26.

## Asistente

### Latencia en CPU (la limitación más visible)

Sin GPU, el asistente con `qwen2.5:7b` es lento. Mediciones en un AMD Ryzen 7 7700X (Docker con 8 CPU), ver D-21 y D-22:

| Situación | Tiempo |
|---|---|
| Generación de texto | ~3 tokens por segundo |
| Turno típico (buscar + responder) | ver D-22 (medición antes/después del contexto mínimo) |
| Primer turno después de 30 min sin uso (el modelo se vuelve a cargar) | +~25 s |
| Con GPU NVIDIA (RTX 5060 Ti) | 2–5 s por turno |

Qué hicimos para mitigarlo: contexto mínimo (resultados de tools compactados, historial corto, D-22), tope de tokens de
salida y fase de tools sin prosa ("LISTO"), modelo en memoria 30 min (`OLLAMA_KEEP_ALIVE`), progreso visible y aviso
de demora en el chat (PR D), y la opción de GPU (`docker-compose.gpu.yml`) u OpenAI (`LLM_PROVIDER=openai`).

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
