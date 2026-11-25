import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('App', () => {
  it('muestra el backend conectado cuando /api/health responde ok', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ status: 'ok', app: 'MercaNova', version: '0.1.0', llm_provider: 'ollama' }),
          { status: 200 },
        ),
      ),
    )
    render(<App />)
    expect(await screen.findByText(/Backend conectado/)).toBeInTheDocument()
  })

  it('muestra un error claro cuando el backend no responde', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network')))
    render(<App />)
    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo conectar con el servidor.')
  })
})
