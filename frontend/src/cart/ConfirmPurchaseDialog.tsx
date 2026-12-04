// Modal de confirmación de compra (RF-12): muestra exactamente lo que el backend validó en el preview.
// Accesible: role="dialog" con aria-modal, foco inicial en el título y Escape para cancelar.

import { useEffect, useRef } from 'react'
import type { CheckoutPreviewOut } from '../api/types'
import { formatUsd } from '../lib/format'

interface ConfirmPurchaseDialogProps {
  preview: CheckoutPreviewOut
  notice: string | null
  busy: boolean
  fulfillmentLabel: string
  onConfirm: () => void
  onCancel: () => void
}

export function ConfirmPurchaseDialog({ preview, notice, busy, fulfillmentLabel, onConfirm, onCancel }: ConfirmPurchaseDialogProps) {
  const titleRef = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    titleRef.current?.focus()
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && !busy && onCancel()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, onCancel])

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div role="dialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-message" className="w-full max-w-lg rounded-xl bg-white p-6 shadow-2xl">
        <h2 id="confirm-title" ref={titleRef} tabIndex={-1} className="text-lg font-semibold focus:outline-none">
          Confirmá tu compra
        </h2>
        {notice && (
          <p role="status" className="mt-3 rounded-md bg-amber-50 p-3 text-sm text-amber-900">
            {notice}
          </p>
        )}
        <table className="mt-4 w-full text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr>
              <th className="pb-1 font-medium">Producto</th>
              <th className="pb-1 text-right font-medium">Cant.</th>
              <th className="pb-1 text-right font-medium">Precio</th>
              <th className="pb-1 text-right font-medium">Subtotal</th>
            </tr>
          </thead>
          <tbody>
            {preview.lines.map((line) => (
              <tr key={line.product_id} className="border-t border-slate-100">
                <td className="py-1.5 pr-2">{line.name}</td>
                <td className="py-1.5 text-right tabular-nums">{line.quantity}</td>
                <td className="py-1.5 text-right tabular-nums">{formatUsd(line.unit_price)}</td>
                <td className="py-1.5 text-right tabular-nums">{formatUsd(line.line_total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-slate-200">
              <th colSpan={3} className="pt-2 text-left">
                Total
              </th>
              <td className="pt-2 text-right text-lg font-semibold tabular-nums">{formatUsd(preview.total)}</td>
            </tr>
          </tfoot>
        </table>
        <p className="mt-3 text-sm text-slate-600">{fulfillmentLabel}</p>
        <p id="confirm-message" className="mt-3 text-xs text-slate-500">
          {preview.message}
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={onCancel} disabled={busy} className="rounded-md border border-slate-300 px-4 py-2 text-sm hover:bg-slate-50 disabled:opacity-60">
            Volver
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="rounded-md bg-indigo-600 px-5 py-2 text-sm font-medium text-white hover:bg-indigo-700 focus-visible:ring-2 focus-visible:ring-indigo-400 focus-visible:outline-none disabled:opacity-60"
          >
            {busy ? 'Confirmando…' : 'Confirmar compra'}
          </button>
        </div>
      </div>
    </div>
  )
}
