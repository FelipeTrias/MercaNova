import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

function mockHealthOk() {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: 'ok', app: 'MercaNova', version: '0.1.0', llm_provider: 'ollama' }), { status: 200 }),
    ),
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('App', () => {
  it('muestra el backend conectado cuando /api/health responde ok', async () => {
    mockHealthOk()
    renderAt('/')
    expect(await screen.findByText(/Backend conectado/)).toBeInTheDocument()
  })

  it('muestra un error claro cuando el backend no responde', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network')))
    renderAt('/')
    // La página puede mostrar además su propio error: alcanza con que alguna alerta lo diga.
    const alerts = await screen.findAllByRole('alert')
    expect(alerts.some((alert) => alert.textContent?.includes('No se pudo conectar con el servidor.'))).toBe(true)
  })

  it('navega a las pantallas de cada recorrido', async () => {
    mockHealthOk()
    renderAt('/carrito')
    expect(await screen.findByRole('heading', { name: 'Carrito' })).toBeInTheDocument()
    expect(screen.getByText(/recorrido Comprar/)).toBeInTheDocument()
  })
})
