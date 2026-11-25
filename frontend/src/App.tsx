import { useEffect, useState } from 'react'
import { ApiError, getHealth, type HealthResponse } from './api/client'

type HealthState =
  | { kind: 'loading' }
  | { kind: 'ok'; data: HealthResponse }
  | { kind: 'error'; message: string }

// Fase 0: pantalla mínima que verifica que el frontend llega al backend.
function App() {
  const [health, setHealth] = useState<HealthState>({ kind: 'loading' })

  useEffect(() => {
    let cancelled = false
    getHealth()
      .then((data) => !cancelled && setHealth({ kind: 'ok', data }))
      .catch((error: unknown) => {
        if (cancelled) return
        const message = error instanceof ApiError ? error.message : 'Error inesperado.'
        setHealth({ kind: 'error', message })
      })
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto max-w-5xl px-4 py-4">
          <h1 className="text-xl font-semibold text-indigo-700">MercaNova</h1>
          <p className="text-sm text-slate-500">Asistente de compras con IA</p>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-8">
        <section className="rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="mb-2 font-medium">Estado del sistema</h2>
          {health.kind === 'loading' && <p className="text-slate-500">Conectando con el backend…</p>}
          {health.kind === 'ok' && (
            <p className="text-emerald-700">
              Backend conectado ({health.data.app} v{health.data.version}, LLM: {health.data.llm_provider}).
            </p>
          )}
          {health.kind === 'error' && (
            <p role="alert" className="text-red-700">
              No se pudo conectar con el backend: {health.message}
            </p>
          )}
        </section>
      </main>
    </div>
  )
}

export default App
