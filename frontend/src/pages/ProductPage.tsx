// Ficha de producto (recorrido Descubrir): descripción, usos, specs, stock por depósito y relacionados.
// Los inactivos se muestran igual, con el aviso "No disponible para la venta" (docs/API.md).

import { Link, useParams } from 'react-router-dom'
import { getProduct } from '../api/catalog'
import type { ProductDetail, RelationType, SpecOut } from '../api/types'
import { AddToCart } from '../cart/AddToCart'
import { PriceTag, ProductImage, Rating, StockBadge } from '../components/ProductBits'
import { useApi } from '../hooks/useApi'

const RELATION_LABELS: Record<RelationType, string> = {
  alternative_to: 'Alternativa',
  accessory_for: 'Accesorio',
  often_bought_with: 'Se compra junto',
}

export function ProductPage() {
  const { productId = '' } = useParams()
  const product = useApi(() => getProduct(productId), productId)

  if (product.kind === 'loading') {
    return <div aria-busy="true" aria-label="Cargando producto" className="h-96 animate-pulse rounded-lg border border-slate-200 bg-white" />
  }
  if (product.kind === 'error') {
    const notFound = product.status === 404 || product.status === 422
    return (
      <section role="alert" className="rounded-lg border border-slate-200 bg-white p-8 text-center">
        <h1 className="text-lg font-semibold">{notFound ? 'No encontramos ese producto' : 'No se pudo cargar el producto'}</h1>
        <p className="mt-1 text-sm text-slate-500">{notFound ? 'Puede que el enlace esté mal escrito.' : product.message}</p>
        <Link to="/" className="mt-4 inline-block text-sm font-medium text-indigo-700 hover:underline">
          Volver al catálogo
        </Link>
      </section>
    )
  }
  return <ProductView product={product.data} />
}

function ProductView({ product }: { product: ProductDetail }) {
  return (
    <article className="flex flex-col gap-6">
      <nav aria-label="Ruta" className="text-xs text-slate-500">
        <Link to="/" className="hover:underline">
          Catálogo
        </Link>{' '}
        /{' '}
        <Link to={`/?category=${encodeURIComponent(product.category)}`} className="hover:underline">
          {product.category}
        </Link>{' '}
        / <span className="text-slate-700">{product.name}</span>
      </nav>

      <div className="grid gap-6 rounded-lg border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <ProductImage src={product.image_url} name={product.name} />
        <div className="flex flex-col gap-3">
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
            {product.brand} · {product.subcategory}
          </p>
          <h1 className="text-2xl leading-tight font-semibold tracking-tight">{product.name}</h1>
          <Rating value={product.rating} count={product.review_count} />
          {!product.active && (
            <p role="status" className="rounded-md bg-red-50 px-3 py-2 text-sm font-medium text-red-800">
              No disponible para la venta.
            </p>
          )}
          <PriceTag current={product.current_price} list={product.list_price} discount={product.discount_percent} size="lg" />
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <StockBadge status={product.stock_status} available={product.available} active={product.active} />
            <span>{product.tax_included ? 'IVA incluido' : 'IVA no incluido'}</span>
            <span>· Garantía {product.warranty_months} meses</span>
            <span>· {product.return_days} días para devolver</span>
          </div>
          <p className="text-sm leading-relaxed text-slate-700">{product.description}</p>
          <UsageLists recommended={product.recommended_for} notRecommended={product.not_recommended_for} />
          <AddToCart product={product} />
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <SpecsTable specs={product.specs} />
        <div className="flex flex-col gap-6">
          <StockByWarehouse product={product} />
          {product.key_features.length > 0 && (
            <section aria-labelledby="features" className="rounded-lg border border-slate-200 bg-white p-4">
              <h2 id="features" className="mb-2 text-sm font-semibold">
                Características
              </h2>
              <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
                {product.key_features.map((f) => (
                  <li key={f}>{f}</li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>

      {product.related.length > 0 && (
        <section aria-labelledby="related">
          <h2 id="related" className="mb-2 text-sm font-semibold">
            Productos relacionados
          </h2>
          <ul className="flex flex-wrap gap-2">
            {product.related.map((r) => (
              <li key={`${r.relation_type}-${r.product_id}`}>
                <Link
                  to={`/productos/${r.product_id}`}
                  className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-sm hover:border-indigo-300 hover:text-indigo-700"
                >
                  <span className="text-xs text-slate-500">{RELATION_LABELS[r.relation_type]}</span>
                  {r.name}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </article>
  )
}

function UsageLists({ recommended, notRecommended }: { recommended: string[]; notRecommended: string[] }) {
  if (recommended.length === 0 && notRecommended.length === 0) return null
  return (
    <div className="grid gap-3 text-sm sm:grid-cols-2">
      {recommended.length > 0 && (
        <div>
          <h2 className="mb-1 text-xs font-semibold text-emerald-800">Ideal para</h2>
          <ul className="space-y-0.5 text-slate-700">
            {recommended.map((r) => (
              <li key={r}>✓ {r}</li>
            ))}
          </ul>
        </div>
      )}
      {notRecommended.length > 0 && (
        <div>
          <h2 className="mb-1 text-xs font-semibold text-rose-800">No recomendado para</h2>
          <ul className="space-y-0.5 text-slate-700">
            {notRecommended.map((r) => (
              <li key={r}>✕ {r}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

// Specs agrupadas por `group`, en el orden en que vienen.
function SpecsTable({ specs }: { specs: SpecOut[] }) {
  if (specs.length === 0) return <div />
  const groups = specs.reduce<Map<string, SpecOut[]>>((acc, spec) => acc.set(spec.group, [...(acc.get(spec.group) ?? []), spec]), new Map())
  return (
    <section aria-labelledby="specs" className="rounded-lg border border-slate-200 bg-white p-4">
      <h2 id="specs" className="mb-3 text-sm font-semibold">
        Especificaciones
      </h2>
      <table className="w-full text-sm">
        {[...groups.entries()].map(([group, items]) => (
          <tbody key={group}>
            <tr>
              <th colSpan={2} scope="colgroup" className="pt-3 pb-1 text-left text-xs font-semibold tracking-wide text-slate-500 uppercase">
                {group}
              </th>
            </tr>
            {items.map((spec) => (
              <tr key={`${group}-${spec.name}`} className="border-t border-slate-100">
                <th scope="row" className="w-1/2 py-1.5 pr-3 text-left font-normal text-slate-600">
                  {spec.name}
                </th>
                <td className="py-1.5 text-slate-900">{spec.value}</td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </section>
  )
}

function StockByWarehouse({ product }: { product: ProductDetail }) {
  return (
    <section aria-labelledby="stock" className="rounded-lg border border-slate-200 bg-white p-4">
      <h2 id="stock" className="mb-2 text-sm font-semibold">
        Disponibilidad por depósito
      </h2>
      <ul className="divide-y divide-slate-100 text-sm">
        {product.stock_by_warehouse.map((w) => (
          <li key={w.warehouse_id} className="flex items-center justify-between py-1.5">
            <span>
              {w.warehouse_name}
              {w.pickup_enabled && <span className="ml-2 text-xs text-slate-500">retiro</span>}
            </span>
            <span className={`tabular-nums ${w.available === 0 ? 'text-slate-400' : 'text-slate-900'}`}>{w.available} u.</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
