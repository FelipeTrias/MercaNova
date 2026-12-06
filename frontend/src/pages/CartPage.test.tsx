import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { detail } from '../test/catalogFixtures'
import { apiError, cart, cartItem, mockCommerceApi } from '../test/commerceFixtures'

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

describe('CartPage', () => {
  it('muestra el carrito vacío con un camino al catálogo', async () => {
    mockCommerceApi(() => undefined)
    renderAt('/carrito')

    expect(await screen.findByText('Tu carrito está vacío.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir al catálogo' })).toHaveAttribute('href', '/')
  })

  it('lista las líneas con el total del backend y habilita el checkout', async () => {
    mockCommerceApi((call) => (call.path === '/api/cart' ? { status: 200, body: cart([cartItem()]) } : undefined))
    renderAt('/carrito')

    expect(await screen.findAllByRole('link', { name: 'Calm Office Headphones' })).not.toHaveLength(0)
    expect(within(screen.getByRole('complementary', { name: 'Resumen' })).getByText(/299,80/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir al checkout' })).toHaveAttribute('aria-disabled', 'false')
  })

  it('bloquea el checkout si una línea quedó sin stock', async () => {
    const item = cartItem({ available: 0, stock_status: 'out_of_stock' })
    mockCommerceApi((call) => (call.path === '/api/cart' ? { status: 200, body: cart([item]) } : undefined))
    renderAt('/carrito')

    expect(await screen.findByText('Se quedó sin stock: quitalo para seguir.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir al checkout' })).toHaveAttribute('aria-disabled', 'true')
  })

  it('cambia la cantidad y quita líneas con la API del carrito', async () => {
    const { calls } = mockCommerceApi((call) => {
      if (call.method === 'PATCH') return { status: 200, body: cart([cartItem({ quantity: 3, line_total: 449.7 })]) }
      if (call.method === 'DELETE') return { status: 200, body: cart([]) }
      if (call.path === '/api/cart') return { status: 200, body: cart([cartItem()]) }
      return undefined
    })
    renderAt('/carrito')

    fireEvent.change(await screen.findByLabelText('Cantidad'), { target: { value: '3' } })
    expect(await screen.findAllByText(/449,70/)).not.toHaveLength(0)
    expect(calls.find((call) => call.method === 'PATCH')).toMatchObject({ path: '/api/cart/items/MN-HEA-0001', body: { quantity: 3 } })

    fireEvent.click(screen.getByRole('button', { name: 'Quitar' }))
    expect(await screen.findByText('Tu carrito está vacío.')).toBeInTheDocument()
  })

  it('muestra el error del backend si no se puede cambiar la cantidad', async () => {
    mockCommerceApi((call) => {
      if (call.method === 'PATCH') return apiError(409, 'INSUFFICIENT_STOCK', 'Solo quedan 2 unidades.', { product_id: 'MN-HEA-0001', available: 2, requested: 3 })
      if (call.path === '/api/cart') return { status: 200, body: cart([cartItem()]) }
      return undefined
    })
    renderAt('/carrito')

    fireEvent.change(await screen.findByLabelText('Cantidad'), { target: { value: '3' } })
    const alerts = await screen.findAllByRole('alert')
    expect(alerts.some((alert) => alert.textContent?.includes('Solo quedan 2 unidades.'))).toBe(true)
  })
})

describe('AddToCart en la ficha', () => {
  it('agrega la cantidad elegida y actualiza el contador del encabezado', async () => {
    const { calls } = mockCommerceApi((call) => {
      if (call.path === '/api/products/MN-HEA-0001') return { status: 200, body: detail() }
      if (call.method === 'POST' && call.path === '/api/cart/items') return { status: 200, body: cart([cartItem({ quantity: 2 })]) }
      return undefined
    })
    renderAt('/productos/MN-HEA-0001')

    fireEvent.change(await screen.findByLabelText('Cantidad'), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Agregar al carrito' }))

    expect(await screen.findByText(/Agregaste 2 al carrito/)).toBeInTheDocument()
    expect(screen.getByLabelText('2 productos')).toBeInTheDocument()
    expect(calls.find((call) => call.path === '/api/cart/items')?.body).toMatchObject({ product_id: 'MN-HEA-0001', quantity: 2 })
  })

  it('no ofrece agregar un producto sin stock', async () => {
    mockCommerceApi((call) => (call.path === '/api/products/MN-HEA-0001' ? { status: 200, body: detail({ available: 0, stock_status: 'out_of_stock' }) } : undefined))
    renderAt('/productos/MN-HEA-0001')

    expect(await screen.findByText(/Sin stock por ahora/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Agregar al carrito' })).not.toBeInTheDocument()
  })
})
