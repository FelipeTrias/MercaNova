# MercaNova — AI Shopping Assistant

[![CI](https://github.com/FelipeTrias/MercaNova/actions/workflows/ci.yml/badge.svg)](https://github.com/FelipeTrias/MercaNova/actions/workflows/ci.yml)

Obligatorio 2 de **Sistemas de Soporte de Decisión** (ORT). E-commerce end-to-end para la tienda ficticia
MercaNova: el usuario escribe o dice lo que necesita ("auriculares cómodos para videollamadas, máximo USD 200"),
un asistente de IA busca en el catálogo real, recomienda explicando por qué, pide aclaraciones y compara.
Después el usuario arma el carrito, hace un checkout ficticio, confirma explícitamente y se genera una orden
que descuenta el stock.

> Estado: los tres recorridos (Descubrir, Asistir y Comprar) están implementados e integrados. El documento técnico
> de la entrega está en `docs/entrega/documento_tecnico.md`.

## Requisitos

- Docker Desktop (o Docker Engine + Compose v2.24 o superior).
- ~17 GB libres de disco: imagen de Ollama (~8.5 GB, incluye librerías de GPU) + modelos `qwen2.5:7b`
  (~4.7 GB) y `bge-m3` (~1.2 GB) + modelo de voz `small` de faster-whisper (~0.5 GB).
- Recomendado: 16 GB de RAM. Sin GPU funciona, pero el asistente responde más lento.

## Levantar todo (desde cero)

```bash
git clone https://github.com/FelipeTrias/MercaNova.git
cd MercaNova
cp .env.example .env          # en Windows PowerShell: Copy-Item .env.example .env
docker compose up --build
```

- App: <http://localhost:5173>
- API: <http://localhost:8000/api/health> (docs interactivas en <http://localhost:8000/docs>)

La primera vez el servicio `ollama-init` descarga los modelos configurados (puede tardar varios minutos según
la conexión). Quedan guardados en el volumen `ollama-models` y no se vuelven a descargar. El modelo de voz
(faster-whisper `small`) lo baja el backend en segundo plano al arrancar y queda en el volumen `whisper-models`;
hasta que termina, el botón de micrófono responde "no disponible" y el chat por texto funciona normal (D-30).

> **La primera vez, el asistente tarda en estar listo.** En dos pruebas desde un clone limpio, la descarga de los
> modelos (~6 GB) tardó entre 26 y 92 min, según la conexión. El catálogo, el carrito y el checkout funcionan desde el primer minuto; el chat
> responde "no disponible" hasta que la descarga termina y el backend carga los modelos y arma el índice de
> búsqueda (D-42). Para seguirlo: `docker compose logs -f ollama-init` (descarga) y
> `docker compose logs -f backend` (aparece "Prompt del asistente en caché" y "Índice RAG construido").
> Sin GPU, cargar los modelos en memoria suma varios minutos más (en una máquina cargada, ~6 min solo bge-m3).

Al arrancar, el backend crea las tablas y carga el Excel en SQLite si la base está vacía. Para recargar el catálogo
desde cero: `cd backend && uv run python -m app.seed --reset` (borra también carritos y órdenes de prueba).

> **⚠ Velocidad del asistente en CPU.** Sin GPU, cada respuesta del asistente con `qwen2.5:7b` tarda **entre 30 y 55
> segundos** (medido en un Ryzen 7 7700X: promedio 40 s). El modelo queda cargado 24 h (`LLM_KEEP_ALIVE`, D-32), así que
> solo la primera pregunta después de levantar el stack paga la carga, y la precarga la adelanta. El tope por turno es de 150 s (`AGENT_TIMEOUT_SECONDS`, D-21). Todo lo demás
> de la app (catálogo, carrito, checkout) no usa el modelo y responde al instante. Detalle en `docs/LIMITACIONES.md`.
> Para que el asistente responda en 2–5 s: usá una GPU NVIDIA (abajo) o `LLM_PROVIDER=openai` con una API key.

**GPU NVIDIA (opcional):** con una GPU NVIDIA (en Windows, Docker Desktop con WSL2) el asistente es ~10 veces más rápido:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

### Volúmenes y reseteo

| Volumen | Contenido | Se borra con |
|---|---|---|
| `mercanova_backend-data` | Base SQLite (catálogo, carritos, órdenes, chat) e índice de Chroma | reseteo de la base (abajo) |
| `mercanova_ollama-models` | Modelos de Ollama (~6 GB) | solo `docker compose down -v` |
| `mercanova_whisper-models` | Modelo de voz de faster-whisper (~0.5 GB) | solo `docker compose down -v` |

**Resetear solo la base** (vuelve a cargar el Excel al arrancar; **no** vuelve a bajar los modelos):

```bash
docker compose stop backend
docker compose rm -f backend
docker volume rm mercanova_backend-data
docker compose up -d backend
```

Si solo querés recargar el catálogo sin borrar el índice: `docker compose exec backend python -m app.seed --reset`.

⚠ `docker compose down -v` borra **todo**, incluidos los modelos: la próxima vez `ollama-init` los vuelve a descargar.

## Variables de entorno

Todas están documentadas en [`.env.example`](.env.example). `.env` no se versiona. Por defecto se usa Ollama
local, así que **no hace falta ninguna API key**. Para usar OpenAI: `LLM_PROVIDER=openai` y `OPENAI_API_KEY=...`.

## Desarrollo local (sin Docker)

Backend (requiere [uv](https://docs.astral.sh/uv/)):

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload     # http://localhost:8000
```

Frontend (requiere Node 24):

```bash
cd frontend
npm ci
npm run dev                              # http://localhost:5173, hace proxy de /api a :8000
```

## Tests

```bash
cd backend && uv run pytest
cd frontend && npm test
```

La CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) corre estos mismos tests, más lint y build del
frontend, en cada PR a `main`. Los unit tests usan un LLM falso y no necesitan Ollama. Los evals del asistente
contra un modelo real se corren a mano, con Ollama levantado:

```bash
cd backend && uv run python -m tests.evals.run     # golden dataset: task success, tool accuracy, grounding, latencia
```

Detalle en `.claude/skills/mercanova-run-evals/SKILL.md` y resultados en `docs/EVALS_Y_OBSERVABILIDAD.md`.

## Estructura

```
backend/    API FastAPI (api, services, db, seed, rag, assistant, observability) + tests
frontend/   React + Vite + TypeScript + Tailwind, servido por nginx en Docker
data/       dataset de la cátedra (Excel)
docs/       arquitectura, decisiones, modelo de datos, evals, uso de IA y la letra
.claude/    Skills del equipo para el coding agent (mercanova-*)
```

## Documentación

- [AGENTS.md](AGENTS.md): reglas del proyecto para personas y coding agents.
- [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md): componentes, responsabilidades y diagramas.
- [docs/DECISIONES.md](docs/DECISIONES.md): decisiones de diseño con alternativas y trade-offs.
- [docs/API.md](docs/API.md): contrato de la API y de las interfaces internas del asistente.
- [docs/MODELO_DATOS.md](docs/MODELO_DATOS.md): tablas y datos agregados.
- [docs/REQUERIMIENTOS.md](docs/REQUERIMIENTOS.md): matriz de trazabilidad RF/RNF → implementación → test → estado.
- [docs/CASOS_LIMITE.md](docs/CASOS_LIMITE.md): casos límite con comportamiento esperado y test.
- [docs/LIMITACIONES.md](docs/LIMITACIONES.md): limitaciones conocidas (latencia en CPU, calidad del modelo local) y trabajo futuro.
- [docs/EVALS_Y_OBSERVABILIDAD.md](docs/EVALS_Y_OBSERVABILIDAD.md): golden dataset, métricas y logs.
- [docs/USO_IA.md](docs/USO_IA.md): registro del uso del coding agent.
