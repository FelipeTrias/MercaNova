// Pantalla provisoria: cada recorrido la reemplaza por la suya.
export function Placeholder({ title, owner }: { title: string; owner: string }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
      <h1 className="mb-1 text-lg font-semibold">{title}</h1>
      <p className="text-sm text-slate-500">En construcción (recorrido {owner}).</p>
    </section>
  )
}
