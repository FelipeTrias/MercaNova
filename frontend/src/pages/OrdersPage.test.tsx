import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { apiError, mockCommerceApi, order } from '../test/commerceFixtures'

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

describe('OrdersPage', () => {
  it('avisa cuando todavía no hay compras', async () => {
    mockCommerceApi((call) => (call.path === '/api/orders' ? { status: 200, body: [] } : undefined))
    renderAt('/ordenes')

    expect(await screen.findByText('Todavía no hiciste ninguna compra.')).toBeInTheDocument()
  })

  it('lista las órdenes de la sesión con link al detalle', async () => {
    const summary = { order_number: 'MN-2026-000001', status: 'confirmed', created_at: '2026-12-04T15:00:00Z', item_count: 2, total: 299.8, currency: 'USD' }
    mockCommerceApi((call) => (call.path === '/api/orders' ? { status: 200, body: [summary] } : undefined))
    renderAt('/ordenes')

    const link = await screen.findByRole('link', { name: /MN-2026-000001/ })
    expect(link).toHaveAttribute('href', '/ordenes/MN-2026-000001')
    expect(link).toHaveTextContent('2 productos')
  })
})

describe('OrderDetailPage', () => {
  it('muestra el detalle de la orden sin el aviso de compra recién hecha', async () => {
    mockCommerceApi((call) => (call.path === '/api/orders/MN-2026-000001' ? { status: 200, body: order() } : undefined))
    renderAt('/ordenes/MN-2026-000001')

    expect(await screen.findByRole('heading', { name: 'Orden MN-2026-000001' })).toBeInTheDocument()
    expect(screen.getByText('Ana Pérez')).toBeInTheDocument()
    expect(await screen.findByText('Retiro en Montevideo Centro')).toBeInTheDocument()
    expect(screen.queryByText('¡Compra confirmada!')).not.toBeInTheDocument()
  })

  it('explica que solo se ven las órdenes de este navegador si no la encuentra', async () => {
    mockCommerceApi((call) => (call.path === '/api/orders/MN-2026-999999' ? apiError(404, 'NOT_FOUND', 'Orden no encontrada.') : undefined))
    renderAt('/ordenes/MN-2026-999999')

    expect(await screen.findByRole('heading', { name: 'No encontramos esa orden' })).toBeInTheDocument()
  })
})
