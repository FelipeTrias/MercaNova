import { Route, Routes } from 'react-router-dom'
import { CartProvider } from './cart/CartContext'
import { Layout } from './components/Layout'
import { CartPage } from './pages/CartPage'
import { CatalogPage } from './pages/CatalogPage'
import { CheckoutPage } from './pages/CheckoutPage'
import { OrderDetailPage, OrdersPage } from './pages/OrdersPage'
import { Placeholder } from './pages/Placeholder'
import { ProductPage } from './pages/ProductPage'

// Rutas de la app. Cada recorrido reemplaza su Placeholder por la pantalla real:
// Descubrir → catálogo y ficha; Comprar → carrito, checkout, confirmación y órdenes.
function App() {
  return (
    <CartProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<CatalogPage />} />
          <Route path="productos/:productId" element={<ProductPage />} />
          <Route path="carrito" element={<CartPage />} />
          <Route path="checkout" element={<CheckoutPage />} />
          <Route path="ordenes" element={<OrdersPage />} />
          <Route path="ordenes/:orderNumber" element={<OrderDetailPage />} />
          <Route path="*" element={<Placeholder title="Página no encontrada" owner="—" />} />
        </Route>
      </Routes>
    </CartProvider>
  )
}

export default App
