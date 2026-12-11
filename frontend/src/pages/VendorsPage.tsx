import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, type Vendor, type VendorDetail } from '../api'
import { Badge, Button, Card, Empty, PageHeader, Spinner, useAction } from '../components/ui'
import { dateTime, euro } from '../format'
import { useApp } from '../state'

/** Anbieter für Bestelltage samt Speisekarte pflegen (Eltern); Kinder sehen die Liste. */
export default function VendorsPage() {
  const { isParent, meta } = useApp()
  const navigate = useNavigate()
  const [vendors, setVendors] = useState<Vendor[] | null>(null)
  const [openId, setOpenId] = useState<number | null>(null)
  const [url, setUrl] = useState('')
  const [run, busy] = useAction()

  const reload = () => api.vendors().then(setVendors).catch(() => setVendors([]))
  useEffect(() => {
    reload()
  }, [])

  const importUrl = async () => {
    const r = await run(() => api.importVendor(url.trim()))
    if (!r) return
    setUrl('')
    await reload()
    setOpenId(r.vendor.id)
  }

  const createManual = async () => {
    const name = prompt('Name des Anbieters?')?.trim()
    if (!name) return
    const v = await run(() => api.createVendor({ name, url: '', phone: '', delivers: false, note: '' }))
    if (v) {
      await reload()
      setOpenId(v.id)
    }
  }

  if (!vendors) return <Spinner />
  return (
    <>
      <PageHeader title="Anbieter">
        <Button variant="ghost" onClick={() => navigate(-1)}>
          ‹ Zurück
        </Button>
      </PageHeader>
      <p className="mb-4 text-sm text-stone-600">Hier stehen die Anbieter, aus denen an Bestelltagen gewählt wird.</p>

      {isParent && (
        <Card className="mb-4 space-y-3">
          <h2 className="font-bold">Anbieter mit Speisekarte hinzufügen</h2>
          <p className="text-sm text-stone-600">
            Link zur Speisekarte einfügen, z. B. https://pizzeria-beispiel.example/. Die Karte wird automatisch gelesen
            {meta?.ai_enabled ? ' (bei Seiten ohne Kartendaten hilft die KI).' : ' (Seiten ohne Kartendaten brauchen die KI, die hier nicht eingerichtet ist).'}
          </p>
          <input className="field" inputMode="url" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy || !url.trim()} onClick={importUrl}>
              {busy ? 'Lese Karte …' : 'Karte importieren'}
            </Button>
            <Button variant="secondary" disabled={busy} onClick={createManual}>
              Von Hand anlegen
            </Button>
          </div>
        </Card>
      )}

      <div className="space-y-3">
        {vendors.map((v) => (
          <VendorRow key={v.id} v={v} open={openId === v.id} onToggle={() => setOpenId(openId === v.id ? null : v.id)} onChanged={reload} />
        ))}
        {vendors.length === 0 && <Empty>Noch keine Anbieter.</Empty>}
      </div>
    </>
  )
}

function VendorRow({ v, open, onToggle, onChanged }: { v: Vendor; open: boolean; onToggle: () => void; onChanged: () => void }) {
  return (
    <Card>
      <button className="flex w-full items-center justify-between gap-2 text-left" onClick={onToggle} aria-expanded={open}>
        <span>
          <span className="text-lg font-semibold">{v.name}</span>
          <span className="block text-sm text-stone-500">
            {v.delivers ? '🛵 Lieferung' : '🛍 Abholung'} · {v.menu_count > 0 ? `${v.menu_count} Gerichte` : 'ohne Karte'}
          </span>
        </span>
        <span aria-hidden>{open ? '▴' : '▾'}</span>
      </button>
      {open && <VendorEditor id={v.id} onChanged={onChanged} />}
    </Card>
  )
}

function VendorEditor({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { isParent } = useApp()
  const [v, setV] = useState<VendorDetail | null>(null)
  const [run, busy] = useAction()
  const [dish, setDish] = useState({ name: '', variant: '', price: '' })

  useEffect(() => {
    api.vendor(id).then(setV).catch(() => setV(null))
  }, [id])

  if (!v) return <Spinner />
  const save = async (p: Parameters<typeof api.updateVendor>[1]) => {
    const r = await run(() => api.updateVendor(id, p))
    if (r) {
      setV(r)
      onChanged()
    }
  }
  const reimport = async () => {
    const r = await run(() => api.reimportMenu(id), 'Karte aktualisiert.')
    if (r) {
      setV(r.vendor)
      onChanged()
    }
  }
  const addDish = async () => {
    const t = dish.price.trim().replace(',', '.')
    const cents = t ? Math.round(Number(t) * 100) : null
    if (cents != null && !Number.isFinite(cents)) return
    const r = await run(() => api.addMenuItem(id, { name: dish.name.trim(), variant: dish.variant.trim(), price_cents: cents }))
    if (r) {
      setV(r)
      setDish({ name: '', variant: '', price: '' })
      onChanged()
    }
  }
  const remove = async () => {
    if (!confirm(`„${v.name}“ samt Karte löschen?`)) return
    const ok = await run(async () => {
      await api.deleteVendor(id)
      return true
    })
    if (ok) onChanged()
  }

  return (
    <div className="mt-3 space-y-3 border-t border-stone-100 pt-3">
      {isParent ? (
        <>
          <Field label="Name" value={v.name} onSave={(x) => x.trim() && save({ name: x })} />
          <Field label="Webseite" value={v.url} onSave={(x) => save({ url: x })} />
          <Field label="Telefon" value={v.phone} onSave={(x) => save({ phone: x })} />
          <Field label="Hinweis (z. B. Mindestbestellwert)" value={v.note} onSave={(x) => save({ note: x })} />
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={v.delivers} onChange={(e) => save({ delivers: e.target.checked })} />
            Liefert (sonst Abholung)
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" disabled={busy || !(v.menu_url || v.url)} onClick={reimport}>
              Karte neu einlesen
            </Button>
            {v.menu_imported_at && <Badge>Stand {dateTime(v.menu_imported_at)}</Badge>}
          </div>
        </>
      ) : (
        <p className="text-sm text-stone-600">{[v.phone, v.url, v.note].filter(Boolean).join(' · ')}</p>
      )}

      <h3 className="font-semibold">Speisekarte</h3>
      {v.menu.length === 0 && <p className="text-sm text-stone-500">Noch keine Gerichte.</p>}
      <ul className="max-h-80 divide-y divide-stone-100 overflow-y-auto">
        {v.menu.map((m) => (
          <li key={m.id} className="flex items-center gap-2 py-1.5 text-sm">
            <span className="min-w-0 flex-1">{m.label}</span>
            <span className="text-stone-600">{euro(m.price_cents)}</span>
            {isParent && (
              <button className="px-2 text-stone-400" aria-label={`${m.label} entfernen`} onClick={() => run(() => api.deleteMenuItem(m.id)).then((r) => r && setV(r))}>
                🗑
              </button>
            )}
          </li>
        ))}
      </ul>

      {isParent && (
        <>
          <div className="grid grid-cols-[1fr_5.5rem_5rem] gap-2">
            <input className="field" placeholder="Gericht" value={dish.name} onChange={(e) => setDish({ ...dish, name: e.target.value })} />
            <input className="field" placeholder="Größe" value={dish.variant} onChange={(e) => setDish({ ...dish, variant: e.target.value })} />
            <input className="field" placeholder="€" inputMode="decimal" value={dish.price} onChange={(e) => setDish({ ...dish, price: e.target.value })} />
          </div>
          <div className="flex justify-between">
            <Button variant="secondary" disabled={busy || !dish.name.trim()} onClick={addDish}>
              + Gericht
            </Button>
            <Button variant="ghost" className="text-red-700" disabled={busy} onClick={remove}>
              Anbieter löschen
            </Button>
          </div>
        </>
      )}
    </div>
  )
}

function Field({ label, value, onSave }: { label: string; value: string; onSave: (v: string) => void }) {
  const [text, setText] = useState(value)
  useEffect(() => setText(value), [value])
  return (
    <label className="block text-sm font-semibold">
      {label}
      <input className="field mt-1 font-normal" value={text} onChange={(e) => setText(e.target.value)} onBlur={() => text !== value && onSave(text)} />
    </label>
  )
}
