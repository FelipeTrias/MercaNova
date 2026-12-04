import { NavLink, Outlet } from 'react-router-dom'
import { useCart } from '../cart/CartContext'
import { ChatPanel } from '../chat/ChatPanel'
import { HealthBadge } from './HealthBadge'

const links = [
  { to: '/', label: 'Catálogo', end: true },
  { to: '/carrito', label: 'Carrito', end: false },
  { to: '/ordenes', label: 'Mis órdenes', end: false },
]

// Estructura común de todas las pantallas: encabezado con navegación, contenido y lugar fijo para el chat.
export function Layout() {
  const { cart } = useCart()
  const cartCount = cart?.total_items ?? 0
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <p className="text-lg font-semibold text-indigo-700">MercaNova</p>
            <p className="text-xs text-slate-500">Asistente de compras con IA</p>
          </div>
          <nav className="flex gap-1" aria-label="Principal">
            {links.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                end={link.end}
                className={({ isActive }) =>
                  `rounded-md px-3 py-2 text-sm font-medium ${isActive ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-100'}`
                }
              >
                {link.label}
                {link.to === '/carrito' && cartCount > 0 && (
                  <span aria-label={`${cartCount} productos`} className="ml-1.5 rounded-full bg-indigo-600 px-1.5 py-0.5 text-xs font-semibold text-white tabular-nums">
                    {cartCount}
                  </span>
                )}
              </NavLink>
            ))}
          </nav>
          <HealthBadge />
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-6 px-4 py-6 lg:flex-row">
        <main className="min-w-0 flex-1">
          <Outlet />
        </main>
        {/* Recorrido Asistir: el panel de chat, siempre visible (debajo del contenido en pantallas chicas). */}
        <aside id="chat-panel" aria-label="Asistente" className="w-full shrink-0 lg:w-96">
          <ChatPanel />
        </aside>
      </div>
    </div>
  )
}
