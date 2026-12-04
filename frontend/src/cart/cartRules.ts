// Reglas de presentación del carrito (el backend vuelve a validar todo al hacer el preview).

import type { CartItemOut } from '../api/types'

// Una línea con problema (inactiva o sin stock suficiente) bloquea el checkout.
export function lineProblem(item: CartItemOut): string | null {
  if (!item.active) return 'Este producto ya no está a la venta: quitalo para seguir.'
  if (item.available === 0) return 'Se quedó sin stock: quitalo para seguir.'
  if (item.quantity > item.available) return `Solo hay ${item.available} disponibles: bajá la cantidad.`
  return null
}
