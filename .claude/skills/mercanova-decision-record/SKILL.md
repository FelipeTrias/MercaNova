---
name: mercanova-decision-record
description: Cómo registrar una decisión técnica de MercaNova en docs/DECISIONES.md con el formato de la letra (Problema / Alternativas / Decisión / Justificación / Trade-offs) y fecha, o reemplazar una decisión anterior. Usala cada vez que se elija entre alternativas (stack, librería, modelo, tool, esquema de datos, regla de negocio) o se cambie una decisión ya registrada.
---

# Registrar una decisión

La sección 12 de la letra pide justificar las decisiones con impacto real. `docs/DECISIONES.md` es la fuente para
el PDF y para la defensa: si no está ahí, no lo vamos a poder justificar.

## ¿Merece una entrada?

Sí, si hubo al menos dos alternativas razonables y la elección afecta arquitectura, datos, comportamiento del
asistente, seguridad, testing o Docker. No, si es un detalle de implementación sin alternativa real (nombre de
una variable, formato de un import).

## Pasos

1. **Buscá si ya existe:** `grep -n "^## D-" docs/DECISIONES.md` y leé las relacionadas. Si la decisión ya está,
   actualizala en vez de duplicarla.
2. **Tomá el siguiente ID** (`D-NN`, correlativo, nunca se reutiliza).
3. **Agregá la entrada al final** con esta plantilla:

   ```markdown
   ## D-NN · Título corto en forma de decisión

   - **Fecha:** AAAA-MM-DD · **Estado:** Vigente · **Relacionado:** RF-xx, `ruta/al/archivo.py`
   - **Problema:** qué necesidad había que resolver.
   - **Alternativas:** (a) …; (b) …; (c) ….
   - **Decisión:** cuál se eligió.
   - **Justificación:** por qué, con referencia a la letra, a lo visto en clase o a una medición.
   - **Trade-offs:** qué se pierde, riesgos y cuándo habría que revisarla.
   ```

4. **Si reemplaza una decisión anterior:** no la borres. En la vieja cambiá el estado a
   `Reemplazada por D-NN (AAAA-MM-DD)`, y en la nueva agregá `Reemplaza a D-XX` en "Relacionado" y explicá en
   "Problema" qué cambió para revisarla.
5. **Propagá el cambio** a los docs afectados:
   - `docs/ARQUITECTURA.md` si cambia un componente, una tool o un flujo.
   - `docs/MODELO_DATOS.md` si cambia una tabla o un dato simulado.
   - `docs/REQUERIMIENTOS.md` si cambia cómo se cumple un RF o RNF.
   - `AGENTS.md` o una Skill si cambia una regla para el coding agent.
6. **Commit** con prefijo `docs:` (o en el mismo commit del cambio de código que la motiva).

## Terminado cuando

- [ ] La entrada tiene las cinco partes de la letra, fecha y estado.
- [ ] Las alternativas son reales (al menos dos) y los trade-offs mencionan algo que se pierde.
- [ ] Si reemplaza otra, ambas quedaron enlazadas.
- [ ] Los docs afectados están actualizados.
