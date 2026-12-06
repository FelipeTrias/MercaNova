// Datos y backend falso para los tests de Comprar (carrito, checkout y órdenes).

import { vi } from 'vitest'
import type { CartItemOut, CartOut, CheckoutPreviewOut, OrderOut, WarehouseOut } from '../api/types'

export const cartItem = (overrides: Partial<CartItemOut> = {}): CartItemOut => ({
  product_id: 'MN-HEA-0001',
  name: 'Calm Office Headphones',
  image_url: null,
  unit_price: 149.9,
  quantity: 2,
  line_total: 299.8,
  available: 7,
  stock_status: 'in_stock',
  active: true,
  ...overrides,
})

export const cart = (items: CartItemOut[]): CartOut => ({
  session_id: 's',
  items,
  total_items: items.reduce((sum, item) => sum + item.quantity, 0),
  total: Math.round(items.reduce((sum, item) => sum + item.line_total, 0) * 100) / 100,
  currency: 'USD',
})

export const preview = (overrides: Partial<CheckoutPreviewOut> = {}): CheckoutPreviewOut => ({
  confirmation_token: 'tok-1',
  expires_at: '2026-12-04T15:10:00Z',
  lines: [{ product_id: 'MN-HEA-0001', name: 'Calm Office Headphones', quantity: 2, unit_price: 149.9, line_total: 299.8 }],
  total: 299.8,
  currency: 'USD',
  message: 'Revisá el resumen y confirmá para registrar la compra.',
  ...overrides,
})

export const order = (overrides: Partial<OrderOut> = {}): OrderOut => ({
  order_number: 'MN-2026-000001',
  status: 'confirmed',
  created_at: '2026-12-04T15:00:00Z',
  customer_name: 'Ana Pérez',
  fulfillment_type: 'pickup',
  shipping_address: null,
  pickup_warehouse_id: 'WH-MVD-CEN',
  payment_method: 'fictitious',
  items: [{ product_id: 'MN-HEA-0001', name: 'Calm Office Headphones', quantity: 2, unit_price: 149.9, line_total: 299.8 }],
  total: 299.8,
  currency: 'USD',
  ...overrides,
})

export const warehouses: WarehouseOut[] = [
  { warehouse_id: 'WH-MVD-CEN', name: 'Montevideo Centro', city: 'Montevideo', department: 'Montevideo', pickup_enabled: true, shipping_enabled: true },
  { warehouse_id: 'WH-CAN', name: 'Canelones', city: 'Canelones', department: 'Canelones', pickup_enabled: false, shipping_enabled: true },
]

export interface Call {
  method: string
  path: string
  body: Record<string, unknown> | null
}

type Answer = { status: number; body: unknown; raw?: string }
type Route = (call: Call) => Answer | Promise<Answer> | undefined

export const apiError = (status: number, code: string, detail: string, data: unknown = null): Answer => ({ status, body: { detail, code, data } })

// Reemplaza fetch con un backend falso; `calls` guarda método, ruta y cuerpo de cada pedido.
export function mockCommerceApi(route: Route) {
  const calls: Call[] = []
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost')
    const call: Call = { method: init?.method ?? 'GET', path: url.pathname, body: typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : null }
    calls.push(call)
    const answer = (await route(call)) ?? defaults(call)
    return new Response(answer.raw ?? JSON.stringify(answer.body), { status: answer.status })
  })
  vi.stubGlobal('fetch', fetchMock)
  return { fetchMock, calls }
}

function defaults(call: Call): Answer {
  if (call.path === '/api/health') return { status: 200, body: { status: 'ok', app: 'MercaNova', version: '0.1.0', llm_provider: 'ollama' } }
  if (call.path === '/api/warehouses') return { status: 200, body: warehouses }
  if (call.path === '/api/cart') return { status: 200, body: cart([]) }
  return apiError(404, 'NOT_FOUND', 'No existe')
}
