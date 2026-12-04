import { Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { CatalogPage } from './pages/CatalogPage'
import { Placeholder } from './pages/Placeholder'
import { ProductPage } from './pages/ProductPage'

// Rutas de la app. Cada recorrido reemplaza su Placeholder por la pantalla real:
// Descubrir → catálogo y ficha; Comprar → carrito, checkout, confirmación y órdenes.
function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<CatalogPage />} />
        <Route path="productos/:productId" element={<ProductPage />} />
        <Route path="carrito" element={<Placeholder title="Carrito" owner="Comprar" />} />
        <Route path="checkout" element={<Placeholder title="Checkout" owner="Comprar" />} />
        <Route path="ordenes" element={<Placeholder title="Mis órdenes" owner="Comprar" />} />
        <Route path="ordenes/:orderNumber" element={<Placeholder title="Detalle de la orden" owner="Comprar" />} />
        <Route path="*" element={<Placeholder title="Página no encontrada" owner="—" />} />
      </Route>
    </Routes>
  )
}

export default App
