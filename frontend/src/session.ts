// Sesión anónima: un UUID generado en el navegador que identifica carrito, chat y órdenes (no hay login).
// localStorage puede fallar (modo privado, almacenamiento bloqueado): en ese caso la sesión vive en memoria.

const STORAGE_KEY = 'mercanova.session_id'
let memorySessionId: string | null = null

function newSessionId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `${Date.now().toString(16)}-${Math.random().toString(16).slice(2, 10)}-4000-8000-${Math.random().toString(16).slice(2, 14)}`
}

// Devuelve el session_id persistido o crea uno nuevo.
export function getSessionId(): string {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    if (stored) return stored
    const created = newSessionId()
    window.localStorage.setItem(STORAGE_KEY, created)
    return created
  } catch {
    memorySessionId ??= newSessionId()
    return memorySessionId
  }
}
