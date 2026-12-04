import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { detail, mockApi } from '../test/catalogFixtures'

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('ProductPage', () => {
  it('muestra la ficha completa del producto', async () => {
    mockApi((url) => (url.pathname === '/api/products/MN-HEA-0001' ? { status: 200, body: detail() } : undefined))
    renderAt('/productos/MN-HEA-0001')

    expect(await screen.findByRole('heading', { level: 1, name: 'Calm Office Headphones' })).toBeInTheDocument()
    expect(screen.getByText('✓ video calls')).toBeInTheDocument()
    expect(screen.getByText('✕ gaming')).toBeInTheDocument()
    const specs = screen.getByRole('table')
    expect(within(specs).getByRole('rowheader', { name: 'Driver' })).toBeInTheDocument()
    expect(within(specs).getByText('40 mm')).toBeInTheDocument()
    expect(screen.getByText('Montevideo Centro')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Blaster Gaming/ })).toHaveAttribute('href', '/productos/MN-HEA-0002')
    expect(screen.queryByText('No disponible para la venta.')).not.toBeInTheDocument()
  })

  it('avisa que un producto inactivo no está disponible para la venta', async () => {
    mockApi((url) => (url.pathname === '/api/products/MN-HEA-0001' ? { status: 200, body: detail({ active: false }) } : undefined))
    renderAt('/productos/MN-HEA-0001')

    expect(await screen.findByText('No disponible para la venta.')).toBeInTheDocument()
    expect(screen.getByText('No disponible')).toBeInTheDocument()
  })

  it('muestra "no encontrado" si el producto no existe', async () => {
    mockApi(() => undefined)
    renderAt('/productos/MN-XXX-9999')

    expect(await screen.findByRole('heading', { name: 'No encontramos ese producto' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Volver al catálogo' })).toHaveAttribute('href', '/')
  })

  it('muestra el error si el backend falla', async () => {
    mockApi((url) => (url.pathname.startsWith('/api/products/') ? { status: 500, body: { detail: 'Error interno.', code: 'INTERNAL_ERROR', data: null } } : undefined))
    renderAt('/productos/MN-HEA-0001')

    expect(await screen.findByRole('heading', { name: 'No se pudo cargar el producto' })).toBeInTheDocument()
    expect(screen.getByText('Error interno.')).toBeInTheDocument()
  })
})
