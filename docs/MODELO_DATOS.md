# Modelo de datos

> Fase 0: descripción del dataset recibido. Las tablas de SQLite y el diagrama ER se agregan en la fase 1
> (catálogo) y la fase 2 (carrito, checkout y órdenes).

## Dataset de la cátedra

`data/MercaNova_dataset_obligatorio_2.xlsx`, 8 hojas relacionadas por `product_id` (`MN-XXX-0001`).

| Hoja | Filas | Contenido |
|---|---|---|
| `Products` | 360 | Ficha del producto. Textos en inglés; listas separadas por `; `. 12 categorías × 30 productos. 17 con `active = False`. |
| `Specifications` | 3000 | Specs clave-valor (`attribute_group`, `attribute_name`, `value_text` / `value_number`, `unit`). |
| `Pricing` | 360 | Precio en USD: `list_price`, `current_price`, `discount_percent`. Rango de `current_price`: 29.18 a 2018.53. |
| `Inventory` | 1800 | Stock por producto y depósito (5 por producto): `on_hand_qty`, `reserved_qty`, `available_qty`. |
| `Warehouses` | 5 | Depósitos, con `pickup_enabled` / `shipping_enabled`. |
| `Categories` | 37 | Categorías y subcategorías. |
| `Brands` | 20 | Marcas con `positioning`. |
| `Relations` | 1080 | `alternative_to`, `accessory_for`, `often_bought_with` con `strength`. |

Observaciones verificadas al inspeccionar el Excel:

- En las 1800 filas de `Inventory` se cumple `available_qty = on_hand_qty - reserved_qty`. La compra mantiene
  ese invariante: descuenta `on_hand_qty` y `available_qty` juntos, repartido entre depósitos (ver D-13 en
  `docs/DECISIONES.md`).
- 22 productos tienen 0 disponible sumando los 5 depósitos: sirven para los casos límite de sin stock.
- `image_url` apunta a imágenes de placeholder (`placehold.co`).

## Datos que agrega la aplicación

Carrito, previews de checkout (token de confirmación) y órdenes no vienen en el dataset: los diseña el equipo
(fase 2).
