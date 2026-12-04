import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { parseSse } from '../api/chat'
import type { ChatResponse } from '../api/types'
import { detail } from '../test/catalogFixtures'
import { apiError, cart, cartItem, mockCommerceApi } from '../test/commerceFixtures'

function renderApp() {
  return render(
    <MemoryRouter initialEntries={['/ordenes']}>
      <App />
    </MemoryRouter>,
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

const reply = (overrides: Partial<ChatResponse> = {}): ChatResponse => ({
  run_id: 'run-1',
  message: 'Te recomiendo los Calm Office Headphones para tus llamadas.',
  recommended_product_ids: ['MN-HEA-0001'],
  comparison: null,
  needs_clarification: false,
  clarification_question: null,
  cart_updated: false,
  fallback: false,
  ...overrides,
})

const sse = (...events: [string, unknown][]) => events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join('')

function chatPanel() {
  return within(screen.getByRole('complementary', { name: 'Asistente' }))
}

async function ask(text: string) {
  const panel = chatPanel()
  fireEvent.change(panel.getByLabelText('Mensaje para el asistente'), { target: { value: text } })
  fireEvent.click(panel.getByRole('button', { name: 'Enviar' }))
}

describe('parseSse', () => {
  it('separa eventos completos y guarda el resto', () => {
    const { events, rest } = parseSse('event: step\ndata: {"label":"Buscando…"}\n\nevent: final\ndata: {"ok":')
    expect(events).toEqual([{ event: 'step', data: { label: 'Buscando…' } }])
    expect(rest).toBe('event: final\ndata: {"ok":')
  })
})

describe('ChatPanel', () => {
  it('muestra la respuesta y arma la tarjeta con precio y stock de la API', async () => {
    const { calls } = mockCommerceApi((call) => {
      if (call.path === '/api/chat/stream') return { status: 200, body: null, raw: sse(['step', { type: 'tool_started', label: 'Buscando productos…', tool: 'search_products' }], ['final', reply()]) }
      if (call.path === '/api/products/MN-HEA-0001') return { status: 200, body: detail() }
      return undefined
    })
    renderApp()

    await ask('Busco auriculares para la oficina')

    expect(await chatPanel().findByText(/Te recomiendo los Calm Office Headphones/)).toBeInTheDocument()
    const cards = await chatPanel().findByRole('list', { name: 'Productos recomendados' })
    expect(await within(cards).findByRole('link', { name: 'Calm Office Headphones' })).toHaveAttribute('href', '/productos/MN-HEA-0001')
    expect(within(cards).getByText(/149,90/)).toBeInTheDocument()
    expect(calls.find((call) => call.path === '/api/chat/stream')?.body).toMatchObject({ message: 'Busco auriculares para la oficina' })
  })

  it('refresca el carrito cuando el asistente agregó algo', async () => {
    let added = false
    mockCommerceApi((call) => {
      if (call.path === '/api/chat/stream') {
        added = true
        return { status: 200, body: null, raw: sse(['final', reply({ message: 'Listo, lo agregué al carrito.', recommended_product_ids: [], cart_updated: true })]) }
      }
      if (call.path === '/api/cart') return { status: 200, body: added ? cart([cartItem({ quantity: 1 })]) : cart([]) }
      return undefined
    })
    renderApp()

    await ask('Agregá los Calm Office al carrito')

    expect(await screen.findByLabelText('1 productos')).toBeInTheDocument()
  })

  it('muestra la tabla comparativa con los nombres como encabezado', async () => {
    const comparison = {
      product_ids: ['MN-HEA-0001', 'MN-HEA-0002'],
      rows: [
        { attribute: 'Producto', values: { 'MN-HEA-0001': 'Calm Office', 'MN-HEA-0002': 'Blaster Gaming' } },
        { attribute: 'Precio', values: { 'MN-HEA-0001': 'US$ 150,00', 'MN-HEA-0002': 'US$ 90,00' } },
      ],
    }
    mockCommerceApi((call) =>
      call.path === '/api/chat/stream' ? { status: 200, body: null, raw: sse(['final', reply({ message: 'Acá va la comparación.', recommended_product_ids: [], comparison })]) } : undefined,
    )
    renderApp()

    await ask('Compará los dos')

    const table = await chatPanel().findByRole('table', { name: 'Comparación de productos' })
    expect(within(table).getByRole('columnheader', { name: 'Blaster Gaming' })).toBeInTheDocument()
    expect(within(table).getByRole('cell', { name: 'US$ 90,00' })).toBeInTheDocument()
  })

  it('muestra el error del backend y deja seguir escribiendo', async () => {
    mockCommerceApi((call) => (call.path === '/api/chat/stream' ? apiError(422, 'EMPTY_MESSAGE', 'Escribí una consulta para el asistente.') : undefined))
    renderApp()

    await ask('hola')

    expect(await chatPanel().findByRole('alert')).toHaveTextContent('Escribí una consulta para el asistente.')
    expect(chatPanel().getByLabelText('Mensaje para el asistente')).not.toBeDisabled()
  })

  it('recupera el historial de la sesión', async () => {
    mockCommerceApi((call) =>
      call.path === '/api/chat/history'
        ? {
            status: 200,
            body: [
              { role: 'user', content: 'Hola', created_at: '2026-12-04T15:00:00', recommended_product_ids: [] },
              { role: 'assistant', content: '¡Hola! ¿Qué estás buscando?', created_at: '2026-12-04T15:00:05', recommended_product_ids: [] },
            ],
          }
        : undefined,
    )
    renderApp()

    expect(await chatPanel().findByText('¡Hola! ¿Qué estás buscando?')).toBeInTheDocument()
  })

  it('avisa que puede tardar si el modelo no corre en GPU', async () => {
    mockCommerceApi((call) => (call.path === '/api/chat/status' ? { status: 200, body: { provider: 'ollama', model: 'qwen2.5:7b', accelerated: false } } : undefined))
    renderApp()

    expect(await chatPanel().findByText(/puede tardar hasta un minuto/)).toBeInTheDocument()
  })
})
