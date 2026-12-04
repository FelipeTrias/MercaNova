import { describe, expect, it } from 'vitest'
import { cartItem } from '../test/commerceFixtures'
import { lineProblem } from './cartRules'
import { validateCheckoutForm, type CheckoutForm } from './checkoutForm'

describe('lineProblem', () => {
  it('no marca una línea con stock suficiente', () => {
    expect(lineProblem(cartItem({ quantity: 2, available: 7 }))).toBeNull()
  })

  it('marca productos inactivos, sin stock o con más cantidad que la disponible', () => {
    expect(lineProblem(cartItem({ active: false }))).toMatch(/ya no está a la venta/)
    expect(lineProblem(cartItem({ available: 0 }))).toMatch(/sin stock/)
    expect(lineProblem(cartItem({ quantity: 5, available: 3 }))).toBe('Solo hay 3 disponibles: bajá la cantidad.')
  })
})

describe('validateCheckoutForm', () => {
  const valid: CheckoutForm = { name: 'Ana', email: 'ana@ejemplo.com', fulfillmentType: 'pickup', address: '', warehouseId: 'WH-MVD-CEN' }

  it('acepta un formulario completo', () => {
    expect(validateCheckoutForm(valid)).toEqual({})
    expect(validateCheckoutForm({ ...valid, fulfillmentType: 'shipping', warehouseId: '', address: 'Av. Italia 1234' })).toEqual({})
  })

  it('aplica las mismas reglas que el backend', () => {
    expect(validateCheckoutForm({ ...valid, name: ' A ' })).toHaveProperty('name')
    expect(validateCheckoutForm({ ...valid, email: 'ana@ejemplo' })).toHaveProperty('email')
    expect(validateCheckoutForm({ ...valid, warehouseId: '' })).toHaveProperty('warehouseId')
    expect(validateCheckoutForm({ ...valid, fulfillmentType: 'shipping', address: 'Av.' })).toHaveProperty('address')
  })
})
