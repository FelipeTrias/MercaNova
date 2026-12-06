// Estado del carrito compartido por el encabezado, la ficha, el carrito y (más adelante) el chat.
// El backend es la fuente de verdad: cada operación devuelve el CartOut actualizado y se reemplaza entero.

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { ApiError } from '../api/client'
import { addCartItem, clearCart, getCart, removeCartItem, updateCartItem } from '../api/commerce'
import type { CartOut } from '../api/types'

export interface CartContextValue {
  cart: CartOut | null
  loading: boolean
  error: string | null
  refresh: () => Promise<void>
  add: (productId: string, quantity?: number) => Promise<boolean>
  update: (productId: string, quantity: number) => Promise<boolean>
  remove: (productId: string) => Promise<boolean>
  clear: () => Promise<boolean>
  dismissError: () => void
}

const CartContext = createContext<CartContextValue | null>(null)

function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : 'No se pudo actualizar el carrito.'
}

export function CartProvider({ children }: { children: ReactNode }) {
  const [cart, setCart] = useState<CartOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Corre una operación del carrito; devuelve false y guarda el mensaje del backend si falla.
  const run = useCallback(async (operation: () => Promise<CartOut>): Promise<boolean> => {
    try {
      setCart(await operation())
      setError(null)
      return true
    } catch (err: unknown) {
      setError(messageOf(err))
      return false
    } finally {
      setLoading(false)
    }
  }, [])

  const refresh = useCallback(async () => {
    await run(getCart)
  }, [run])

  // Carga inicial: el estado se actualiza recién cuando responde el backend.
  useEffect(() => {
    let active = true
    getCart()
      .then((loaded) => active && setCart(loaded))
      .catch((err: unknown) => active && setError(messageOf(err)))
      .finally(() => active && setLoading(false))
    return () => {
      active = false
    }
  }, [])

  const value = useMemo<CartContextValue>(
    () => ({
      cart,
      loading,
      error,
      refresh,
      add: (productId, quantity = 1) => run(() => addCartItem(productId, quantity)),
      update: (productId, quantity) => run(() => updateCartItem(productId, quantity)),
      remove: (productId) => run(() => removeCartItem(productId)),
      clear: () => run(clearCart),
      dismissError: () => setError(null),
    }),
    [cart, loading, error, refresh, run],
  )

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>
}

// Hook para leer y modificar el carrito; falla si no hay CartProvider arriba.
// eslint-disable-next-line react-refresh/only-export-components
export function useCart(): CartContextValue {
  const value = useContext(CartContext)
  if (!value) throw new Error('useCart necesita estar dentro de <CartProvider>.')
  return value
}
