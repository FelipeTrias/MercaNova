// Checkout (recorrido Comprar). La compra se registra solo cuando el usuario confirma en el modal (RF-12):
// 1. "Revisar compra" pide POST /api/checkout/preview → resumen con precios y stock actuales + confirmation_token.
// 2. "Confirmar compra" manda POST /api/orders con ese token. El token es el ID de la operación: un doble clic o un
//    reintento devuelven la misma orden (idempotencia en el backend). El botón además se deshabilita mientras envía.
// 3. Si cambió el precio o el stock (409 PREVIEW_OUTDATED) se muestra el resumen nuevo para volver a confirmar;
//    si venció el token (410) se pide un resumen nuevo.

import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { createOrder, listWarehouses, previewCheckout } from '../api/commerce'
import type { CheckoutPreviewOut, Fulfillment } from '../api/types'
import { useCart } from '../cart/CartContext'
import { ConfirmPurchaseDialog } from '../cart/ConfirmPurchaseDialog'
import { validateCheckoutForm, type CheckoutForm } from '../cart/checkoutForm'
import { useApi } from '../hooks/useApi'
import { formatUsd } from '../lib/format'

const EMPTY_FORM: CheckoutForm = { name: '', email: '', fulfillmentType: 'pickup', address: '', warehouseId: '' }

export function CheckoutPage() {
  const navigate = useNavigate()
  const { cart, refresh } = useCart()
  const warehouses = useApi(listWarehouses, 'warehouses')
  const [form, setForm] = useState<CheckoutForm>(EMPTY_FORM)
  const [errors, setErrors] = useState<Partial<Record<keyof CheckoutForm, string>>>({})
  const [preview, setPreview] = useState<CheckoutPreviewOut | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const pickupWarehouses = warehouses.kind === 'ok' ? warehouses.data.filter((w) => w.pickup_enabled) : []
  const set = <K extends keyof CheckoutForm>(key: K, value: CheckoutForm[K]) => setForm((current) => ({ ...current, [key]: value }))

  // Paso 1: valida el formulario y pide el resumen al backend.
  const review = async (event: FormEvent) => {
    event.preventDefault()
    const found = validateCheckoutForm(form)
    setErrors(found)
    if (Object.keys(found).length > 0) return
    setBusy(true)
    setFailure(null)
    setNotice(null)
    try {
      setPreview(await previewCheckout())
    } catch (error: unknown) {
      setFailure(error instanceof ApiError ? error.message : 'No se pudo preparar la compra.')
      await refresh()
    } finally {
      setBusy(false)
    }
  }

  // Paso 2: confirma con el token del resumen que el usuario está viendo.
  const confirm = async () => {
    if (!preview) return
    setBusy(true)
    const fulfillment: Fulfillment =
      form.fulfillmentType === 'shipping' ? { type: 'shipping', address: form.address.trim() } : { type: 'pickup', warehouse_id: form.warehouseId }
    try {
      const order = await createOrder({ confirmation_token: preview.confirmation_token, customer: { name: form.name.trim(), email: form.email.trim() }, fulfillment })
      await refresh()
      navigate(`/ordenes/${order.order_number}`, { state: { justConfirmed: true } })
    } catch (error: unknown) {
      await handleOrderError(error)
    } finally {
      setBusy(false)
    }
  }

  const handleOrderError = async (error: unknown) => {
    if (error instanceof ApiError && error.code === 'PREVIEW_OUTDATED' && isPreview(error.data?.preview)) {
      setPreview(error.data.preview)
      setNotice('Cambiaron precios o stock desde que abriste el resumen. Revisá el nuevo total y confirmá de nuevo.')
      return
    }
    if (error instanceof ApiError && error.code === 'PREVIEW_EXPIRED') {
      try {
        setPreview(await previewCheckout())
        setNotice('El resumen venció. Te mostramos uno actualizado: confirmá de nuevo.')
        return
      } catch (retryError: unknown) {
        error = retryError
      }
    }
    setPreview(null)
    setFailure(error instanceof ApiError ? error.message : 'No se pudo registrar la compra. No se hizo ningún cambio.')
    await refresh()
  }

  if (cart && cart.items.length === 0 && !preview) {
    return (
      <section className="rounded-lg border border-dashed border-slate-300 bg-white p-10 text-center">
        <h1 className="text-lg font-semibold">Checkout</h1>
        <p className="mt-1 text-sm text-slate-500">Tu carrito está vacío: no hay nada para comprar.</p>
        <Link to="/" className="mt-4 inline-block text-sm font-medium text-indigo-700 hover:underline">
          Ir al catálogo
        </Link>
      </section>
    )
  }

  const field = 'w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 focus:outline-none'
  return (
    <section aria-labelledby="checkout-title" className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_18rem]">
      <form noValidate onSubmit={(e) => void review(e)} className="flex flex-col gap-5 rounded-lg border border-slate-200 bg-white p-5">
        <div>
          <h1 id="checkout-title" className="text-2xl font-semibold tracking-tight">
            Checkout
          </h1>
          <p className="text-sm text-slate-500">Compra ficticia: no se pide tarjeta ni se realiza ningún cobro.</p>
        </div>

        {failure && (
          <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {failure}{' '}
            <Link to="/carrito" className="font-medium underline">
              Revisar carrito
            </Link>
          </p>
        )}

        <fieldset className="grid gap-3 sm:grid-cols-2">
          <legend className="mb-2 text-sm font-semibold">Tus datos</legend>
          <TextField label="Nombre" value={form.name} error={errors.name} autoComplete="name" onChange={(v) => set('name', v)} className={field} />
          <TextField label="Email" type="email" value={form.email} error={errors.email} autoComplete="email" onChange={(v) => set('email', v)} className={field} />
        </fieldset>

        <fieldset className="flex flex-col gap-3">
          <legend className="mb-2 text-sm font-semibold">Entrega</legend>
          <div className="flex flex-wrap gap-4 text-sm">
            <label className="flex items-center gap-2">
              <input type="radio" name="fulfillment" checked={form.fulfillmentType === 'pickup'} onChange={() => set('fulfillmentType', 'pickup')} />
              Retiro en depósito
            </label>
            <label className="flex items-center gap-2">
              <input type="radio" name="fulfillment" checked={form.fulfillmentType === 'shipping'} onChange={() => set('fulfillmentType', 'shipping')} />
              Envío a domicilio
            </label>
          </div>
          {form.fulfillmentType === 'pickup' ? (
            <label className="flex flex-col gap-1 text-sm">
              Depósito
              <select className={field} value={form.warehouseId} aria-invalid={Boolean(errors.warehouseId)} onChange={(e) => set('warehouseId', e.target.value)}>
                <option value="">Elegí un depósito</option>
                {pickupWarehouses.map((w) => (
                  <option key={w.warehouse_id} value={w.warehouse_id}>
                    {w.name} ({w.city})
                  </option>
                ))}
              </select>
              {errors.warehouseId && <span className="text-xs text-red-700">{errors.warehouseId}</span>}
            </label>
          ) : (
            <TextField label="Dirección" value={form.address} error={errors.address} autoComplete="street-address" onChange={(v) => set('address', v)} className={field} />
          )}
        </fieldset>

        <button
          type="submit"
          disabled={busy}
          className="self-start rounded-md bg-indigo-600 px-5 py-2 text-sm font-medium text-white hover:bg-indigo-700 focus-visible:ring-2 focus-visible:ring-indigo-400 focus-visible:outline-none disabled:opacity-60"
        >
          {busy && !preview ? 'Preparando…' : 'Revisar compra'}
        </button>
      </form>

      <aside aria-label="Resumen del carrito" className="self-start rounded-lg border border-slate-200 bg-white p-4 text-sm">
        <h2 className="mb-2 font-semibold">Tu carrito</h2>
        <ul className="space-y-1">
          {cart?.items.map((item) => (
            <li key={item.product_id} className="flex justify-between gap-2">
              <span className="text-slate-600">
                {item.quantity} × {item.name}
              </span>
              <span className="tabular-nums">{formatUsd(item.line_total)}</span>
            </li>
          ))}
        </ul>
        <p className="mt-3 flex justify-between border-t border-slate-100 pt-2 font-semibold">
          <span>Total</span>
          <span className="tabular-nums">{formatUsd(cart?.total ?? 0)}</span>
        </p>
      </aside>

      {preview && (
        <ConfirmPurchaseDialog
          preview={preview}
          notice={notice}
          busy={busy}
          fulfillmentLabel={
            form.fulfillmentType === 'shipping' ? `Envío a ${form.address.trim()}` : `Retiro en ${pickupWarehouses.find((w) => w.warehouse_id === form.warehouseId)?.name ?? form.warehouseId}`
          }
          onConfirm={() => void confirm()}
          onCancel={() => {
            setPreview(null)
            setNotice(null)
          }}
        />
      )}
    </section>
  )
}

function isPreview(value: unknown): value is CheckoutPreviewOut {
  return typeof value === 'object' && value !== null && 'confirmation_token' in value && 'lines' in value && 'total' in value
}

interface TextFieldProps {
  label: string
  value: string
  error?: string
  type?: string
  autoComplete?: string
  className: string
  onChange: (value: string) => void
}

function TextField({ label, value, error, type = 'text', autoComplete, className, onChange }: TextFieldProps) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      {label}
      <input type={type} value={value} autoComplete={autoComplete} aria-invalid={Boolean(error)} maxLength={200} onChange={(e) => onChange(e.target.value)} className={className} />
      {error && <span className="text-xs text-red-700">{error}</span>}
    </label>
  )
}
