import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiPost, buildUrl } from './client'
import { getSessionId } from '../session'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('buildUrl', () => {
  it('omite los filtros vacíos', () => {
    expect(buildUrl('/products', { q: 'mouse', brand: '', page: 2, in_stock: true, category: undefined })).toBe(
      '/api/products?q=mouse&page=2&in_stock=true',
    )
  })
})

describe('errores del backend', () => {
  it('convierte {detail, code, data} en ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: 'Solo hay 2 unidades disponibles.', code: 'INSUFFICIENT_STOCK', data: { available: 2 } }), {
          status: 409,
        }),
      ),
    )
    const error = await apiPost('/cart/items', {}).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 409, code: 'INSUFFICIENT_STOCK', message: 'Solo hay 2 unidades disponibles.', data: { available: 2 } })
  })
})

describe('getSessionId', () => {
  it('genera un id una vez y lo reutiliza', () => {
    const first = getSessionId()
    expect(first).toMatch(/^[A-Za-z0-9-]{8,64}$/)
    expect(getSessionId()).toBe(first)
  })

  it('sigue funcionando si localStorage falla', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('bloqueado')
    })
    const id = getSessionId()
    expect(id).toMatch(/^[A-Za-z0-9-]{8,64}$/)
    expect(getSessionId()).toBe(id)
  })
})
