// Cliente HTTP mínimo contra el backend. Todas las llamadas pasan por /api
// (proxy de Vite en desarrollo, proxy de nginx en Docker).

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

// Hace un GET y devuelve el JSON tipado; si falla, lanza ApiError con un mensaje legible.
export async function apiGet<T>(path: string): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, { headers: { Accept: 'application/json' } })
  } catch {
    throw new ApiError('No se pudo conectar con el servidor.', 0)
  }
  if (!response.ok) {
    const detail = await readDetail(response)
    throw new ApiError(detail ?? `Error ${response.status} del servidor.`, response.status)
  }
  return (await response.json()) as T
}

// Lee el campo "detail" que devuelve FastAPI en los errores, si existe.
async function readDetail(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') {
      return body.detail
    }
  } catch {
    // El cuerpo no era JSON: usamos el mensaje genérico.
  }
  return null
}

export interface HealthResponse {
  status: 'ok'
  app: string
  version: string
  llm_provider: string
}

export const getHealth = () => apiGet<HealthResponse>('/health')
