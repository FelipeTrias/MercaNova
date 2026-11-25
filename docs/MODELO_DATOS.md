# Modelo de datos

SQLite (archivo en el volumen `backend-data`), modelos SQLAlchemy en `backend/app/db/models/`, un archivo por
recorrido. El esquema se crea con `create_all` al arrancar (D-18) y el catálogo se carga desde el Excel una sola vez
(D-17). Montos en centavos enteros (D-16).

## Diagrama ER

```mermaid
erDiagram
    brands ||--o{ products : "brand_id"
    products ||--|| prices : "product_id"
    products ||--o{ product_specs : "product_id"
    products ||--o{ inventory : "product_id"
    warehouses ||--o{ inventory : "warehouse_id"
    products ||--o{ product_relations : "product_id / related_product_id"
    carts ||--o{ cart_items : "session_id"
    products ||--o{ cart_items : "product_id"
    checkout_previews ||--o| orders : "confirmation_token"
    orders ||--o{ order_items : "order_id"
    products ||--o{ order_items : "product_id"
    warehouses ||--o{ orders : "pickup_warehouse_id"

    products {
        string product_id PK
        string sku UK
        string name
        string brand_id FK
        string category
        string subcategory
        text description
        text recommended_for
        text not_recommended_for
        bool active
    }
    prices {
        string product_id PK
        int list_price_cents
        int current_price_cents
        int discount_percent
    }
    inventory {
        string product_id PK
        string warehouse_id PK
        int on_hand_qty
        int reserved_qty
        int available_qty
        string inventory_status
    }
    carts {
        string session_id PK
        datetime updated_at
    }
    cart_items {
        int id PK
        string session_id FK
        string product_id FK
        int quantity
    }
    checkout_previews {
        string token PK
        string session_id
        text lines_json
        int total_cents
        datetime expires_at
        datetime used_at
    }
    orders {
        int id PK
        string order_number UK
        string confirmation_token UK
        string session_id
        string fulfillment_type
        int total_cents
    }
    order_items {
        int id PK
        int order_id FK
        string product_id FK
        int quantity
        int unit_price_cents
    }
    chat_messages {
        int id PK
        string session_id
        string role
        text content
        string run_id
        text payload_json
    }
```

`categories` (subcategorías) y `chat_messages` no tienen foreign keys: los productos guardan la categoría por nombre,
como el dataset, y el chat se agrupa por `session_id`.

## Tablas del catálogo (`catalog.py`, recorrido Descubrir)

| Tabla | Origen | Notas |
|---|---|---|
| `brands` | hoja Brands (20) | `brand_name` → `name`. |
| `categories` | hoja Categories (37) | Una fila por subcategoría con su categoría padre. |
| `warehouses` | hoja Warehouses (5) | `pickup_enabled` define dónde se puede retirar. |
| `products` | hoja Products (360) | Listas (`recommended_for`, `key_features`, `tags`…) guardadas con el separador `; ` del Excel; la API las devuelve como arrays. La columna `brand` del Excel no se guarda (sale de `brands`). |
| `product_specs` | hoja Specifications (3000) | Clave-valor: `value_text` o `value_number` + `unit`. |
| `prices` | hoja Pricing (360) | `list_price` y `current_price` en **centavos**. CHECK: precios > 0. |
| `inventory` | hoja Inventory (1800) | PK (`product_id`, `warehouse_id`). CHECK: cantidades ≥ 0 y `available_qty = on_hand_qty - reserved_qty`. |
| `product_relations` | hoja Relations (1080) | `alternative_to`, `accessory_for`, `often_bought_with` con `strength`. |

### Observaciones del dataset (verificadas por el loader y los tests)

- En las 1800 filas de `Inventory` se cumple `available_qty = on_hand_qty - reserved_qty`. La compra mantiene ese
  invariante: descuenta `on_hand_qty` y `available_qty` juntos, repartido entre depósitos (D-13). La base lo exige con
  un CHECK, así que ningún bug puede romperlo en silencio.
- `inventory_status` por depósito sigue la regla 0 = Out of stock, 1–2 = Low stock, 3+ = In stock. La misma regla se
  usa para el estado agregado del producto (`app/services/stock_rules.py`) y se recalcula al descontar stock.
- 17 productos tienen `active = False` y 22 tienen 0 disponible sumando los 5 depósitos: sirven para los casos límite.
- 301 de 360 productos no tienen `not_recommended_for` (queda `NULL`).
- `image_url` apunta a imágenes de placeholder (`placehold.co`).

## Tablas que agrega la aplicación

No vienen en el dataset; las diseñó el equipo.

| Tabla | Archivo / recorrido | Para qué |
|---|---|---|
| `carts`, `cart_items` | `commerce.py` / Comprar | Carrito por `session_id` anónimo. **No guarda precios**: se leen de `prices` cada vez. Una línea por producto, `quantity > 0`. |
| `checkout_previews` | `commerce.py` / Comprar | Resumen validado con `token` de corta vida (ID de operación). `lines_json` es la foto de `[{product_id, quantity, unit_price_cents}]` para detectar cambios de precio o stock al confirmar. `used_at` marca el token como usado. |
| `orders`, `order_items` | `commerce.py` / Comprar | Orden con `order_number` legible (`MN-ORD-000123`), `confirmation_token` único (idempotencia: mismo token → misma orden), datos mínimos del comprador y precio y nombre de cada línea **al momento de la compra**. |
| `chat_messages` | `chat.py` / Asistir | Historial del chat por sesión. `payload_json` guarda la respuesta estructurada; `run_id` enlaza con los logs. Los mensajes de tools quedan solo en los logs. |

### Datos personales

`orders` guarda nombre, email y dirección porque son los datos mínimos de la compra (RF-11). No se loguean
(`AGENTS.md` §5) y la API no devuelve el email en `OrderOut`.

## Datos simulados

Ninguno por ahora: todo el catálogo sale del Excel de la cátedra. Si un recorrido necesita complementar datos, se
hace en el seed y se documenta acá.
