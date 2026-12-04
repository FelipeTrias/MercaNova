import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { apiError, cart, cartItem, mockCommerceApi, order, preview, type Call } from '../test/commerceFixtures'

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

const fullCart = cart([cartItem()])
const isOrderPost = (call: Call) => call.method === 'POST' && call.path === '/api/orders'

async function fillPickupForm() {
  fireEvent.change(await screen.findByLabelText('Nombre'), { target: { value: 'Ana Pérez' } })
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'ana@ejemplo.com' } })
  await screen.findByRole('option', { name: /Montevideo Centro/ })
  fireEvent.change(screen.getByLabelText('Depósito'), { target: { value: 'WH-MVD-CEN' } })
}

describe('CheckoutPage', () => {
  it('valida el formulario sin pedir el resumen al backend', async () => {
    const { calls } = mockCommerceApi((call) => (call.path === '/api/cart' ? { status: 200, body: fullCart } : undefined))
    renderAt('/checkout')

    fireEvent.click(await screen.findByRole('button', { name: 'Revisar compra' }))

    expect(screen.getByText('Escribí tu nombre (al menos 2 letras).')).toBeInTheDocument()
    expect(screen.getByText(/Escribí un email válido/)).toBeInTheDocument()
    expect(screen.getByText('Elegí dónde retirar.')).toBeInTheDocument()
    expect(calls.some((call) => call.path === '/api/checkout/preview')).toBe(false)
  })

  it('solo ofrece depósitos con retiro habilitado', async () => {
    mockCommerceApi((call) => (call.path === '/api/cart' ? { status: 200, body: fullCart } : undefined))
    renderAt('/checkout')

    await screen.findByRole('option', { name: /Montevideo Centro/ })
    expect(screen.queryByRole('option', { name: /Canelones/ })).not.toBeInTheDocument()
  })

  it('confirma en el modal, crea la orden con el token y muestra la confirmación', async () => {
    const { calls } = mockCommerceApi((call) => {
      if (call.path === '/api/cart') return { status: 200, body: calls.some(isOrderPost) ? cart([]) : fullCart }
      if (call.path === '/api/checkout/preview') return { status: 200, body: preview() }
      if (isOrderPost(call)) return { status: 201, body: order() }
      if (call.path === '/api/orders/MN-2026-000001') return { status: 200, body: order() }
      return undefined
    })
    renderAt('/checkout')
    await fillPickupForm()

    fireEvent.click(screen.getByRole('button', { name: 'Revisar compra' }))
    const dialog = await screen.findByRole('dialog', { name: 'Confirmá tu compra' })
    expect(within(dialog).getByText(/Retiro en Montevideo Centro/)).toBeInTheDocument()
    expect(calls.some(isOrderPost)).toBe(false)

    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirmar compra' }))

    expect(await screen.findByText('¡Compra confirmada!')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Orden MN-2026-000001' })).toBeInTheDocument()
    const post = calls.find(isOrderPost)
    expect(post?.body).toMatchObject({
      confirmation_token: 'tok-1',
      customer: { name: 'Ana Pérez', email: 'ana@ejemplo.com' },
      fulfillment: { type: 'pickup', warehouse_id: 'WH-MVD-CEN' },
      payment_method: 'fictitious',
    })
  })

  it('un doble clic en Confirmar manda una sola orden', async () => {
    let resolveOrder: (() => void) | undefined
    const pending = new Promise<{ status: number; body: unknown }>((resolve) => (resolveOrder = () => resolve({ status: 201, body: order() })))
    const { calls } = mockCommerceApi((call) => {
      if (call.path === '/api/cart') return { status: 200, body: fullCart }
      if (call.path === '/api/checkout/preview') return { status: 200, body: preview() }
      if (isOrderPost(call)) return pending
      return undefined
    })
    renderAt('/checkout')
    await fillPickupForm()
    fireEvent.click(screen.getByRole('button', { name: 'Revisar compra' }))
    const dialog = await screen.findByRole('dialog')

    const confirm = within(dialog).getByRole('button', { name: 'Confirmar compra' })
    fireEvent.click(confirm)
    fireEvent.click(confirm)

    expect(within(dialog).getByRole('button', { name: 'Confirmando…' })).toBeDisabled()
    expect(calls.filter(isOrderPost)).toHaveLength(1)
    resolveOrder?.()
  })

  it('si cambió el precio muestra el resumen nuevo y confirma con el token nuevo', async () => {
    const updated = preview({ confirmation_token: 'tok-2', total: 319.8, lines: [{ product_id: 'MN-HEA-0001', name: 'Calm Office Headphones', quantity: 2, unit_price: 159.9, line_total: 319.8 }] })
    let attempts = 0
    const { calls } = mockCommerceApi((call) => {
      if (call.path === '/api/cart') return { status: 200, body: fullCart }
      if (call.path === '/api/checkout/preview') return { status: 200, body: preview() }
      if (isOrderPost(call)) {
        attempts += 1
        return attempts === 1 ? apiError(409, 'PREVIEW_OUTDATED', 'Cambiaron precios o stock.', { preview: updated }) : { status: 201, body: order({ total: 319.8 }) }
      }
      if (call.path === '/api/orders/MN-2026-000001') return { status: 200, body: order({ total: 319.8 }) }
      return undefined
    })
    renderAt('/checkout')
    await fillPickupForm()
    fireEvent.click(screen.getByRole('button', { name: 'Revisar compra' }))
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Confirmar compra' }))

    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByText(/Cambiaron precios o stock desde que abriste el resumen/)).toBeInTheDocument()
    expect(within(dialog).getByText(/319,80/)).toBeInTheDocument()

    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirmar compra' }))
    await screen.findByText('¡Compra confirmada!')
    expect(calls.filter(isOrderPost).map((call) => call.body?.confirmation_token)).toEqual(['tok-1', 'tok-2'])
  })

  it('si venció el resumen pide uno nuevo sin crear la orden', async () => {
    let previews = 0
    const { calls } = mockCommerceApi((call) => {
      if (call.path === '/api/cart') return { status: 200, body: fullCart }
      if (call.path === '/api/checkout/preview') {
        previews += 1
        return { status: 200, body: preview({ confirmation_token: `tok-${previews}` }) }
      }
      if (isOrderPost(call)) return apiError(410, 'PREVIEW_EXPIRED', 'El resumen venció.')
      return undefined
    })
    renderAt('/checkout')
    await fillPickupForm()
    fireEvent.click(screen.getByRole('button', { name: 'Revisar compra' }))
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Confirmar compra' }))

    expect(await screen.findByText(/El resumen venció. Te mostramos uno actualizado/)).toBeInTheDocument()
    expect(previews).toBe(2)
    expect(calls.filter(isOrderPost)).toHaveLength(1)
  })

  it('si falta stock cierra el modal y muestra el error del backend', async () => {
    mockCommerceApi((call) => {
      if (call.path === '/api/cart') return { status: 200, body: fullCart }
      if (call.path === '/api/checkout/preview') return { status: 200, body: preview() }
      if (isOrderPost(call)) return apiError(409, 'INSUFFICIENT_STOCK', 'Solo quedan 1 unidades de Calm Office Headphones.', { product_id: 'MN-HEA-0001', available: 1, requested: 2 })
      return undefined
    })
    renderAt('/checkout')
    await fillPickupForm()
    fireEvent.click(screen.getByRole('button', { name: 'Revisar compra' }))
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Confirmar compra' }))

    const alerts = await screen.findAllByRole('alert')
    expect(alerts.some((alert) => alert.textContent?.includes('Solo quedan 1 unidades'))).toBe(true)
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('con el carrito vacío no muestra el formulario', async () => {
    mockCommerceApi(() => undefined)
    renderAt('/checkout')

    expect(await screen.findByText(/Tu carrito está vacío: no hay nada para comprar/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Revisar compra' })).not.toBeInTheDocument()
  })
})
