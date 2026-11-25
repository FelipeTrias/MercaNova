# Uso de IA en el desarrollo

La letra pide citar las herramientas de IA utilizadas y el contexto de uso. Este registro se completa en cada fase.

## Herramientas

- **Claude Code** (Anthropic) como coding agent, guiado por `AGENTS.md` y las Skills de `.claude/skills/`.

## Cómo lo usamos

- Le pasamos un prompt con la letra resumida, el stack decidido, los apuntes de clase y un plan en fases (0 a 6).
- Trabaja **una fase por vez**: implementa, corre los tests, hace commit y se detiene. El equipo revisa el diff,
  prueba la app y recién ahí autoriza la fase siguiente.
- Antes de empezar, el agente leyó la letra completa, inspeccionó el dataset y planteó dudas y desacuerdos
  (por ejemplo, reducir la cantidad de tools para un modelo de 7B y mantener el invariante de stock). Las
  aceptadas quedan en `docs/DECISIONES.md`.

## Revisión y validación

- Revisión del diff de cada fase con la Skill `code-review`.
- Tests automáticos (`uv run pytest`, `npm test`) obligatorios en cada fase (Skill `testing`).
- Prueba manual levantando la app con `docker compose up`.

## Registro por fase

| Fase | Qué generó el agente | Qué revisó / cambió el equipo |
|---|---|---|
| 0 — Esqueleto | Estructura de carpetas, AGENTS.md, CLAUDE.md, Skills, Docker Compose, `/api/health`, frontend base, docs iniciales. | _(completar)_ |
