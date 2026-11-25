// Tipos del contrato de la API. Espejo de backend/app/schemas/*.py y de docs/API.md.
// Si cambiás un schema en el backend, actualizá este archivo en el mismo PR.

export type StockStatus = 'in_stock' | 'low_stock' | 'out_of_stock'
export type Currency = 'USD'

export interface ErrorResponse {
  detail: string
  code: string
  data: Record<string, unknown> | null
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface HealthResponse {
  status: 'ok'
  app: string
  version: string
  llm_provider: string
}

// ---------- Catálogo (Descubrir) ----------

export type ProductSort = 'relevance' | 'price_asc' | 'price_desc' | 'rating'
export type RelationType = 'alternative_to' | 'accessory_for' | 'often_bought_with'

export interface ProductFilters {
  q?: string
  category?: string
  subcategory?: string
  brand?: string
  min_price?: number
  max_price?: number
  in_stock?: boolean
  include_inactive?: boolean
  sort?: ProductSort
  page?: number
  page_size?: number
}

export interface ProductSummary {
  product_id: string
  sku: string
  name: string
  brand: string
  category: string
  subcategory: string
  short_description: string
  image_url: string | null
  rating: number
  review_count: number
  active: boolean
  currency: Currency
  current_price: number
  list_price: number
  discount_percent: number
  available: number
  stock_status: StockStatus
}

export interface SpecOut {
  group: string
  name: string
  value: string
  value_number: number | null
  unit: string | null
}

export interface WarehouseStockOut {
  warehouse_id: string
  warehouse_name: string
  available: number
  pickup_enabled: boolean
}

export interface RelatedProductOut {
  product_id: string
  name: string
  relation_type: RelationType
  strength: number
}

export interface ProductDetail extends ProductSummary {
  description: string
  recommended_for: string[]
  not_recommended_for: string[]
  key_features: string[]
  tags: string[]
  color: string | null
  weight_kg: number | null
  dimensions: { width_cm: number | null; height_cm: number | null; depth_cm: number | null }
  warranty_months: number
  return_days: number
  launch_date: string | null
  tax_included: boolean
  price_updated_at: string
  specs: SpecOut[]
  stock_by_warehouse: WarehouseStockOut[]
  related: RelatedProductOut[]
}

export interface CategoryOut {
  category_id: string
  name: string
  product_count: number
  subcategories: { subcategory_id: string; name: string }[]
}

export interface BrandOut {
  brand_id: string
  name: string
  country_of_origin: string
  positioning: string
}

export interface WarehouseOut {
  warehouse_id: string
  name: string
  city: string
  department: string
  pickup_enabled: boolean
  shipping_enabled: boolean
}

// ---------- Carrito, checkout y órdenes (Comprar) ----------

export const MAX_QUANTITY_PER_ITEM = 20

export interface CartItemOut {
  product_id: string
  name: string
  image_url: string | null
  unit_price: number
  quantity: number
  line_total: number
  available: number
  stock_status: StockStatus
  active: boolean
}

export interface CartOut {
  session_id: string
  items: CartItemOut[]
  total_items: number
  total: number
  currency: Currency
}

export interface CheckoutLineOut {
  product_id: string
  name: string
  quantity: number
  unit_price: number
  line_total: number
}

export interface CheckoutPreviewOut {
  confirmation_token: string
  expires_at: string
  lines: CheckoutLineOut[]
  total: number
  currency: Currency
  message: string
}

export type Fulfillment =
  | { type: 'shipping'; address: string }
  | { type: 'pickup'; warehouse_id: string }

export interface CreateOrderRequest {
  session_id: string
  confirmation_token: string
  customer: { name: string; email: string }
  fulfillment: Fulfillment
  payment_method: 'fictitious'
}

export interface OrderItemOut {
  product_id: string
  name: string
  quantity: number
  unit_price: number
  line_total: number
}

export interface OrderOut {
  order_number: string
  status: 'confirmed'
  created_at: string
  customer_name: string
  fulfillment_type: 'shipping' | 'pickup'
  shipping_address: string | null
  pickup_warehouse_id: string | null
  payment_method: 'fictitious'
  items: OrderItemOut[]
  total: number
  currency: Currency
}

export interface OrderSummaryOut {
  order_number: string
  status: 'confirmed'
  created_at: string
  item_count: number
  total: number
  currency: Currency
}

// ---------- Chat y voz (Asistir) ----------

export const MAX_CHAT_MESSAGE_CHARS = 1000

export interface ComparisonOut {
  product_ids: string[]
  rows: { attribute: string; values: Record<string, string | null> }[]
}

export interface ChatResponse {
  run_id: string
  message: string
  recommended_product_ids: string[]
  comparison: ComparisonOut | null
  needs_clarification: boolean
  clarification_question: string | null
  cart_updated: boolean
  fallback: boolean
}

export interface ChatMessageOut {
  role: 'user' | 'assistant'
  content: string
  created_at: string
  recommended_product_ids: string[]
}

export interface TranscriptionOut {
  text: string
  language: string | null
  duration_seconds: number
}
