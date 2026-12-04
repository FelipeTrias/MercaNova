// Carga datos de la API con estados explícitos (cargando, listo, error) y descarta respuestas viejas.

import { useEffect, useState } from 'react'
import { ApiError } from '../api/client'

export type ApiState<T> =
  | { kind: 'loading' }
  | { kind: 'ok'; data: T }
  | { kind: 'error'; message: string; status: number }

// `key` identifica el pedido: cuando cambia, se vuelve a cargar (por ejemplo, los filtros serializados).
export function useApi<T>(load: () => Promise<T>, key: string): ApiState<T> {
  const [state, setState] = useState<{ key: string; value: ApiState<T> }>({ key, value: { kind: 'loading' } })

  useEffect(() => {
    let cancelled = false
    load()
      .then((data) => !cancelled && setState({ key, value: { kind: 'ok', data } }))
      .catch((error: unknown) => {
        if (cancelled) return
        const message = error instanceof ApiError ? error.message : 'Error inesperado al cargar los datos.'
        const status = error instanceof ApiError ? error.status : 0
        setState({ key, value: { kind: 'error', message, status } })
      })
    return () => {
      cancelled = true
    }
    // `load` cambia en cada render a propósito: el pedido lo identifica `key`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  return state.key === key ? state.value : { kind: 'loading' }
}
