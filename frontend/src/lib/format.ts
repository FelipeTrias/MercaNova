// Formato de montos: la API manda USD con dos decimales y el frontend solo los muestra (docs/API.md).

const usd = new Intl.NumberFormat('es-UY', { style: 'currency', currency: 'USD', minimumFractionDigits: 2 })

// Formatea un monto en USD como viene de la API.
export function formatUsd(amount: number): string {
  return usd.format(amount)
}
