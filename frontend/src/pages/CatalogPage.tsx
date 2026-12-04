// Catálogo (recorrido Descubrir): filtros y página viven en la URL, así se pueden compartir y el "atrás" funciona.

import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { listBrands, listCategories, listProducts } from '../api/catalog'
import type { BrandOut, CategoryOut, ProductFilters } from '../api/types'
import { ProductCard } from '../components/ProductCard'
import { useApi } from '../hooks/useApi'
import { SORTS, filtersFromParams } from './catalogFilters'

export function CatalogPage() {
  const [params, setParams] = useSearchParams()
  const filters = filtersFromParams(params)
  const products = useApi(() => listProducts(filters), JSON.stringify(filters))
  const categories = useApi(listCategories, 'categories')
  const brands = useApi(listBrands, 'brands')

  // Cambia un filtro y vuelve a la página 1.
  const update = (changes: Record<string, string | undefined>) => {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(changes)) {
      if (value === undefined || value === '') next.delete(key)
      else next.set(key, value)
    }
    if (!('page' in changes)) next.delete('page')
    setParams(next)
  }

  const page = filters.page ?? 1
  const hasFilters = ['q', 'category', 'brand', 'min_price', 'max_price', 'in_stock'].some((k) => params.has(k))

  return (
    <div className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Catálogo</h1>
          <p className="text-sm text-slate-500">
            {products.kind === 'ok' ? `${products.data.total} productos` : 'Tecnología con precio y stock al día'}
          </p>
        </div>
        <SearchBox initial={filters.q ?? ''} onSearch={(q) => update({ q })} />
      </header>

      <div className="grid gap-5 md:grid-cols-[13rem_1fr]">
        <Filters
          filters={filters}
          categories={categories.kind === 'ok' ? categories.data : []}
          brands={brands.kind === 'ok' ? brands.data : []}
          onChange={update}
          onClear={() => setParams(new URLSearchParams(params.get('sort') ? { sort: params.get('sort') as string } : {}))}
          hasFilters={hasFilters}
        />

        <section aria-label="Productos" aria-busy={products.kind === 'loading'} className="flex min-w-0 flex-col gap-4">
          <div className="flex justify-end">
            <label className="flex items-center gap-2 text-sm text-slate-600">
              Ordenar por
              <select
                className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
                value={filters.sort ?? 'relevance'}
                onChange={(e) => update({ sort: e.target.value === 'relevance' ? undefined : e.target.value })}
              >
                {SORTS.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {products.kind === 'loading' && <ProductGridSkeleton />}
          {products.kind === 'error' && (
            <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-800">
              {products.message}
            </p>
          )}
          {products.kind === 'ok' && products.data.items.length === 0 && (
            <div className="rounded-lg border border-dashed border-slate-300 bg-white p-8 text-center">
              <p className="font-medium">No encontramos productos con esos filtros.</p>
              <p className="mt-1 text-sm text-slate-500">Probá con otra búsqueda, otro rango de precio o preguntale al asistente.</p>
            </div>
          )}
          {products.kind === 'ok' && products.data.items.length > 0 && (
            <>
              <ul className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-4">
                {products.data.items.map((product) => (
                  <li key={product.product_id} className="flex">
                    <ProductCard product={product} />
                  </li>
                ))}
              </ul>
              <Pagination
                page={page}
                totalPages={Math.max(1, Math.ceil(products.data.total / products.data.page_size))}
                onPage={(p) => update({ page: p === 1 ? undefined : String(p) })}
              />
            </>
          )}
        </section>
      </div>
    </div>
  )
}

function SearchBox({ initial, onSearch }: { initial: string; onSearch: (q: string | undefined) => void }) {
  const [text, setText] = useState(initial)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    onSearch(text.trim() || undefined)
  }
  return (
    <form role="search" onSubmit={submit} className="flex w-full max-w-md gap-2">
      <input
        type="search"
        aria-label="Buscar productos"
        placeholder="Buscar por nombre, marca o descripción"
        value={text}
        maxLength={200}
        onChange={(e) => setText(e.target.value)}
        className="min-w-0 flex-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 focus:outline-none"
      />
      <button type="submit" className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 focus-visible:ring-2 focus-visible:ring-indigo-400 focus-visible:outline-none">
        Buscar
      </button>
    </form>
  )
}

interface FiltersProps {
  filters: ProductFilters
  categories: CategoryOut[]
  brands: BrandOut[]
  onChange: (changes: Record<string, string | undefined>) => void
  onClear: () => void
  hasFilters: boolean
}

function Filters({ filters, categories, brands, onChange, onClear, hasFilters }: FiltersProps) {
  const field = 'w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm'
  // Precio: se aplica al salir del campo para no pedir un listado por cada tecla.
  const priceInput = (name: 'min_price' | 'max_price', label: string) => (
    <label className="flex flex-col gap-1 text-xs text-slate-600">
      {label}
      <input
        key={`${name}-${filters[name] ?? ''}`}
        type="number"
        min={0}
        step="1"
        inputMode="decimal"
        defaultValue={filters[name] ?? ''}
        onBlur={(e) => onChange({ [name]: e.target.value || undefined })}
        onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
        className={field}
      />
    </label>
  )
  return (
    <aside aria-label="Filtros" className="flex flex-col gap-4 self-start rounded-lg border border-slate-200 bg-white p-4 text-sm md:sticky md:top-4">
      <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
        Categoría
        <select className={field} value={filters.category ?? ''} onChange={(e) => onChange({ category: e.target.value || undefined })}>
          <option value="">Todas</option>
          {categories.map((c) => (
            <option key={c.category_id} value={c.name}>
              {c.name} ({c.product_count})
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
        Marca
        <select className={field} value={filters.brand ?? ''} onChange={(e) => onChange({ brand: e.target.value || undefined })}>
          <option value="">Todas</option>
          {brands.map((b) => (
            <option key={b.brand_id} value={b.name}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-xs font-medium text-slate-600">Precio (USD)</legend>
        <div className="grid grid-cols-2 gap-2">
          {priceInput('min_price', 'Desde')}
          {priceInput('max_price', 'Hasta')}
        </div>
      </fieldset>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={filters.in_stock === true} onChange={(e) => onChange({ in_stock: e.target.checked ? 'true' : undefined })} />
        Solo con stock
      </label>
      {hasFilters && (
        <button type="button" onClick={onClear} className="self-start text-xs font-medium text-indigo-700 hover:underline">
          Limpiar filtros
        </button>
      )}
    </aside>
  )
}

function Pagination({ page, totalPages, onPage }: { page: number; totalPages: number; onPage: (page: number) => void }) {
  if (totalPages <= 1) return null
  const button = 'rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-40 hover:bg-slate-50'
  return (
    <nav aria-label="Paginación" className="flex items-center justify-center gap-3">
      <button type="button" className={button} disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Anterior
      </button>
      <span className="text-sm text-slate-600 tabular-nums">
        Página {page} de {totalPages}
      </span>
      <button type="button" className={button} disabled={page >= totalPages} onClick={() => onPage(page + 1)}>
        Siguiente
      </button>
    </nav>
  )
}

function ProductGridSkeleton() {
  return (
    <ul aria-hidden="true" className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-4">
      {Array.from({ length: 8 }, (_, i) => (
        <li key={i} className="h-72 animate-pulse rounded-lg border border-slate-200 bg-white" />
      ))}
    </ul>
  )
}
