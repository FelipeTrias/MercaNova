// Piezas visuales del chat: burbujas, tarjetas de producto y tabla comparativa.
// Precio y stock de las tarjetas salen de GET /api/products/{id}, nunca del texto del modelo (RF-07 / RF-18).

import { useState } from 'react'
import { Link } from 'react-router-dom'
import { getProduct } from '../api/catalog'
import type { ComparisonOut } from '../api/types'
import { useCart } from '../cart/CartContext'
import { PriceTag, StockBadge } from '../components/ProductBits'
import { useApi } from '../hooks/useApi'

export interface ChatEntry {
  id: string
  role: 'user' | 'assistant'
  text: string
  productIds: string[]
  comparison: ComparisonOut | null
  fallback: boolean
}

export function ChatBubble({ entry }: { entry: ChatEntry }) {
  if (entry.role === 'user') {
    return (
      <li className="ml-8 self-end rounded-2xl rounded-br-sm bg-indigo-600 px-3 py-2 text-sm whitespace-pre-wrap text-white">
        <span className="sr-only">Vos: </span>
        {entry.text}
      </li>
    )
  }
  return (
    <li className="mr-4 flex flex-col gap-2">
      <p className={`rounded-2xl rounded-bl-sm px-3 py-2 text-sm whitespace-pre-wrap ${entry.fallback ? 'bg-amber-50 text-amber-900' : 'bg-slate-100 text-slate-800'}`}>
        <span className="sr-only">Asistente: </span>
        {entry.text}
      </p>
      {entry.productIds.length > 0 && (
        <ul aria-label="Productos recomendados" className="flex flex-col gap-2">
          {entry.productIds.map((id) => (
            <ChatProductCard key={id} productId={id} />
          ))}
        </ul>
      )}
      {entry.comparison && <ComparisonTable comparison={entry.comparison} />}
    </li>
  )
}

function ChatProductCard({ productId }: { productId: string }) {
  const product = useApi(() => getProduct(productId), productId)
  const { add } = useCart()
  const [added, setAdded] = useState(false)

  if (product.kind === 'loading') return <li aria-busy="true" className="h-20 animate-pulse rounded-lg border border-slate-200 bg-white" />
  if (product.kind === 'error') return null // un producto que ya no existe no se muestra
  const p = product.data
  const canBuy = p.active && p.available > 0
  return (
    <li className="flex flex-col gap-1.5 rounded-lg border border-slate-200 bg-white p-3">
      <Link to={`/productos/${p.product_id}`} className="text-sm leading-snug font-medium hover:text-indigo-700 hover:underline">
        {p.name}
      </Link>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <PriceTag current={p.current_price} list={p.list_price} discount={p.discount_percent} />
        <StockBadge status={p.stock_status} available={p.available} active={p.active} />
      </div>
      {canBuy && (
        <button
          type="button"
          onClick={() => void add(p.product_id).then(setAdded)}
          className="self-start rounded-md border border-indigo-200 px-2.5 py-1 text-xs font-medium text-indigo-700 hover:bg-indigo-50"
          aria-label={`Agregar ${p.name} al carrito`}
        >
          {added ? 'Agregado ✓' : 'Agregar al carrito'}
        </button>
      )}
    </li>
  )
}

function ComparisonTable({ comparison }: { comparison: ComparisonOut }) {
  // La fila "Producto" trae los nombres: va en el encabezado en vez de los IDs.
  const names = comparison.rows.find((row) => row.attribute === 'Producto')?.values ?? {}
  const rows = comparison.rows.filter((row) => row.attribute !== 'Producto')
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-xs">
        <caption className="sr-only">Comparación de productos</caption>
        <thead>
          <tr className="bg-slate-50 text-left">
            <th scope="col" className="p-2 font-medium text-slate-500">
              Atributo
            </th>
            {comparison.product_ids.map((id) => (
              <th key={id} scope="col" className="p-2 font-medium">
                <Link to={`/productos/${id}`} className="hover:underline">
                  {names[id] ?? id}
                </Link>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.attribute} className="border-t border-slate-100">
              <th scope="row" className="p-2 text-left font-normal text-slate-500">
                {row.attribute}
              </th>
              {comparison.product_ids.map((id) => (
                <td key={id} className="p-2">
                  {row.values[id] ?? '—'}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
