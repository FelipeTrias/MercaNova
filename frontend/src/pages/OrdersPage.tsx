// Órdenes de la sesión (recorrido Comprar): listado y detalle. El detalle también es la pantalla de confirmación
// después de comprar (llega con state.justConfirmed).

import { Link, useLocation, useParams } from 'react-router-dom'
import { getOrder, listOrders, listWarehouses } from '../api/commerce'
import type { OrderOut } from '../api/types'
import { useApi } from '../hooks/useApi'
import { formatUsd } from '../lib/format'

const dateTime = new Intl.DateTimeFormat('es-UY', { dateStyle: 'medium', timeStyle: 'short' })
const formatDate = (iso: string) => dateTime.format(new Date(iso))

export function OrdersPage() {
  const orders = useApi(listOrders, 'orders')
  return (
    <section aria-labelledby="orders-title" className="flex flex-col gap-4">
      <h1 id="orders-title" className="text-2xl font-semibold tracking-tight">
        Mis órdenes
      </h1>
      {orders.kind === 'loading' && <div aria-busy="true" className="h-40 animate-pulse rounded-lg border border-slate-200 bg-white" />}
      {orders.kind === 'error' && (
        <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          {orders.message}
        </p>
      )}
      {orders.kind === 'ok' && orders.data.length === 0 && (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white p-10 text-center">
          <p className="font-medium">Todavía no hiciste ninguna compra.</p>
          <Link to="/" className="mt-3 inline-block text-sm font-medium text-indigo-700 hover:underline">
            Ir al catálogo
          </Link>
        </div>
      )}
      {orders.kind === 'ok' && orders.data.length > 0 && (
        <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
          {orders.data.map((order) => (
            <li key={order.order_number}>
              <Link to={`/ordenes/${order.order_number}`} className="flex flex-wrap items-center justify-between gap-2 p-4 hover:bg-slate-50">
                <span>
                  <span className="font-medium">{order.order_number}</span>
                  <span className="ml-2 text-sm text-slate-500">{formatDate(order.created_at)}</span>
                </span>
                <span className="text-sm text-slate-600">
                  {order.item_count} {order.item_count === 1 ? 'producto' : 'productos'} ·{' '}
                  <span className="font-semibold text-slate-900 tabular-nums">{formatUsd(order.total)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function OrderDetailPage() {
  const { orderNumber = '' } = useParams()
  const location = useLocation()
  const justConfirmed = (location.state as { justConfirmed?: boolean } | null)?.justConfirmed === true
  const order = useApi(() => getOrder(orderNumber), orderNumber)
  // Solo para mostrar el nombre del depósito; si falla, queda el código.
  const warehouses = useApi(listWarehouses, 'warehouses')
  const warehouseName = (id: string | null) => (warehouses.kind === 'ok' ? warehouses.data.find((w) => w.warehouse_id === id)?.name : undefined) ?? id ?? ''

  if (order.kind === 'loading') return <div aria-busy="true" className="h-64 animate-pulse rounded-lg border border-slate-200 bg-white" />
  if (order.kind === 'error') {
    return (
      <section role="alert" className="rounded-lg border border-slate-200 bg-white p-8 text-center">
        <h1 className="text-lg font-semibold">{order.status === 404 ? 'No encontramos esa orden' : 'No se pudo cargar la orden'}</h1>
        <p className="mt-1 text-sm text-slate-500">{order.status === 404 ? 'Solo podés ver las órdenes hechas desde este navegador.' : order.message}</p>
        <Link to="/ordenes" className="mt-4 inline-block text-sm font-medium text-indigo-700 hover:underline">
          Ver mis órdenes
        </Link>
      </section>
    )
  }
  return <OrderView order={order.data} justConfirmed={justConfirmed} pickupName={warehouseName(order.data.pickup_warehouse_id)} />
}

interface OrderViewProps {
  order: OrderOut
  justConfirmed: boolean
  pickupName: string
}

function OrderView({ order, justConfirmed, pickupName }: OrderViewProps) {
  return (
    <section aria-labelledby="order-title" className="flex flex-col gap-4">
      {justConfirmed && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-emerald-900">
          <p className="font-semibold">¡Compra confirmada!</p>
          <p className="text-sm">Registramos tu orden y descontamos el stock. Es una compra ficticia: no se hizo ningún cobro.</p>
        </div>
      )}
      <div className="rounded-lg border border-slate-200 bg-white p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h1 id="order-title" className="text-2xl font-semibold tracking-tight">
            Orden {order.order_number}
          </h1>
          <span className="text-sm text-slate-500">{formatDate(order.created_at)}</span>
        </div>
        <dl className="mt-3 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
          <dt className="text-slate-500">A nombre de</dt>
          <dd>{order.customer_name}</dd>
          <dt className="text-slate-500">Entrega</dt>
          <dd>{order.fulfillment_type === 'shipping' ? `Envío a ${order.shipping_address ?? ''}` : `Retiro en ${pickupName}`}</dd>
          <dt className="text-slate-500">Pago</dt>
          <dd>Ficticio (sin cobro)</dd>
        </dl>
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
            {order.items.map((item) => (
              <tr key={item.product_id} className="border-t border-slate-100">
                <td className="py-1.5 pr-2">
                  <Link to={`/productos/${item.product_id}`} className="hover:underline">
                    {item.name}
                  </Link>
                </td>
                <td className="py-1.5 text-right tabular-nums">{item.quantity}</td>
                <td className="py-1.5 text-right tabular-nums">{formatUsd(item.unit_price)}</td>
                <td className="py-1.5 text-right tabular-nums">{formatUsd(item.line_total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-slate-200">
              <th colSpan={3} className="pt-2 text-left">
                Total
              </th>
              <td className="pt-2 text-right text-lg font-semibold tabular-nums">{formatUsd(order.total)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <Link to="/ordenes" className="text-sm font-medium text-indigo-700 hover:underline">
        Ver todas mis órdenes
      </Link>
    </section>
  )
}
