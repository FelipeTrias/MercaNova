// Llamadas de carrito, checkout y órdenes (recorrido Comprar). Contrato en docs/API.md.
// El session_id va como query param en GET/DELETE y en el body en POST/PATCH.

import { getSessionId } from '../session'
import { apiDelete, apiGet, apiPatch, apiPost } from './client'
import type { CartOut, CheckoutPreviewOut, CreateOrderRequest, OrderOut, OrderSummaryOut, WarehouseOut } from './types'

const session = () => ({ session_id: getSessionId() })

export const getCart = () => apiGet<CartOut>('/cart', session())
export const addCartItem = (productId: string, quantity = 1) => apiPost<CartOut>('/cart/items', { ...session(), product_id: productId, quantity })
export const updateCartItem = (productId: string, quantity: number) =>
  apiPatch<CartOut>(`/cart/items/${encodeURIComponent(productId)}`, { ...session(), quantity })
export const removeCartItem = (productId: string) => apiDelete<CartOut>(`/cart/items/${encodeURIComponent(productId)}`, session())
export const clearCart = () => apiDelete<CartOut>('/cart', session())

export const previewCheckout = () => apiPost<CheckoutPreviewOut>('/checkout/preview', session())
export const createOrder = (request: Omit<CreateOrderRequest, 'session_id' | 'payment_method'>) =>
  apiPost<OrderOut>('/orders', { ...session(), ...request, payment_method: 'fictitious' })
export const listOrders = () => apiGet<OrderSummaryOut[]>('/orders', session())
export const getOrder = (orderNumber: string) => apiGet<OrderOut>(`/orders/${encodeURIComponent(orderNumber)}`, session())

export const listWarehouses = () => apiGet<WarehouseOut[]>('/warehouses')
