// Panel del asistente (recorrido Asistir), siempre visible al costado de cada pantalla.
// El texto lo escribe el modelo; tarjetas, precios, stock y comparaciones salen de la API.
// El asistente puede agregar al carrito (D-12) pero nunca comprar: la compra exige el modal del checkout.
// La consulta también puede ser por voz: el texto transcripto se manda igual que uno escrito (RF-08, D-30).

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { getChatHistory, getChatStatus, streamChat } from '../api/chat'
import { ApiError } from '../api/client'
import { MAX_CHAT_MESSAGE_CHARS, type ChatResponse } from '../api/types'
import { useCart } from '../cart/CartContext'
import { useApi } from '../hooks/useApi'
import { ChatBubble, type ChatEntry } from './ChatBubbles'
import { VoiceButton } from './VoiceButton'

const SUGGESTIONS = ['Busco auriculares para videollamadas', 'Un monitor para trabajar, hasta 300 dólares', '¿Qué tengo en el carrito?']

let nextId = 0
const entryId = () => `m${++nextId}`

function assistantEntry(response: ChatResponse): ChatEntry {
  const needsQuestion = response.needs_clarification && response.clarification_question && !response.message.includes(response.clarification_question)
  return {
    id: entryId(),
    role: 'assistant',
    text: needsQuestion ? `${response.message}\n\n${response.clarification_question}` : response.message,
    productIds: response.recommended_product_ids,
    comparison: response.comparison,
    fallback: response.fallback,
  }
}

export function ChatPanel() {
  const { refresh } = useCart()
  const status = useApi(getChatStatus, 'chat-status')
  const [entries, setEntries] = useState<ChatEntry[]>([])
  const [draft, setDraft] = useState('')
  const [step, setStep] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const busy = step !== null
  const listEnd = useRef<HTMLDivElement>(null)

  // Recupera la conversación de esta sesión (sobrevive a recargar la página).
  useEffect(() => {
    let active = true
    getChatHistory()
      .then((history) => {
        if (!active) return
        setEntries((current) =>
          current.length > 0
            ? current
            : history.map((m) => ({ id: entryId(), role: m.role, text: m.content, productIds: m.recommended_product_ids, comparison: null, fallback: false })),
        )
      })
      .catch(() => undefined) // sin historial se arranca vacío; el error real aparece al mandar un mensaje
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    listEnd.current?.scrollIntoView?.({ block: 'end' })
  }, [entries, step])

  const send = async (text: string) => {
    const message = text.trim()
    if (!message || busy) return
    setDraft('')
    setError(null)
    setEntries((current) => [...current, { id: entryId(), role: 'user', text: message, productIds: [], comparison: null, fallback: false }])
    setStep('Pensando…')
    try {
      const response = await streamChat(message, (s) => setStep(s.label))
      setEntries((current) => [...current, assistantEntry(response)])
      if (response.cart_updated) await refresh()
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : 'No se pudo hablar con el asistente. Probá de nuevo.')
    } finally {
      setStep(null)
    }
  }

  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    void send(draft)
  }
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void send(draft)
    }
  }

  const slow = status.kind === 'ok' && status.data.accelerated !== true
  return (
    <section aria-labelledby="chat-title" className="flex h-[32rem] flex-col rounded-lg border border-slate-200 bg-white lg:sticky lg:top-4 lg:h-[calc(100vh-7rem)]">
      <header className="border-b border-slate-100 px-4 py-3">
        <h2 id="chat-title" className="font-semibold">
          Asistente de compras
        </h2>
        <p className="text-xs text-slate-500">Te ayuda a buscar, comparar y armar el carrito. La compra la confirmás vos.</p>
        {slow && <p className="mt-1 text-xs text-amber-700">El modelo corre sin GPU: cada respuesta puede tardar hasta un minuto.</p>}
      </header>

      <div className="flex-1 overflow-y-auto px-3 py-3">
        {entries.length === 0 && !busy ? (
          <div className="flex flex-col gap-2">
            <p className="text-sm text-slate-500">Contame qué estás buscando. Por ejemplo:</p>
            {SUGGESTIONS.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                onClick={() => void send(suggestion)}
                className="rounded-md border border-slate-200 px-3 py-2 text-left text-sm text-slate-700 hover:border-indigo-300 hover:bg-indigo-50"
              >
                {suggestion}
              </button>
            ))}
          </div>
        ) : (
          <ol role="log" aria-live="polite" aria-label="Conversación" className="flex flex-col gap-3">
            {entries.map((entry) => (
              <ChatBubble key={entry.id} entry={entry} />
            ))}
          </ol>
        )}
        {busy && (
          <p role="status" className="mt-3 flex items-center gap-2 text-sm text-slate-500">
            <span className="h-2 w-2 animate-pulse rounded-full bg-indigo-500" aria-hidden="true" />
            {step}
          </p>
        )}
        {error && (
          <p role="alert" className="mt-3 rounded-md border border-red-200 bg-red-50 p-2 text-sm text-red-800">
            {error}
          </p>
        )}
        <div ref={listEnd} />
      </div>

      <form onSubmit={onSubmit} className="flex items-end gap-2 border-t border-slate-100 p-3">
        <label htmlFor="chat-input" className="sr-only">
          Mensaje para el asistente
        </label>
        <textarea
          id="chat-input"
          rows={2}
          value={draft}
          maxLength={MAX_CHAT_MESSAGE_CHARS}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Escribí tu consulta…"
          className="min-h-10 flex-1 resize-none rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
        />
        <VoiceButton disabled={busy} onTranscript={(text) => void send(text)} onError={setError} />
        <button
          type="submit"
          disabled={busy || draft.trim() === ''}
          className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 focus-visible:ring-2 focus-visible:ring-indigo-400 focus-visible:outline-none disabled:opacity-50"
        >
          Enviar
        </button>
      </form>
    </section>
  )
}
