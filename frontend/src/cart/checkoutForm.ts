// Validación del formulario de checkout en el navegador. Son las mismas reglas que CreateOrderRequest en el backend,
// que vuelve a validar todo: esto solo evita un viaje para errores obvios.

export interface CheckoutForm {
  name: string
  email: string
  fulfillmentType: 'pickup' | 'shipping'
  address: string
  warehouseId: string
}

const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

// Devuelve un mensaje por campo inválido (vacío si está todo bien).
export function validateCheckoutForm(form: CheckoutForm): Partial<Record<keyof CheckoutForm, string>> {
  const errors: Partial<Record<keyof CheckoutForm, string>> = {}
  if (form.name.trim().length < 2) errors.name = 'Escribí tu nombre (al menos 2 letras).'
  if (!EMAIL_PATTERN.test(form.email.trim())) errors.email = 'Escribí un email válido, por ejemplo ana@ejemplo.com.'
  if (form.fulfillmentType === 'shipping' && form.address.trim().length < 5) errors.address = 'Escribí la dirección de entrega.'
  if (form.fulfillmentType === 'pickup' && !form.warehouseId) errors.warehouseId = 'Elegí dónde retirar.'
  return errors
}
