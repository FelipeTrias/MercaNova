// Filtros del catálogo: se leen de la URL (query string) y se pasan tal cual a GET /api/products.

import type { ProductFilters, ProductSort } from '../api/types'

export const PAGE_SIZE = 24
export const SORTS: { value: ProductSort; label: string }[] = [
  { value: 'relevance', label: 'Más relevantes' },
  { value: 'price_asc', label: 'Menor precio' },
  { value: 'price_desc', label: 'Mayor precio' },
  { value: 'rating', label: 'Mejor valorados' },
]

// Lee los filtros de la URL, ignorando valores inválidos.
export function filtersFromParams(params: URLSearchParams): ProductFilters {
  const number = (name: string) => {
    const raw = params.get(name)
    if (raw === null || raw.trim() === '') return undefined
    const value = Number(raw)
    return Number.isFinite(value) && value >= 0 ? value : undefined
  }
  const sort = params.get('sort')
  const page = number('page')
  return {
    q: params.get('q') || undefined,
    category: params.get('category') || undefined,
    brand: params.get('brand') || undefined,
    min_price: number('min_price'),
    max_price: number('max_price'),
    in_stock: params.get('in_stock') === 'true' || undefined,
    sort: SORTS.some((s) => s.value === sort) ? (sort as ProductSort) : undefined,
    page: page && Number.isInteger(page) && page >= 1 ? page : undefined,
    page_size: PAGE_SIZE,
  }
}
