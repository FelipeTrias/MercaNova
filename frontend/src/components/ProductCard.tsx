// Tarjeta de producto del listado. Reutilizable por el chat (Asistir) para armar sus tarjetas con datos de la API.

import { Link } from 'react-router-dom'
import type { ProductSummary } from '../api/types'
import { PriceTag, ProductImage, Rating, StockBadge } from './ProductBits'

interface ProductCardProps {
  product: ProductSummary
}

export function ProductCard({ product }: ProductCardProps) {
  return (
    <article className="group relative flex flex-col rounded-lg border border-slate-200 bg-white p-3 shadow-sm transition hover:-translate-y-0.5 hover:border-indigo-300 hover:shadow-md focus-within:ring-2 focus-within:ring-indigo-500">
      <ProductImage src={product.image_url} name={product.name} />
      <div className="mt-3 flex flex-1 flex-col gap-1">
        <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
          {product.brand} · {product.subcategory}
        </p>
        <h2 className="text-sm leading-snug font-semibold text-slate-900">
          <Link to={`/productos/${product.product_id}`} className="after:absolute after:inset-0 focus:outline-none">
            {product.name}
          </Link>
        </h2>
        <p className="line-clamp-2 text-xs text-slate-600">{product.short_description}</p>
        <div className="mt-auto flex items-center justify-between gap-2 pt-2">
          <PriceTag current={product.current_price} list={product.list_price} discount={product.discount_percent} />
          <StockBadge status={product.stock_status} available={product.available} active={product.active} />
        </div>
        <Rating value={product.rating} count={product.review_count} />
      </div>
    </article>
  )
}
