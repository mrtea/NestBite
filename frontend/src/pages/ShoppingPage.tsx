import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, type Shopping } from '../api'
import { Button, Card, Empty, PageHeader, Sheet, Spinner, useAction } from '../components/ui'
import { dateTime, weekLabel } from '../format'
import { useApp } from '../state'
import { useWeek } from '../useWeek'
import { WeekStatusBadge } from './WeekPage'

export default function ShoppingPage() {
  const { isParent, meta } = useApp()
  const { week, reload: reloadWeek, goTo } = useWeek()
  const [shop, setShop] = useState<Shopping | null>(null)
  const [adding, setAdding] = useState(false)
  const [run, busy] = useAction()
  const navigate = useNavigate()

  const load = useCallback(async () => {
    if (!week) return
    setShop(await api.shopping(week.id))
  }, [week])

  useEffect(() => {
    load().catch(() => setShop(null))
  }, [load])

  if (!week || !meta) return <Spinner />

  const update = async (fn: () => Promise<Shopping>) => {
    const s = await run(fn)
    if (s) setShop(s)
  }

  const send = async () => {
    if (!shop) return
    if (!confirm(`${shop.pending_count} Artikel an die Bring!-Liste „${meta.bring_list_name}“ senden?`)) return
    const r = await run(() => api.sendToBring(week.id), undefined)
    if (r) {
      await Promise.all([load(), reloadWeek()])
      alert(`✅ ${r.sent} Artikel an „${r.list_name}“ gesendet.`)
    } else {
      await load()
    }
  }

  return (
    <>
      <PageHeader title="Einkauf" />

      <div className="mb-4 flex items-center justify-between gap-2">
        <Button variant="secondary" aria-label="Vorherige Woche" onClick={() => goTo(week.prev_start)}>
          ‹
        </Button>
        <div className="text-center">
          <div className="font-semibold">{weekLabel(week.week_start, week.week_end)}</div>
          <WeekStatusBadge week={week} />
        </div>
        <Button variant="secondary" aria-label="Nächste Woche" onClick={() => goTo(week.next_start)}>
          ›
        </Button>
      </div>

      {!shop ? (
        <Spinner />
      ) : (
        <>
          {shop.days_fixed < shop.days_total && (
            <Card className="mb-3 border border-amber-200 bg-amber-50 text-sm text-amber-900">
              Vorläufige Liste: {shop.days_fixed} von {shop.days_total} Tagen geplant. Sie wächst mit jedem fixierten Tag.
              <div className="mt-2">
                <Button variant="secondary" onClick={() => navigate(week.week_start === meta.next_week_start ? '/' : `/?woche=${week.week_start}`)}>
                  Zum Wochenplan
                </Button>
              </div>
            </Card>
          )}
          {isParent && (
            <p className="mb-3 text-sm text-stone-600">
              Hake ab, was ihr schon im Vorrat habt. Alles andere geht mit Mengenangabe an Bring!.
            </p>
          )}
          {shop.groups.length === 0 && (
            <Empty>{shop.days_fixed === 0 ? 'Noch kein Tag geplant. Sobald ein Tag fixiert ist, erscheint hier die Liste.' : 'Keine Zutaten. Haben die Gerichte Zutatenlisten?'}</Empty>
          )}
          <div className="space-y-4">
            {shop.groups.map((g) => (
              <section key={g.category_key}>
                <h2 className="mb-1 px-1 text-sm font-bold tracking-wide text-stone-500 uppercase">{g.label}</h2>
                <Card className="divide-y divide-stone-100 p-0">
                  {g.items.map((i) => (
                    <label key={i.id} className={`flex items-center gap-3 px-4 py-3 ${isParent ? 'active:bg-stone-50' : ''}`}>
                      <input
                        type="checkbox"
                        className="h-6 w-6 shrink-0 accent-brand-600"
                        checked={i.in_pantry}
                        disabled={!isParent || busy}
                        onChange={(e) => update(() => api.patchItem(i.id, { in_pantry: e.target.checked }))}
                        aria-label={`${i.name} im Vorrat`}
                      />
                      <div className={`min-w-0 flex-1 ${i.in_pantry ? 'text-stone-400 line-through' : ''}`}>
                        <div className="font-medium">
                          {i.name}
                          {i.pending && i.synced_at && <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 align-middle text-xs font-semibold text-amber-800">mehr</span>}
                          {i.pending && !i.synced_at && shop.last_sync && <span className="ml-2 rounded bg-sky-100 px-1.5 py-0.5 align-middle text-xs font-semibold text-sky-800">neu</span>}
                        </div>
                        <div className="truncate text-xs text-stone-500">{i.manual ? 'von Hand ergänzt' : i.sources.join(', ')}</div>
                      </div>
                      <span className={`shrink-0 font-semibold ${i.in_pantry ? 'text-stone-400' : ''}`}>{i.display_quantity}</span>
                      {isParent && i.manual && (
                        <button className="px-1 text-stone-400" aria-label="Entfernen" onClick={(e) => { e.preventDefault(); update(() => api.deleteItem(i.id)) }}>
                          ✕
                        </button>
                      )}
                    </label>
                  ))}
                </Card>
              </section>
            ))}
          </div>

          {isParent && (
            <div className="mt-6 grid gap-3">
              <Button variant="secondary" onClick={() => setAdding(true)}>
                + Artikel ergänzen
              </Button>
              <Button variant="ghost" disabled={busy} onClick={() => update(() => api.rebuildShopping(week.id))}>
                Neu berechnen (nach Rezeptänderungen)
              </Button>
              {meta.bring_enabled ? (
                <Button disabled={busy || shop.pending_count === 0} onClick={send} className="bg-[#e3453b] active:bg-[#c73a31]">
                  🛒 {shop.last_sync ? 'Neues an Bring! senden' : 'An Bring! senden'} ({shop.pending_count})
                </Button>
              ) : (
                <p className="text-center text-sm text-stone-500">Bring! ist nicht eingerichtet (BRING_EMAIL/BRING_PASSWORD).</p>
              )}
              {shop.last_sync && (
                <p className={`text-center text-sm ${shop.last_sync_error ? 'text-red-700' : 'text-stone-500'}`}>
                  Letzter Versuch: {dateTime(shop.last_sync)}
                  {shop.last_sync_error && ` – ${shop.last_sync_error}`}
                </p>
              )}
            </div>
          )}
        </>
      )}

      <AddItemSheet
        open={adding}
        onClose={() => setAdding(false)}
        onAdd={async (item) => {
          await update(() => api.addItem(week.id, item))
          setAdding(false)
        }}
      />
    </>
  )
}

function AddItemSheet(props: {
  open: boolean
  onClose: () => void
  onAdd: (item: { name: string; quantity: number | null; unit: string; category_key: string | null }) => void
}) {
  const { meta } = useApp()
  const [name, setName] = useState('')
  const [qty, setQty] = useState('')
  const [unit, setUnit] = useState('')
  const [cat, setCat] = useState('')

  const submit = () => {
    if (!name.trim()) return
    const n = parseFloat(qty.replace(',', '.'))
    props.onAdd({ name: name.trim(), quantity: Number.isFinite(n) ? n : null, unit, category_key: cat || null })
    setName('')
    setQty('')
    setUnit('')
  }

  return (
    <Sheet open={props.open} onClose={props.onClose} title="Artikel ergänzen">
      <div className="space-y-3">
        <input className="field" placeholder="z. B. Zahnpasta" value={name} onChange={(e) => setName(e.target.value)} />
        <div className="flex gap-2">
          <input className="field" inputMode="decimal" placeholder="Menge" value={qty} onChange={(e) => setQty(e.target.value)} />
          <input className="field" list="units-add" placeholder="Einheit" value={unit} onChange={(e) => setUnit(e.target.value)} />
          <datalist id="units-add">
            {meta?.units.map((u) => <option key={u} value={u} />)}
          </datalist>
        </div>
        <select className="field" value={cat} onChange={(e) => setCat(e.target.value)}>
          <option value="">Kategorie …</option>
          {meta?.categories.map((c) => (
            <option key={c.key} value={c.key}>
              {c.label}
            </option>
          ))}
        </select>
        <Button className="w-full" onClick={submit}>
          Hinzufügen
        </Button>
      </div>
    </Sheet>
  )
}
