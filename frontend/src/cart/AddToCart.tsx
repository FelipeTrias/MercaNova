// Botón "Agregar al carrito" de la ficha. La validación de stock la hace el backend (409 INSUFFICIENT_STOCK);
// acá solo se evita ofrecer más de lo disponible y se muestra el mensaje que devuelva la API.

import { useState } from 'react'
import { Link } from 'react-router-dom'
import { MAX_QUANTITY_PER_ITEM, type ProductDetail } from '../api/types'
import { useCart } from './CartContext'

type Status = { kind: 'idle' } | { kind: 'saving' } | { kind: 'added'; quantity: number } | { kind: 'error'; message: string }

export function AddToCart({ product }: { product: ProductDetail }) {
  const { add, error, dismissError } = useCart()
  const [quantity, setQuantity] = useState(1)
  const [status, setStatus] = useState<Status>({ kind: 'idle' })

  if (!product.active || product.available === 0) {
    return (
      <p className="text-sm text-slate-500">
        {product.active ? 'Sin stock por ahora: no se puede agregar al carrito.' : 'No se puede agregar al carrito.'}
      </p>
    )
  }

  const max = Math.min(MAX_QUANTITY_PER_ITEM, product.available)
  const submit = async () => {
    dismissError()
    setStatus({ kind: 'saving' })
    const ok = await add(product.product_id, quantity)
    setStatus(ok ? { kind: 'added', quantity } : { kind: 'error', message: '' })
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm text-slate-600">
          Cantidad
          <select className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm" value={quantity} onChange={(e) => setQuantity(Number(e.target.value))}>
            {Array.from({ length: max }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={() => void submit()}
          disabled={status.kind === 'saving'}
          className="rounded-md bg-indigo-600 px-5 py-2 text-sm font-medium text-white hover:bg-indigo-700 focus-visible:ring-2 focus-visible:ring-indigo-400 focus-visible:outline-none disabled:opacity-60"
        >
          {status.kind === 'saving' ? 'Agregando…' : 'Agregar al carrito'}
        </button>
      </div>
      {status.kind === 'added' && (
        <p role="status" className="text-sm text-emerald-800">
          Agregaste {status.quantity} al carrito.{' '}
          <Link to="/carrito" className="font-medium underline">
            Ver carrito
          </Link>
        </p>
      )}
      {status.kind === 'error' && error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
    </div>
  )
}
