// Carrito (recorrido Comprar): precios y totales los calcula el backend; acá solo se muestran.
// Cambiar cantidades y quitar ítems se hace desde acá, nunca desde el chat (D-12).

import { Link } from 'react-router-dom'
import type { CartItemOut } from '../api/types'
import { MAX_QUANTITY_PER_ITEM } from '../api/types'
import { useCart } from '../cart/CartContext'
import { lineProblem } from '../cart/cartRules'
import { ProductImage, StockBadge } from '../components/ProductBits'
import { formatUsd } from '../lib/format'

export function CartPage() {
  const { cart, loading, error, update, remove, clear, dismissError } = useCart()

  if (loading && !cart) return <div aria-busy="true" aria-label="Cargando carrito" className="h-64 animate-pulse rounded-lg border border-slate-200 bg-white" />

  const items = cart?.items ?? []
  const blocked = items.some((item) => lineProblem(item) !== null)

  return (
    <section aria-labelledby="cart-title" className="flex flex-col gap-4">
      <header className="flex items-end justify-between gap-3">
        <h1 id="cart-title" className="text-2xl font-semibold tracking-tight">
          Carrito
        </h1>
        {items.length > 0 && (
          <button type="button" onClick={() => void clear()} className="text-sm text-slate-500 hover:text-red-700 hover:underline">
            Vaciar carrito
          </button>
        )}
      </header>

      {error && (
        <p role="alert" className="flex items-start justify-between gap-3 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          {error}
          <button type="button" onClick={dismissError} aria-label="Cerrar aviso" className="text-red-600 hover:text-red-800">
            ✕
          </button>
        </p>
      )}

      {items.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white p-10 text-center">
          <p className="font-medium">Tu carrito está vacío.</p>
          <p className="mt-1 text-sm text-slate-500">Explorá el catálogo o pedile una recomendación al asistente.</p>
          <Link to="/" className="mt-4 inline-block rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700">
            Ir al catálogo
          </Link>
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
            {items.map((item) => (
              <CartLine key={item.product_id} item={item} onQuantity={(q) => void update(item.product_id, q)} onRemove={() => void remove(item.product_id)} />
            ))}
          </ul>
          <aside aria-label="Resumen" className="flex flex-col gap-3 self-start rounded-lg border border-slate-200 bg-white p-4 lg:sticky lg:top-4">
            <div className="flex items-baseline justify-between text-sm text-slate-600">
              <span>Productos</span>
              <span className="tabular-nums">{cart?.total_items}</span>
            </div>
            <div className="flex items-baseline justify-between">
              <span className="font-medium">Total</span>
              <span className="text-xl font-semibold tabular-nums">{formatUsd(cart?.total ?? 0)}</span>
            </div>
            {blocked ? (
              <p className="text-xs text-red-700">Resolvé los productos marcados para continuar.</p>
            ) : (
              <p className="text-xs text-slate-500">Los precios y el stock se vuelven a verificar al confirmar.</p>
            )}
            <Link
              to="/checkout"
              aria-disabled={blocked}
              onClick={(e) => blocked && e.preventDefault()}
              className={`rounded-md px-4 py-2 text-center text-sm font-medium text-white ${blocked ? 'cursor-not-allowed bg-slate-300' : 'bg-indigo-600 hover:bg-indigo-700'}`}
            >
              Ir al checkout
            </Link>
          </aside>
        </div>
      )}
    </section>
  )
}

interface CartLineProps {
  item: CartItemOut
  onQuantity: (quantity: number) => void
  onRemove: () => void
}

function CartLine({ item, onQuantity, onRemove }: CartLineProps) {
  const problem = lineProblem(item)
  // Se puede elegir hasta lo disponible (y nunca más de 20); si ya hay más, se muestra igual para poder bajarlo.
  const max = Math.max(item.quantity, Math.min(MAX_QUANTITY_PER_ITEM, item.available))
  return (
    <li className={`flex gap-3 p-3 ${problem ? 'bg-red-50/40' : ''}`}>
      <Link to={`/productos/${item.product_id}`} className="w-20 shrink-0">
        <ProductImage src={item.image_url} name={item.name} />
      </Link>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <Link to={`/productos/${item.product_id}`} className="text-sm font-medium hover:text-indigo-700 hover:underline">
          {item.name}
        </Link>
        <p className="text-xs text-slate-500 tabular-nums">{formatUsd(item.unit_price)} c/u</p>
        <StockBadge status={item.stock_status} available={item.available} active={item.active} />
        {problem && <p className="text-xs font-medium text-red-700">{problem}</p>}
      </div>
      <div className="flex flex-col items-end gap-2">
        <span className="font-semibold tabular-nums">{formatUsd(item.line_total)}</span>
        <label className="flex items-center gap-1 text-xs text-slate-600">
          Cantidad
          <select
            className="rounded-md border border-slate-300 bg-white px-1.5 py-1 text-sm"
            value={item.quantity}
            disabled={!item.active || item.available === 0}
            onChange={(e) => onQuantity(Number(e.target.value))}
          >
            {Array.from({ length: max }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
        <button type="button" onClick={onRemove} className="text-xs text-slate-500 hover:text-red-700 hover:underline">
          Quitar
        </button>
      </div>
    </li>
  )
}
