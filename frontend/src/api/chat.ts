// Cliente del chat (recorrido Asistir). El turno se pide por streaming para mostrar el progreso
// ("Buscando productos…"); si el navegador no puede leer el stream se usa POST /api/chat.

import { getSessionId } from '../session'
import { ApiError, apiGet, apiPost, buildUrl } from './client'
import type { ChatMessageOut, ChatResponse } from './types'

export interface ChatStatus {
  provider: string
  model: string
  accelerated: boolean | null
}

export interface ChatStep {
  type: string
  label: string
  tool: string | null
}

export interface SseEvent {
  event: string
  data: unknown
}

export const getChatStatus = () => apiGet<ChatStatus>('/chat/status')
export const getChatHistory = () => apiGet<ChatMessageOut[]>('/chat/history', { session_id: getSessionId() })
export const sendChat = (message: string) => apiPost<ChatResponse>('/chat', { session_id: getSessionId(), message })

// Separa un buffer de texto SSE en eventos completos; devuelve además lo que quedó sin terminar.
export function parseSse(buffer: string): { events: SseEvent[]; rest: string } {
  const blocks = buffer.replace(/\r\n/g, '\n').split('\n\n')
  const rest = blocks.pop() ?? ''
  const events: SseEvent[] = []
  for (const block of blocks) {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    if (data.length > 0) events.push({ event, data: JSON.parse(data.join('\n')) as unknown })
  }
  return { events, rest }
}

// Turno del chat con progreso: llama a onStep por cada paso y resuelve con la respuesta final.
export async function streamChat(message: string, onStep: (step: ChatStep) => void): Promise<ChatResponse> {
  let response: Response
  try {
    response = await fetch(buildUrl('/chat/stream'), {
      method: 'POST',
      headers: { Accept: 'text/event-stream', 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: getSessionId(), message }),
    })
  } catch {
    throw new ApiError('No se pudo conectar con el servidor.', 0, 'NETWORK_ERROR')
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown; code?: unknown } | null
    const detail = typeof body?.detail === 'string' ? body.detail : `Error ${response.status} del servidor.`
    throw new ApiError(detail, response.status, typeof body?.code === 'string' ? body.code : 'UNKNOWN')
  }
  if (!response.body) return sendChat(message) // navegador sin streams: misma respuesta, sin progreso

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    const parsed = parseSse(buffer + decoder.decode(value, { stream: true }))
    buffer = parsed.rest
    for (const { event, data } of parsed.events) {
      if (event === 'step') onStep(data as ChatStep)
      if (event === 'final') return data as ChatResponse
      if (event === 'error') throw new ApiError((data as { detail?: string }).detail ?? 'No se pudo completar la respuesta.', 500, 'CHAT_FAILED')
    }
  }
  throw new ApiError('La respuesta del asistente se cortó. Probá de nuevo.', 0, 'STREAM_CLOSED')
}
