// Llamadas del catálogo (recorrido Descubrir). Contrato en docs/API.md.

import { apiGet } from './client'
import type { BrandOut, CategoryOut, Page, ProductDetail, ProductFilters, ProductSummary } from './types'

export const listProducts = (filters: ProductFilters = {}) => apiGet<Page<ProductSummary>>('/products', { ...filters })
export const getProduct = (productId: string) => apiGet<ProductDetail>(`/products/${encodeURIComponent(productId)}`)
export const listCategories = () => apiGet<CategoryOut[]>('/categories')
export const listBrands = () => apiGet<BrandOut[]>('/brands')
