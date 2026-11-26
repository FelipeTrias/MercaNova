# MercaNova — AI Shopping Assistant

[![CI](https://github.com/FelipeTrias/MercaNova/actions/workflows/ci.yml/badge.svg)](https://github.com/FelipeTrias/MercaNova/actions/workflows/ci.yml)

Obligatorio 2 de **Sistemas de Soporte de Decisión** (ORT). E-commerce end-to-end para la tienda ficticia
MercaNova: el usuario escribe o dice lo que necesita ("auriculares cómodos para videollamadas, máximo USD 200"),
un asistente de IA busca en el catálogo real, recomienda explicando por qué, pide aclaraciones y compara.
Después el usuario arma el carrito, hace un checkout ficticio, confirma explícitamente y se genera una orden
que descuenta el stock.

> Estado: **base común** lista (modelos, seed del Excel, contratos de API, tools y LLM, estructura del frontend).
> Siguiente: tres recorridos en paralelo — Descubrir, Asistir y Comprar (ver `AGENTS.md` §10).

## Requisitos

- Docker Desktop (o Docker Engine + Compose v2.24 o superior).
- ~16 GB libres de disco: imagen de Ollama (~8.5 GB, incluye librerías de GPU) + modelos `qwen2.5:7b`
  (~4.7 GB) y `bge-m3` (~1.2 GB).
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
la conexión). Quedan guardados en el volumen `ollama-models` y no se vuelven a descargar.

Al arrancar, el backend crea las tablas y carga el Excel en SQLite si la base está vacía. Para recargar el catálogo
desde cero: `cd backend && uv run python -m app.seed --reset` (borra también carritos y órdenes de prueba).

**GPU NVIDIA (opcional):** el default corre Ollama en CPU, que funciona en cualquier máquina pero tarda ~10 s por llamada
al modelo. Con una GPU NVIDIA (en Windows, Docker Desktop con WSL2) baja a ~1 s:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

Para borrar todo, incluida la base de datos y los modelos: `docker compose down -v`.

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
contra un modelo real se corren a mano (ver `.claude/skills/mercanova-run-evals/SKILL.md`).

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
- [docs/EVALS_Y_OBSERVABILIDAD.md](docs/EVALS_Y_OBSERVABILIDAD.md): golden dataset, métricas y logs.
- [docs/USO_IA.md](docs/USO_IA.md): registro del uso del coding agent.
