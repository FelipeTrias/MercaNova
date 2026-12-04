import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { mockApi, page, productRequests, summary } from '../test/catalogFixtures'
import { filtersFromParams } from './catalogFilters'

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

describe('CatalogPage', () => {
  it('lista los productos con precio y stock tal como vienen de la API', async () => {
    mockApi((url) => (url.pathname === '/api/products' ? { status: 200, body: page([summary(), summary({ product_id: 'MN-HEA-0002', name: 'Blaster', stock_status: 'low_stock', available: 2 })]) } : undefined))
    renderAt('/')

    const products = await screen.findByRole('region', { name: 'Productos' })
    expect(await within(products).findByRole('link', { name: 'Calm Office Headphones' })).toHaveAttribute('href', '/productos/MN-HEA-0001')
    expect(screen.getByText('2 productos')).toBeInTheDocument()
    expect(screen.getAllByText(/149,90/)[0]).toBeInTheDocument()
    expect(screen.getByText('Últimas unidades (2)')).toBeInTheDocument()
  })

  it('pasa los filtros de la URL a la API', async () => {
    const fetchMock = mockApi((url) => (url.pathname === '/api/products' ? { status: 200, body: page([summary()]) } : undefined))
    renderAt('/?category=Headphones&max_price=200&in_stock=true&sort=price_asc&page=2')

    await screen.findByText('Calm Office Headphones')
    const params = productRequests(fetchMock).at(-1)
    expect(params?.get('category')).toBe('Headphones')
    expect(params?.get('max_price')).toBe('200')
    expect(params?.get('in_stock')).toBe('true')
    expect(params?.get('sort')).toBe('price_asc')
    expect(params?.get('page')).toBe('2')
  })

  it('buscar actualiza la consulta y vuelve a la página 1', async () => {
    const fetchMock = mockApi((url) => (url.pathname === '/api/products' ? { status: 200, body: page([summary()]) } : undefined))
    renderAt('/?page=3')
    await screen.findByText('Calm Office Headphones')

    fireEvent.change(screen.getByRole('searchbox', { name: 'Buscar productos' }), { target: { value: 'auriculares' } })
    fireEvent.click(screen.getByRole('button', { name: 'Buscar' }))

    await waitFor(() => expect(productRequests(fetchMock).at(-1)?.get('q')).toBe('auriculares'))
    expect(productRequests(fetchMock).at(-1)?.get('page')).toBeNull()
  })

  it('muestra un estado vacío claro', async () => {
    mockApi((url) => (url.pathname === '/api/products' ? { status: 200, body: page([]) } : undefined))
    renderAt('/?q=xyz')

    expect(await screen.findByText('No encontramos productos con esos filtros.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Limpiar filtros' })).toBeInTheDocument()
  })

  it('muestra el error del backend', async () => {
    mockApi((url) => (url.pathname === '/api/products' ? { status: 400, body: { detail: 'El precio mínimo no puede ser mayor que el máximo.', code: 'DOMAIN_ERROR', data: null } } : undefined))
    renderAt('/?min_price=300&max_price=100')

    const alerts = await screen.findAllByRole('alert')
    expect(alerts.some((a) => a.textContent?.includes('precio mínimo'))).toBe(true)
  })

  it('pagina cuando hay más de una página', async () => {
    const fetchMock = mockApi((url) => (url.pathname === '/api/products' ? { status: 200, body: page([summary()], 50) } : undefined))
    renderAt('/')
    await screen.findByText('Página 1 de 3')

    fireEvent.click(screen.getByRole('button', { name: 'Siguiente' }))

    await waitFor(() => expect(productRequests(fetchMock).at(-1)?.get('page')).toBe('2'))
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeEnabled()
  })
})

describe('filtersFromParams', () => {
  it('ignora valores inválidos', () => {
    const filters = filtersFromParams(new URLSearchParams('min_price=-1&max_price=abc&sort=hack&page=0&in_stock=yes'))

    expect(filters).toEqual({ q: undefined, category: undefined, brand: undefined, min_price: undefined, max_price: undefined, in_stock: undefined, sort: undefined, page: undefined, page_size: 24 })
  })
})
