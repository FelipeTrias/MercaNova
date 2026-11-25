// Cliente HTTP compartido. Todas las llamadas pasan por /api
// (proxy de Vite en desarrollo, proxy de nginx en Docker).
// Cada recorrido agrega sus funciones en su propio archivo (catalog.ts, cart.ts, chat.ts) usando estos helpers.

import type { ErrorResponse, HealthResponse } from './types'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly data: Record<string, unknown> | null

  constructor(message: string, status: number, code = 'UNKNOWN', data: Record<string, unknown> | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.data = data
  }
}

type Query = Record<string, string | number | boolean | undefined | null>

// Arma la URL con los query params que no estén vacíos.
export function buildUrl(path: string, query?: Query): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  }
  const qs = params.toString()
  return `/api${path}${qs ? `?${qs}` : ''}`
}

// Hace el request y devuelve el JSON tipado; si falla, lanza ApiError con el mensaje del backend.
async function request<T>(method: string, path: string, options: { query?: Query; body?: unknown } = {}): Promise<T> {
  const init: RequestInit = { method, headers: { Accept: 'application/json' } }
  if (options.body instanceof FormData) {
    init.body = options.body
  } else if (options.body !== undefined) {
    init.headers = { ...init.headers, 'Content-Type': 'application/json' }
    init.body = JSON.stringify(options.body)
  }
  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), init)
  } catch {
    throw new ApiError('No se pudo conectar con el servidor.', 0, 'NETWORK_ERROR')
  }
  if (!response.ok) {
    const error = await readError(response)
    throw new ApiError(error?.detail ?? `Error ${response.status} del servidor.`, response.status, error?.code, error?.data ?? null)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

// Lee el cuerpo de error {detail, code, data} del backend, si existe.
async function readError(response: Response): Promise<ErrorResponse | null> {
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') {
      const code = 'code' in body && typeof body.code === 'string' ? body.code : 'UNKNOWN'
      const data = 'data' in body && body.data && typeof body.data === 'object' ? (body.data as Record<string, unknown>) : null
      return { detail: body.detail, code, data }
    }
  } catch {
    // El cuerpo no era JSON: usamos el mensaje genérico.
  }
  return null
}

export const apiGet = <T>(path: string, query?: Query) => request<T>('GET', path, { query })
export const apiPost = <T>(path: string, body?: unknown) => request<T>('POST', path, { body })
export const apiPatch = <T>(path: string, body?: unknown) => request<T>('PATCH', path, { body })
export const apiDelete = <T>(path: string, query?: Query) => request<T>('DELETE', path, { query })

export const getHealth = () => apiGet<HealthResponse>('/health')
