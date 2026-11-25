import { useEffect, useState } from 'react'
import { ApiError, getHealth } from '../api/client'

type HealthState = { kind: 'loading' } | { kind: 'ok' } | { kind: 'error'; message: string }

// Indicador chico del estado del backend en el encabezado.
export function HealthBadge() {
  const [health, setHealth] = useState<HealthState>({ kind: 'loading' })

  useEffect(() => {
    let cancelled = false
    getHealth()
      .then(() => !cancelled && setHealth({ kind: 'ok' }))
      .catch((error: unknown) => {
        if (cancelled) return
        setHealth({ kind: 'error', message: error instanceof ApiError ? error.message : 'Error inesperado.' })
      })
    return () => {
      cancelled = true
    }
  }, [])

  if (health.kind === 'loading') return <span className="text-xs text-slate-400">Conectando…</span>
  if (health.kind === 'ok') return <span className="text-xs text-emerald-700">● Backend conectado</span>
  return (
    <span role="alert" className="text-xs text-red-700">
      ● {health.message}
    </span>
  )
}
