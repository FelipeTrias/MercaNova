// Piezas chicas de producto compartidas por el catálogo, la ficha y (más adelante) las tarjetas del chat.
// Precio y stock se muestran tal como vienen de la API: el frontend nunca los calcula (docs/API.md).

import type { StockStatus } from '../api/types'
import { formatUsd } from '../lib/format'

const STOCK_LABELS: Record<StockStatus, { text: string; className: string }> = {
  in_stock: { text: 'En stock', className: 'bg-emerald-50 text-emerald-800 ring-emerald-600/20' },
  low_stock: { text: 'Últimas unidades', className: 'bg-amber-50 text-amber-800 ring-amber-600/20' },
  out_of_stock: { text: 'Sin stock', className: 'bg-slate-100 text-slate-600 ring-slate-500/20' },
}

// Etiqueta de disponibilidad; un producto inactivo siempre dice "No disponible".
export function StockBadge({ status, available, active = true }: { status: StockStatus; available?: number; active?: boolean }) {
  if (!active) {
    return <span className="inline-flex rounded-full bg-red-50 px-2 py-0.5 text-xs font-medium text-red-700 ring-1 ring-red-600/20 ring-inset">No disponible</span>
  }
  const label = STOCK_LABELS[status]
  const suffix = status === 'low_stock' && available !== undefined ? ` (${available})` : ''
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${label.className}`}>
      {label.text}
      {suffix}
    </span>
  )
}

// Precio actual y, si hay descuento, el de lista tachado.
export function PriceTag({ current, list, discount, size = 'md' }: { current: number; list: number; discount: number; size?: 'md' | 'lg' }) {
  return (
    <p className="flex flex-wrap items-baseline gap-2">
      <span className={`font-semibold tabular-nums text-slate-900 ${size === 'lg' ? 'text-3xl' : 'text-lg'}`}>{formatUsd(current)}</span>
      {discount > 0 && list > current && (
        <>
          <span className="text-sm text-slate-400 line-through tabular-nums">{formatUsd(list)}</span>
          <span className="text-xs font-semibold text-rose-700">−{discount}%</span>
        </>
      )}
    </p>
  )
}

// Valoración con una estrella y cantidad de reseñas.
export function Rating({ value, count }: { value: number; count: number }) {
  return (
    <span className="text-xs text-slate-600" aria-label={`Valoración ${value.toFixed(1)} de 5, ${count} reseñas`}>
      <span className="text-amber-500">★</span> {value.toFixed(1)} <span className="text-slate-400">({count})</span>
    </span>
  )
}

// Imagen del producto o un recuadro con la inicial si el dataset no trae URL.
export function ProductImage({ src, name, className = '' }: { src: string | null; name: string; className?: string }) {
  if (src) {
    return <img src={src} alt={name} loading="lazy" className={`aspect-square w-full rounded-md bg-slate-100 object-contain ${className}`} />
  }
  return (
    <div aria-hidden="true" className={`flex aspect-square w-full items-center justify-center rounded-md bg-gradient-to-br from-indigo-50 to-slate-100 text-4xl font-semibold text-indigo-300 ${className}`}>
      {name.charAt(0)}
    </div>
  )
}
