// Datos y fetch falso para los tests de Descubrir.

import { vi } from 'vitest'
import type { BrandOut, CategoryOut, Page, ProductDetail, ProductSummary } from '../api/types'

export const summary = (overrides: Partial<ProductSummary> = {}): ProductSummary => ({
  product_id: 'MN-HEA-0001',
  sku: 'SKU-1',
  name: 'Calm Office Headphones',
  brand: 'Aether',
  category: 'Headphones',
  subcategory: 'Wireless',
  short_description: 'Auriculares para llamadas.',
  image_url: null,
  rating: 4.5,
  review_count: 120,
  active: true,
  currency: 'USD',
  current_price: 149.9,
  list_price: 179.9,
  discount_percent: 17,
  available: 7,
  stock_status: 'in_stock',
  ...overrides,
})

export const detail = (overrides: Partial<ProductDetail> = {}): ProductDetail => ({
  ...summary(),
  description: 'Auriculares cómodos con cancelación de ruido.',
  recommended_for: ['video calls', 'office work'],
  not_recommended_for: ['gaming'],
  key_features: ['ANC', '30 h de batería'],
  tags: ['wireless'],
  color: 'Black',
  weight_kg: 0.25,
  dimensions: { width_cm: null, height_cm: null, depth_cm: null },
  warranty_months: 12,
  return_days: 30,
  launch_date: null,
  tax_included: true,
  price_updated_at: '2026-11-25T12:00:00',
  specs: [
    { group: 'Audio', name: 'Driver', value: '40 mm', value_number: 40, unit: 'mm' },
    { group: 'Battery', name: 'Battery life', value: '30 h', value_number: 30, unit: 'h' },
  ],
  stock_by_warehouse: [
    { warehouse_id: 'WH-MVD-CEN', warehouse_name: 'Montevideo Centro', available: 5, pickup_enabled: true },
    { warehouse_id: 'WH-CAN', warehouse_name: 'Canelones', available: 0, pickup_enabled: false },
  ],
  related: [{ product_id: 'MN-HEA-0002', name: 'Blaster Gaming', relation_type: 'alternative_to', strength: 0.8 }],
  ...overrides,
})

export const page = (items: ProductSummary[], total = items.length): Page<ProductSummary> => ({ items, total, page: 1, page_size: 24 })

export const categories: CategoryOut[] = [{ category_id: 'CAT-HEA', name: 'Headphones', product_count: 12, subcategories: [] }]
export const brands: BrandOut[] = [{ brand_id: 'BR-AET', name: 'Aether', country_of_origin: 'Uruguay', positioning: 'premium' }]

type Route = (url: URL) => { status: number; body: unknown } | undefined

// Reemplaza fetch: responde según la ruta pedida y guarda las URLs para verificarlas.
export function mockApi(route: Route) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), 'http://localhost')
    const defaults: Record<string, unknown> = {
      '/api/health': { status: 'ok', app: 'MercaNova', version: '0.1.0', llm_provider: 'ollama' },
      '/api/categories': categories,
      '/api/brands': brands,
      '/api/cart': { session_id: 's', items: [], total_items: 0, total: 0, currency: 'USD' },
    }
    const answer = route(url) ?? (url.pathname in defaults ? { status: 200, body: defaults[url.pathname] } : { status: 404, body: { detail: 'No existe', code: 'NOT_FOUND', data: null } })
    return new Response(JSON.stringify(answer.body), { status: answer.status })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

// URLs de /api/products que se pidieron, como URLSearchParams.
export function productRequests(fetchMock: ReturnType<typeof mockApi>): URLSearchParams[] {
  return fetchMock.mock.calls
    .map(([input]) => new URL(String(input), 'http://localhost'))
    .filter((url) => url.pathname === '/api/products')
    .map((url) => url.searchParams)
}
