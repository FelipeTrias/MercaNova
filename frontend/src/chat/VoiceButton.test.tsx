import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { audioFileName } from '../api/voice'
import type { ChatResponse } from '../api/types'
import { apiError, mockCommerceApi } from '../test/commerceFixtures'
import { VoiceButton } from './VoiceButton'
import { MAX_RECORDING_MS, VOICE_ERRORS } from './voiceRules'

// MediaRecorder falso: al detenerse entrega un fragmento de audio (o uno vacío) y dispara onstop.
class FakeRecorder {
  static instances: FakeRecorder[] = []
  static chunk = new Blob(['audio-de-prueba'], { type: 'audio/webm' })
  static isTypeSupported = (type: string) => type === 'audio/webm;codecs=opus'
  state: 'inactive' | 'recording' = 'inactive'
  mimeType: string
  ondataavailable: ((event: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null

  constructor(_stream: unknown, options?: { mimeType?: string }) {
    this.mimeType = options?.mimeType ?? ''
    FakeRecorder.instances.push(this)
  }
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    this.ondataavailable?.({ data: FakeRecorder.chunk })
    this.onstop?.()
  }
}

const track = { stop: vi.fn() }
const getUserMedia = vi.fn()

function installMicrophone() {
  FakeRecorder.instances = []
  FakeRecorder.chunk = new Blob(['audio-de-prueba'], { type: 'audio/webm' })
  track.stop.mockClear()
  getUserMedia.mockReset().mockResolvedValue({ getTracks: () => [track] })
  vi.stubGlobal('MediaRecorder', FakeRecorder)
  Object.defineProperty(navigator, 'mediaDevices', { value: { getUserMedia }, configurable: true })
}

beforeEach(installMicrophone)

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const reply: ChatResponse = {
  run_id: 'run-voz',
  message: 'Tengo varias opciones de auriculares inalámbricos.',
  recommended_product_ids: [],
  comparison: null,
  needs_clarification: false,
  clarification_question: null,
  cart_updated: false,
  fallback: false,
}

function chatPanel() {
  return within(screen.getByRole('complementary', { name: 'Asistente' }))
}

async function recordAndStop() {
  const panel = chatPanel()
  fireEvent.click(panel.getByRole('button', { name: 'Grabar consulta por voz' }))
  fireEvent.click(await panel.findByRole('button', { name: 'Detener grabación y enviar' }))
}

function renderApp() {
  render(
    <MemoryRouter initialEntries={['/ordenes']}>
      <App />
    </MemoryRouter>,
  )
}

describe('VoiceButton en el chat', () => {
  it('graba, muestra el texto transcripto y lo manda como una consulta normal', async () => {
    const { calls } = mockCommerceApi((call) => {
      if (call.path === '/api/voice/transcribe') return { status: 200, body: { text: 'Busco auriculares inalámbricos', language: 'es', duration_seconds: 2.1 } }
      if (call.path === '/api/chat/stream') return { status: 200, body: null, raw: `event: final\ndata: ${JSON.stringify(reply)}\n\n` }
      return undefined
    })
    renderApp()

    await recordAndStop()

    expect(await chatPanel().findByText('Busco auriculares inalámbricos')).toBeInTheDocument()
    expect(await chatPanel().findByText(reply.message)).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/api/chat/stream')?.body).toMatchObject({ message: 'Busco auriculares inalámbricos' })
    expect(getUserMedia).toHaveBeenCalledWith({ audio: true })
    expect(FakeRecorder.instances[0].mimeType).toBe('audio/webm;codecs=opus')
    expect(track.stop).toHaveBeenCalled() // se libera el micrófono
  })

  it('muestra el mensaje del backend si el audio no tiene voz', async () => {
    const { calls } = mockCommerceApi((call) =>
      call.path === '/api/voice/transcribe' ? apiError(422, 'AUDIO_UNINTELLIGIBLE', 'No escuchamos nada en el audio. Revisá el micrófono y volvé a intentar.') : undefined,
    )
    renderApp()

    await recordAndStop()

    expect(await chatPanel().findByRole('alert')).toHaveTextContent('No escuchamos nada en el audio')
    expect(calls.some((c) => c.path === '/api/chat/stream')).toBe(false)
  })

  it('avisa cuando el usuario no da permiso de micrófono', async () => {
    mockCommerceApi(() => undefined)
    getUserMedia.mockRejectedValue(new DOMException('Permission denied', 'NotAllowedError'))
    renderApp()

    fireEvent.click(chatPanel().getByRole('button', { name: 'Grabar consulta por voz' }))

    expect(await chatPanel().findByRole('alert')).toHaveTextContent(VOICE_ERRORS.denied)
  })
})

describe('VoiceButton', () => {
  it('explica que el navegador no puede grabar si no hay MediaRecorder', async () => {
    vi.stubGlobal('MediaRecorder', undefined)
    const onError = vi.fn()
    render(<VoiceButton onTranscript={vi.fn()} onError={onError} />)

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Grabar consulta por voz' })))

    expect(onError).toHaveBeenLastCalledWith(VOICE_ERRORS.unsupported)
  })

  it('no manda nada si la grabación quedó vacía', async () => {
    const { fetchMock } = mockCommerceApi(() => undefined)
    FakeRecorder.chunk = new Blob([], { type: 'audio/webm' })
    const onError = vi.fn()
    const onTranscript = vi.fn()
    render(<VoiceButton onTranscript={onTranscript} onError={onError} />)

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Grabar consulta por voz' })))
    expect(FakeRecorder.instances).toHaveLength(1)
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Detener grabación y enviar' })))

    expect(onError).toHaveBeenLastCalledWith(VOICE_ERRORS.empty)
    expect(onTranscript).not.toHaveBeenCalled()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('corta sola antes de los 30 segundos', async () => {
    vi.useFakeTimers()
    mockCommerceApi((call) => (call.path === '/api/voice/transcribe' ? { status: 200, body: { text: 'hola', language: 'es', duration_seconds: 29.5 } } : undefined))
    render(<VoiceButton onTranscript={vi.fn()} onError={vi.fn()} />)

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Grabar consulta por voz' })))
    expect(FakeRecorder.instances[0].state).toBe('recording')
    act(() => vi.advanceTimersByTime(5000))
    expect(screen.getByRole('status')).toHaveTextContent('Grabando… 0:05')

    act(() => vi.advanceTimersByTime(MAX_RECORDING_MS - 5000))

    expect(MAX_RECORDING_MS).toBeLessThan(30_000)
    expect(FakeRecorder.instances[0].state).toBe('inactive')
    expect(track.stop).toHaveBeenCalled()
  })
})

describe('audioFileName', () => {
  it('usa la extensión del tipo grabado', () => {
    expect(audioFileName('audio/webm;codecs=opus')).toBe('consulta.webm')
    expect(audioFileName('audio/mp4')).toBe('consulta.mp4')
    expect(audioFileName('')).toBe('consulta.webm')
  })
})
